# Auk Mini 2 — Home Assistant Integration Design

**Date:** 2026-07-29
**Status:** Approved (pending final spec review)

## Overview

A Home Assistant custom integration (HACS-distributable) for the Auk Mini 2 smart
garden, controlling its grow light and light cycle over Bluetooth LE. Local only:
the device is BLE-only — no cloud, no account, no pairing/bonding.

First integration of its kind: no core integration, HACS repo, or community
effort exists for Auk devices as of 2026-07-29.

## Goals

- Native HA control of everything the protocol currently supports:
  - Light state: full / dim / off
  - Daily light-cycle start time
  - Device clock sync (the device has no NTP and drifts)
- Bluetooth discovery ("New device found" in HA)
- Always-on connection with push state updates and automatic reconnect
- HACS-compliant repo, shareable once stable

## Non-goals (v1)

- **Growth modes (Herbs / Fruit & Veggies / Slow):** the BLE command is not yet
  reverse-engineered by anyone. Phase 2 (see Phasing).
- HA core submission (the design keeps the seam clean for later: protocol module
  has zero HA imports and can be lifted to PyPI mechanically).
- Sensors: the device has none (no pump, no water level, no temperature).

## Device & protocol facts

Source: [`xraysight/aukctl`](https://github.com/xraysight/aukctl) (MIT), verified
against firmware 1.0.0 / hardware Rev G, plus Auk's official support docs.

- Advertised local name: exactly `Auk Mini 2` (discovery is by name; no service
  UUID matcher known).
- GATT characteristics:
  - Write: `3a916589-a0b1-4d38-4d38-8f8ecc94ff01` (write with response)
  - Notify: `3a916589-a0b1-4d38-4d38-8f8ecc94ff02` (CCCD subscribe)
  - The duplicated `4d38` groups are in the real firmware — use verbatim.
- Protocol: newline-delimited ASCII; operands are space-separated uppercase hex
  byte pairs. The device echoes every accepted write (self-confirming).

| Write | Response | Meaning |
|---|---|---|
| `LC_STATE READ\n` | `LC_STATE XX\n` | Read light state |
| `LC_STATE WRITE 01\n` | `LC_STATE 01\n` | Light full |
| `LC_STATE WRITE 02\n` | `LC_STATE 02\n` | Light dim |
| `LC_STATE WRITE 03\n` | `LC_STATE 03\n` | Light off |
| `TIME WRITE AA BB CC DD\n` | echo | Set device clock |
| `LIGHT_CYCLE_ON_TIME READ\n` | `LIGHT_CYCLE_ON_TIME AA BB CC DD\n` | Read cycle start |
| `LIGHT_CYCLE_ON_TIME WRITE AA BB CC DD\n` | echo | Set cycle start |

- **Timestamp encoding:** 4-byte big-endian Unix timestamp of the *local
  wall-clock time reinterpreted as UTC* (device is timezone-naive). Requires an
  IANA timezone (we use HA's configured one) to encode correctly.
- **Behavioral constraints:**
  - `dim`/`off` are transient daily overrides — the device reverts to full at
    the next cycle boundary. Entities reflect this; we never fight it.
  - One BLE client at a time. This integration holds the connection
    permanently (user's explicit choice), which blocks the vendor app while HA
    is connected. Disabling the config entry frees the device for the app.
  - Notifications fragment across GATT packets; reassemble on `\n`.
  - The device emits unsolicited notifications; drain to ~50 ms of silence
    before each write so replies aren't confused with chatter.
  - Cycle ratio is fixed at 16 h on / 8 h off; only the start anchor is settable.
  - No pairing/bonding required.

## Architecture

Single repo, HACS layout. Protocol logic bundled but HA-free.

```
auk-mini-2-integration/
├── custom_components/auk_mini2/
│   ├── __init__.py          # setup/teardown, coordinator wiring
│   ├── auk_ble.py           # protocol module — imports bleak/bleak-retry-connector ONLY
│   ├── config_flow.py       # bluetooth discovery + manual pick + probe
│   ├── coordinator.py       # DataUpdateCoordinator (push-fed, slow poll fallback)
│   ├── select.py            # garden light: full / dim / off
│   ├── time.py              # light-cycle start time
│   ├── button.py            # sync clock
│   ├── const.py
│   ├── manifest.json        # bluetooth matcher, version, requirements
│   ├── strings.json
│   └── translations/en.json
├── hacs.json
├── tests/                   # protocol tests (fake transport, no HA) + config flow smoke test
└── README.md                # includes Acknowledgements
```

### Protocol module (`auk_ble.py`)

Class `AukMini2` — async, callback-based, shaped like the `led-ble`/`yalexs-ble`
libraries so it can become a PyPI package later without change:

- `AukMini2(ble_device, tz)` + `set_ble_device_and_advertisement_data(device, adv)`
  (HA feeds fresh `BLEDevice`s from a passive advertisement callback so
  reconnects use the best current route).
- **Always-on connection:** `start()` establishes and maintains the connection
  via `establish_connection(BleakClientWithServiceCache, ...)`
  (bleak-retry-connector); the disconnect callback re-arms a reconnect loop
  with backoff. `stop()` tears down cleanly (also on HA stop event).
- `register_callback(cb) -> cancel` — push state to HA on every parsed
  notification, solicited or not.
- Operations (all under one `asyncio.Lock`, echo-verified):
  - `read_state()` / `set_state(AukLightState.FULL|DIM|OFF)`
  - `read_cycle_on_time()` / `set_schedule(time)` — sequence: `TIME WRITE`
    (clock sync) → `LIGHT_CYCLE_ON_TIME WRITE` → echo check → readback verify.
    Non-atomic by nature; a partial failure is reported precisely
    ("clock synced, schedule unchanged").
  - `sync_clock()`
- Framing: notification buffer reassembled on `\n` (4096-byte cap),
  50 ms quiet-drain before each write.
- Clock hygiene: auto `sync_clock()` on every (re)connect and once per 24 h.
- Typed exceptions (`AukConnectionError`, `AukProtocolError`) exported for the
  HA layer to map.

### HA layer

- **`manifest.json`:** `bluetooth: [{"local_name": "Auk Mini 2", "connectable": true}]`,
  `dependencies: ["bluetooth_adapters"]`, `iot_class: local_push`, `version`
  (required for custom integrations), `config_flow: true`.
- **Config flow:** `async_step_bluetooth` (unique_id = address, abort if
  configured) and `async_step_user` (pick from discovered `Auk Mini 2`
  advertisements). Before creating the entry, probe: connect + `LC_STATE READ`;
  map failures to `cannot_connect`. Entry data: `{CONF_ADDRESS}` only.
- **Coordinator:** plain `DataUpdateCoordinator`. Primary state source is push
  callbacks from `auk_ble`; a slow periodic re-read (~15 min) over the open
  connection catches anything unannounced (e.g. the daily auto-revert, if the
  device doesn't notify it). Modern conventions: `entry.runtime_data`,
  `type AukConfigEntry = ConfigEntry[...]`, `_attr_has_entity_name`.
- **Entities** (all `CoordinatorEntity`, one device, `DeviceInfo` with
  bluetooth connection):

| Entity | Platform | Behavior |
|---|---|---|
| Garden light | `select` | Options `full` / `dim` / `off`, 1:1 with `LC_STATE` |
| Light cycle start | `time` | Read/set the daily cycle anchor (full safe sequence). Reads decode the device timestamp to a time-of-day; writes anchor to the next occurrence of that time (today if still ahead, otherwise tomorrow) |
| Sync clock | `button` | Manual `sync_clock()` |

## Error handling

- Setup, device not found → `ConfigEntryNotReady` including
  `async_address_reachability_diagnostics(...)` output.
- Connection lost → entities unavailable; reconnect loop with backoff;
  availability = connection state.
- Command while disconnected → `HomeAssistantError` with a clear message.
- Echo/readback mismatch → error surfaced, state refreshed from device.
- Poll failure → `UpdateFailed` (coordinator marks entities unavailable until
  recovery).

## Testing

- **Protocol module (pytest, no HA, no radio):** fake transport injecting
  notification bytes. Covers: frame reassembly across fragmented packets,
  quiet-drain before write, echo verification, partial-failure reporting of the
  schedule sequence, and the wall-clock-as-UTC timestamp encoding including DST
  transition edge cases (the highest-risk logic in the codebase).
- **HA layer:** config-flow smoke test with `pytest-homeassistant-custom-component`.
- **Manual:** against the real device — discovery, all three states, schedule
  set + app-visible verification, reconnect after power cycle.

## Phasing

- **v1:** everything above.
- **Phase 2 — growth modes:** capture the mode-switch command with macOS
  PacketLogger (Xcode) while the iPhone runs the Auk app; add the verb to
  `auk_ble.py` and expose a second `select` entity. The ASCII protocol makes
  this a small increment. (The Auk app APK is not yet published anywhere, so
  Android-side capture/decompilation is not currently an option.)

## Risks / open questions

- `aukctl` is one day old, single-author, tested on one firmware/hardware rev
  and Linux/BlueZ only. Protocol facts could be incomplete; manual testing
  against the real device is the gate before publishing to HACS.
- Unknown whether the device notifies state changes unsolicited in a parseable
  way (e.g. on physical button press). If not, the slow poll covers it.
- Firmware updates could change the protocol; no OTA/DFU service has been
  observed, so risk is low near-term.

## Acknowledgements

- [`xraysight/aukctl`](https://github.com/xraysight/aukctl) (MIT) — the
  reverse-engineered Auk Mini 2 BLE protocol this design builds on. To be
  credited prominently in the repo README as well.
- HA core `led_ble` and `yalexs_ble` integrations — architectural templates.

## References

- [HA Bluetooth developer docs](https://developers.home-assistant.io/docs/bluetooth/)
- [HA Bluetooth APIs](https://developers.home-assistant.io/docs/core/bluetooth/api/)
- [bleak-retry-connector](https://bleak-retry-connector.readthedocs.io/en/latest/usage.html)
- [HACS: publish an integration](https://hacs.xyz/docs/publish/integration/)
- [Auk Mini 2 — how to control the light](https://support.auk.com/en/articles/15624402-how-to-control-the-light-auk-mini-2)
- [Auk Mini 2 — specifications](https://support.auk.com/en/articles/14817197-specifications-dimensions-and-materials-auk-mini-2)

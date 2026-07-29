# Auk Mini 2 — Home Assistant integration

Local Bluetooth (BLE) control of the [Auk Mini 2](https://www.auk.com/products/auk-mini-2)
smart garden from Home Assistant. No cloud, no account — the device is BLE-only.

## Entities

| Entity | Type | What it does |
|---|---|---|
| Garden light | `select` | `full` / `dim` / `off` — mirrors the device's three light states |
| Light cycle start | `time` | Daily light-cycle start (the 16 h on / 8 h off ratio is fixed by the device) |
| Sync clock | `button` | Re-sync the device clock (it has no NTP and drifts) |

## Install

HACS → Custom repositories → add this repo as an Integration, then add the
"Auk Mini 2" integration in Home Assistant. The device is auto-discovered when
Bluetooth hears its advertisement.

## Caveats

- **The Auk app and this integration cannot connect at the same time.** The
  integration holds the connection; disable the config entry to hand the device
  back to the app.
- `dim`/`off` are daily overrides — the device itself reverts to full at the
  next light-cycle boundary. Entities reflect what the device actually does.

## Acknowledgements

- **[`xraysight/aukctl`](https://github.com/xraysight/aukctl)** (MIT) — this
  integration exists because aukctl reverse-engineered and published the
  Auk Mini 2 BLE protocol. Thank you!
- Architecture modeled on Home Assistant core's `led_ble` and `yalexs_ble`
  integrations.

Not affiliated with, endorsed by, or supported by Auk Eco AS.

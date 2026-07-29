# Auk Mini 2 HA Integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A HACS-distributable Home Assistant custom integration controlling the Auk Mini 2 smart garden's grow light and light cycle over BLE, per `docs/superpowers/specs/2026-07-29-auk-mini-2-integration-design.md`.

**Architecture:** A single HA-free protocol module (`auk_ble.py`, imports only bleak/bleak-retry-connector) holds an always-on BLE connection with auto-reconnect and push notifications. A thin HA layer wraps it: config flow with Bluetooth discovery, a push-fed `DataUpdateCoordinator` with a slow poll fallback, and three entities (select / time / button).

**Tech Stack:** Python 3.12+, bleak, bleak-retry-connector (both already shipped by HA — never pin them in `manifest.json` requirements), pytest + pytest-asyncio, pytest-homeassistant-custom-component.

## Global Constraints

- Domain is exactly `auk_mini2`; advertised BLE local name is exactly `Auk Mini 2`.
- GATT UUIDs verbatim (the duplicated `4d38` groups are real): write `3a916589-a0b1-4d38-4d38-8f8ecc94ff01`, notify `3a916589-a0b1-4d38-4d38-8f8ecc94ff02`.
- `custom_components/auk_mini2/auk_ble.py` must have ZERO `homeassistant` imports.
- `manifest.json` `requirements` stays `[]` (bleak comes with HA; re-pinning breaks installs).
- Protocol: ASCII lines terminated `\n`; operands are space-separated uppercase hex byte pairs; the device echoes every accepted write.
- Timestamps: 4-byte big-endian Unix epoch of the *naive local wall-clock reinterpreted as UTC*.
- All work happens in the current worktree; commit after every task with the message given in the task.
- Run tests with `python3 -m pytest` from the repo root.

---

### Task 1: Repo scaffolding

**Files:**
- Create: `.gitignore`, `hacs.json`, `pytest.ini`, `requirements_test.txt`, `README.md`
- Create: `custom_components/auk_mini2/manifest.json`
- Create: `custom_components/auk_mini2/const.py`
- Create: `custom_components/auk_mini2/strings.json`
- Create: `custom_components/auk_mini2/translations/en.json`

**Interfaces:**
- Consumes: nothing.
- Produces: `const.DOMAIN = "auk_mini2"`; manifest/strings used by Tasks 6–8.

- [ ] **Step 1: Create the files**

`.gitignore`:
```
__pycache__/
*.py[cod]
.pytest_cache/
.venv/
venv/
.coverage
```

`hacs.json`:
```json
{
  "name": "Auk Mini 2",
  "homeassistant": "2025.6.0"
}
```

`pytest.ini`:
```ini
[pytest]
asyncio_mode = auto
testpaths = tests
```

`requirements_test.txt`:
```
pytest
pytest-asyncio
pytest-homeassistant-custom-component
bleak
bleak-retry-connector
```

`custom_components/auk_mini2/manifest.json`:
```json
{
  "domain": "auk_mini2",
  "name": "Auk Mini 2",
  "bluetooth": [
    {
      "local_name": "Auk Mini 2",
      "connectable": true
    }
  ],
  "codeowners": ["@federicoimberti"],
  "config_flow": true,
  "dependencies": ["bluetooth_adapters"],
  "documentation": "https://github.com/federicoimberti/auk-mini-2-integration",
  "integration_type": "device",
  "iot_class": "local_push",
  "issue_tracker": "https://github.com/federicoimberti/auk-mini-2-integration/issues",
  "requirements": [],
  "version": "0.1.0"
}
```

`custom_components/auk_mini2/const.py`:
```python
"""Constants for the Auk Mini 2 integration."""

DOMAIN = "auk_mini2"
```

`custom_components/auk_mini2/strings.json` (and `translations/en.json` with **identical content**):
```json
{
  "config": {
    "flow_title": "{name}",
    "step": {
      "bluetooth_confirm": {
        "description": "Set up {name}? Home Assistant will hold the Bluetooth connection, so the Auk app will not see the device while this integration is running."
      },
      "user": {
        "data": {
          "address": "Device"
        }
      }
    },
    "abort": {
      "already_configured": "Device is already configured",
      "no_devices_found": "No Auk Mini 2 devices found",
      "cannot_connect": "Failed to connect"
    }
  },
  "entity": {
    "select": {
      "garden_light": {
        "name": "Garden light",
        "state": {
          "full": "Full",
          "dim": "Dim",
          "off": "Off"
        }
      }
    },
    "time": {
      "cycle_start": {
        "name": "Light cycle start"
      }
    },
    "button": {
      "sync_clock": {
        "name": "Sync clock"
      }
    }
  }
}
```

`README.md`:
```markdown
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
```

- [ ] **Step 2: Verify the JSON files parse**

Run: `python3 -m json.tool hacs.json && python3 -m json.tool custom_components/auk_mini2/manifest.json && python3 -m json.tool custom_components/auk_mini2/strings.json && python3 -m json.tool custom_components/auk_mini2/translations/en.json`
Expected: each file echoed back, exit code 0.

- [ ] **Step 3: Commit**

```bash
git add -A
git commit -m "feat: scaffold auk_mini2 custom integration (manifest, strings, HACS metadata)"
```

---

### Task 2: Protocol codec (timestamps + line parsing)

**Files:**
- Create: `custom_components/auk_mini2/auk_ble.py`
- Create: `tests/__init__.py` (empty), `tests/test_codec.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `encode_wallclock(value: datetime) -> str`, `decode_wallclock(operand: str) -> datetime`, `parse_line(line: str) -> tuple[str, str] | None`, `AukLightState` (enum: FULL="01", DIM="02", OFF="03"), `AukState` dataclass (`light: AukLightState | None`, `cycle_on_time: time | None`), exceptions `AukError`, `AukConnectionError(AukError)`, `AukProtocolError(AukError)`, constants `WRITE_UUID`, `NOTIFY_UUID`, `LOCAL_NAME`.

- [ ] **Step 1: Write the failing tests**

`tests/test_codec.py`:
```python
"""Codec tests — the timestamp encoding is the highest-risk logic in the repo."""
from datetime import datetime

import pytest

from custom_components.auk_mini2.auk_ble import (
    decode_wallclock,
    encode_wallclock,
    parse_line,
)


def test_encode_known_vector():
    # epoch 1_000_000_000 == 2001-09-09T01:46:40Z == 0x3B9ACA00
    assert encode_wallclock(datetime(2001, 9, 9, 1, 46, 40)) == "3B 9A CA 00"


def test_decode_known_vector():
    assert decode_wallclock("3B 9A CA 00") == datetime(2001, 9, 9, 1, 46, 40)


def test_roundtrip():
    value = datetime(2026, 7, 29, 16, 30, 5)
    assert decode_wallclock(encode_wallclock(value)) == value


def test_encode_rejects_aware_datetime():
    from datetime import timezone

    with pytest.raises(ValueError):
        encode_wallclock(datetime(2026, 1, 1, tzinfo=timezone.utc))


def test_decode_rejects_wrong_length():
    with pytest.raises(ValueError):
        decode_wallclock("3B 9A CA")


def test_dst_is_a_non_issue_for_wallclock_encoding():
    """The device stores naive wall-clock; encoding never consults a timezone.

    Winter and summer datetimes with the same wall-clock digits must encode
    to values exactly 181 days apart — no DST offset can leak in, because
    the codec relabels naive local time as UTC.
    """
    winter = datetime(2026, 1, 10, 6, 0)
    summer = datetime(2026, 7, 10, 6, 0)
    delta = decode_wallclock(encode_wallclock(summer)) - decode_wallclock(
        encode_wallclock(winter)
    )
    assert delta.days == 181
    assert delta.seconds == 0


def test_parse_line():
    assert parse_line("LC_STATE 01") == ("LC_STATE", "01")
    assert parse_line("LIGHT_CYCLE_ON_TIME 3B 9A CA 00") == (
        "LIGHT_CYCLE_ON_TIME",
        "3B 9A CA 00",
    )
    assert parse_line("  ") is None
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_codec.py -v`
Expected: FAIL — `ModuleNotFoundError` / `ImportError` (module doesn't exist yet).

- [ ] **Step 3: Write the module skeleton + codec**

`custom_components/auk_mini2/auk_ble.py`:
```python
"""BLE client for the Auk Mini 2 grow light.

HA-free by design: imports bleak / bleak-retry-connector only, so it can be
lifted to PyPI unchanged. Protocol reverse-engineered and published by
xraysight/aukctl (MIT) — see the repo README acknowledgements.

The protocol is newline-delimited ASCII. Operands are space-separated
uppercase hex byte pairs. The device echoes every accepted write.
Timestamps are 4-byte big-endian Unix epoch of the naive local wall-clock
reinterpreted as UTC (the device has no timezone concept).
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone, tzinfo
from enum import Enum

from bleak import BleakClient
from bleak.backends.device import BLEDevice
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection

_LOGGER = logging.getLogger(__name__)

LOCAL_NAME = "Auk Mini 2"
WRITE_UUID = "3a916589-a0b1-4d38-4d38-8f8ecc94ff01"
NOTIFY_UUID = "3a916589-a0b1-4d38-4d38-8f8ecc94ff02"

FRAME_CAP = 4096  # per aukctl: cap the reassembly buffer
QUIET_WINDOW = 0.05  # drain unsolicited notifications until 50 ms of silence
RESPONSE_TIMEOUT = 5.0
CLOCK_SYNC_INTERVAL = 24 * 3600  # the device has no NTP and drifts
RECONNECT_MIN_DELAY = 1.0
RECONNECT_MAX_DELAY = 60.0


class AukError(Exception):
    """Base error."""


class AukConnectionError(AukError):
    """Not connected / connection failed."""


class AukProtocolError(AukError):
    """Device replied unexpectedly or not at all."""


class AukLightState(Enum):
    """The three light states of LC_STATE."""

    FULL = "01"
    DIM = "02"
    OFF = "03"


@dataclass
class AukState:
    """Last known device state."""

    light: AukLightState | None = None
    cycle_on_time: time | None = None


def encode_wallclock(value: datetime) -> str:
    """Naive local wall-clock -> 'AA BB CC DD' (big-endian epoch, relabeled UTC)."""
    if value.tzinfo is not None:
        raise ValueError("expected a naive local datetime")
    ts = int(value.replace(tzinfo=timezone.utc).timestamp())
    return ts.to_bytes(4, "big").hex(" ").upper()


def decode_wallclock(operand: str) -> datetime:
    """'AA BB CC DD' -> naive local wall-clock datetime."""
    raw = bytes.fromhex(operand.replace(" ", ""))
    if len(raw) != 4:
        raise ValueError(f"expected 4 bytes, got {len(raw)}")
    return datetime.fromtimestamp(
        int.from_bytes(raw, "big"), tz=timezone.utc
    ).replace(tzinfo=None)


def parse_line(line: str) -> tuple[str, str] | None:
    """Split 'LC_STATE 01' -> ('LC_STATE', '01'). None for blank lines."""
    line = line.strip()
    if not line:
        return None
    key, _, operand = line.partition(" ")
    return key, operand.strip()
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_codec.py -v`
Expected: 7 passed.

- [ ] **Step 5: Commit**

```bash
git add custom_components/auk_mini2/auk_ble.py tests/
git commit -m "feat: protocol codec — wall-clock timestamp encoding and line parsing"
```

---

### Task 3: AukMini2 class — framing, request/response, light state ops

**Files:**
- Modify: `custom_components/auk_mini2/auk_ble.py` (append the class)
- Create: `tests/conftest.py`, `tests/test_protocol.py`

**Interfaces:**
- Consumes: Task 2's codec, enums, exceptions.
- Produces: class `AukMini2` with `__init__(ble_device: BLEDevice, tz: tzinfo)`, properties `address: str`, `connected: bool`, `state: AukState`; `register_callback(cb: Callable[[], None]) -> Callable[[], None]`; `set_ble_device_and_advertisement_data(device, advertisement) -> None`; internals `_handle_notify(char, data: bytearray)`, `_handle_line(line: str)`, `_drain()`, `_request(command: str, expected: str, exact: bool) -> str`; ops `read_state() -> AukLightState`, `set_state(AukLightState) -> None`, `read_cycle_on_time() -> time`.

- [ ] **Step 1: Write the test fixtures and failing tests**

`tests/conftest.py`:
```python
"""Shared fakes: a FakeClient standing in for the bleak client.

The responder is a callable (command_line: str) -> list[str]; returned lines
are injected back through the real notification path so framing, parsing and
matching are all exercised.
"""
from __future__ import annotations

from datetime import timezone

import pytest

from custom_components.auk_mini2.auk_ble import AukMini2


class FakeBLEDevice:
    address = "AA:BB:CC:DD:EE:FF"
    name = "Auk Mini 2"


class FakeClient:
    def __init__(self, device: AukMini2) -> None:
        self._device = device
        self.is_connected = True
        self.writes: list[str] = []
        self.responder = None

    async def write_gatt_char(self, uuid, data, response=True):
        command = data.decode("ascii").rstrip("\n")
        self.writes.append(command)
        if self.responder is not None:
            for line in self.responder(command):
                self._device._handle_notify(
                    None, bytearray((line + "\n").encode("ascii"))
                )

    async def disconnect(self):
        self.is_connected = False

    async def start_notify(self, uuid, cb):
        pass


def echo_responder(command: str) -> list[str]:
    """Behave like the real device for WRITE commands: echo the accepted value."""
    key, _, rest = command.partition(" ")
    verb, _, operand = rest.partition(" ")
    if verb == "WRITE":
        return [f"{key} {operand}"]
    return []


@pytest.fixture
def device():
    dev = AukMini2(FakeBLEDevice(), timezone.utc)
    client = FakeClient(dev)
    dev._client = client
    return dev, client
```

`tests/test_protocol.py`:
```python
"""Framing, request/response matching, and light-state operations."""
from __future__ import annotations

import pytest

import custom_components.auk_mini2.auk_ble as auk_ble
from custom_components.auk_mini2.auk_ble import (
    AukConnectionError,
    AukLightState,
    AukProtocolError,
)

from .conftest import echo_responder


async def test_fragmented_notifications_reassemble(device):
    dev, _client = device
    dev._handle_notify(None, bytearray(b"LC_ST"))
    dev._handle_notify(None, bytearray(b"ATE 01\nLIGHT_CYCLE"))
    assert dev.state.light is AukLightState.FULL
    dev._handle_notify(None, bytearray(b"_ON_TIME 3B 9A CA 00\n"))
    assert dev.state.cycle_on_time is not None


async def test_unsolicited_notification_fires_callback(device):
    dev, _client = device
    seen = []
    cancel = dev.register_callback(lambda: seen.append(dev.state.light))
    dev._handle_notify(None, bytearray(b"LC_STATE 02\n"))
    assert seen == [AukLightState.DIM]
    cancel()
    dev._handle_notify(None, bytearray(b"LC_STATE 01\n"))
    assert len(seen) == 1


async def test_set_state_writes_and_verifies_echo(device):
    dev, client = device
    client.responder = echo_responder
    await dev.set_state(AukLightState.DIM)
    assert client.writes == ["LC_STATE WRITE 02"]
    assert dev.state.light is AukLightState.DIM


async def test_read_state(device):
    dev, client = device
    client.responder = lambda cmd: ["LC_STATE 03"] if cmd == "LC_STATE READ" else []
    assert await dev.read_state() is AukLightState.OFF


async def test_read_cycle_on_time(device):
    dev, client = device
    client.responder = (
        lambda cmd: ["LIGHT_CYCLE_ON_TIME 3B 9A CA 00"]
        if cmd == "LIGHT_CYCLE_ON_TIME READ"
        else []
    )
    value = await dev.read_cycle_on_time()
    assert (value.hour, value.minute, value.second) == (1, 46, 40)


async def test_no_response_times_out(device, monkeypatch):
    dev, client = device
    monkeypatch.setattr(auk_ble, "RESPONSE_TIMEOUT", 0.05)
    client.responder = lambda cmd: []
    with pytest.raises(AukProtocolError):
        await dev.set_state(AukLightState.FULL)


async def test_not_connected_raises(device):
    dev, _client = device
    dev._client = None
    with pytest.raises(AukConnectionError):
        await dev.read_state()


async def test_stale_matching_line_is_drained(device, monkeypatch):
    """A stale line that WOULD match must not satisfy a new request."""
    dev, client = device
    monkeypatch.setattr(auk_ble, "RESPONSE_TIMEOUT", 0.05)
    dev._handle_notify(None, bytearray(b"LC_STATE 01\n"))  # stale, pre-request
    client.responder = lambda cmd: []  # device stays silent
    with pytest.raises(AukProtocolError):
        await dev.set_state(AukLightState.FULL)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_protocol.py -v`
Expected: FAIL — `ImportError`/`AttributeError` (class doesn't exist yet).

- [ ] **Step 3: Append the class to `auk_ble.py`**

```python
class AukMini2:
    """Always-connected client for one Auk Mini 2.

    The device accepts exactly one BLE client; while this class is connected
    the official Auk app cannot see the device (deliberate design choice).
    """

    def __init__(self, ble_device: BLEDevice, tz: tzinfo) -> None:
        self._ble_device = ble_device
        self._tz = tz
        self._client: BleakClient | None = None
        self._lock = asyncio.Lock()
        self._buffer = b""
        self._lines: asyncio.Queue[str] = asyncio.Queue()
        self._callbacks: list[Callable[[], None]] = []
        self._run_task: asyncio.Task[None] | None = None
        self._disconnected = asyncio.Event()
        self.state = AukState()

    @property
    def address(self) -> str:
        return self._ble_device.address

    @property
    def connected(self) -> bool:
        return self._client is not None and self._client.is_connected

    def set_ble_device_and_advertisement_data(self, device, advertisement) -> None:
        """HA feeds fresh BLEDevices so reconnects use the best current route."""
        self._ble_device = device

    def register_callback(self, cb: Callable[[], None]) -> Callable[[], None]:
        self._callbacks.append(cb)

        def _cancel() -> None:
            self._callbacks.remove(cb)

        return _cancel

    def _fire_callbacks(self) -> None:
        for cb in list(self._callbacks):
            try:
                cb()
            except Exception:
                _LOGGER.exception("state callback failed")

    # --- framing -----------------------------------------------------------

    def _handle_notify(self, _char, data: bytearray) -> None:
        self._buffer += bytes(data)
        if len(self._buffer) > FRAME_CAP:
            _LOGGER.warning("notification buffer overflow, resetting")
            self._buffer = b""
            return
        while b"\n" in self._buffer:
            raw, _, self._buffer = self._buffer.partition(b"\n")
            line = raw.decode("ascii", errors="replace").strip()
            if line:
                self._handle_line(line)

    def _handle_line(self, line: str) -> None:
        """Every line — solicited or not — updates state and wakes waiters."""
        _LOGGER.debug("%s: <- %s", self.address, line)
        parsed = parse_line(line)
        if parsed is not None:
            key, operand = parsed
            if key == "LC_STATE" and operand:
                with suppress(ValueError):
                    self.state.light = AukLightState(operand)
            elif key == "LIGHT_CYCLE_ON_TIME" and operand:
                with suppress(ValueError):
                    self.state.cycle_on_time = decode_wallclock(operand).time()
        self._lines.put_nowait(line)
        self._fire_callbacks()

    # --- request/response --------------------------------------------------

    async def _drain(self) -> None:
        """Discard queued lines until QUIET_WINDOW of silence (aukctl pattern)."""
        while True:
            try:
                async with asyncio.timeout(QUIET_WINDOW):
                    await self._lines.get()
            except TimeoutError:
                return

    async def _request(self, command: str, expected: str, exact: bool) -> str:
        async with self._lock:
            client = self._client
            if client is None or not client.is_connected:
                raise AukConnectionError(f"{self.address}: not connected")
            await self._drain()
            _LOGGER.debug("%s: -> %s", self.address, command)
            await client.write_gatt_char(
                WRITE_UUID, f"{command}\n".encode("ascii"), response=True
            )
            try:
                async with asyncio.timeout(RESPONSE_TIMEOUT):
                    while True:
                        line = await self._lines.get()
                        matched = (
                            (line == expected)
                            if exact
                            else line.startswith(expected)
                        )
                        if matched:
                            return line
            except TimeoutError:
                raise AukProtocolError(
                    f"{self.address}: no matching response to {command!r}"
                ) from None

    # --- operations ---------------------------------------------------------

    async def read_state(self) -> AukLightState:
        line = await self._request("LC_STATE READ", "LC_STATE ", exact=False)
        operand = line.partition(" ")[2]
        try:
            return AukLightState(operand)
        except ValueError as err:
            raise AukProtocolError(f"unknown light state {operand!r}") from err

    async def set_state(self, value: AukLightState) -> None:
        await self._request(
            f"LC_STATE WRITE {value.value}", f"LC_STATE {value.value}", exact=True
        )

    async def read_cycle_on_time(self) -> time:
        line = await self._request(
            "LIGHT_CYCLE_ON_TIME READ", "LIGHT_CYCLE_ON_TIME ", exact=False
        )
        operand = line.partition(" ")[2]
        try:
            return decode_wallclock(operand).time()
        except ValueError as err:
            raise AukProtocolError(f"bad cycle time in {line!r}") from err
```

Note: the match in `_request` must keep the explicit parentheses —
`(line == expected) if exact else ...` — a bare conditional expression there
binds the wrong way.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_protocol.py tests/test_codec.py -v`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add custom_components/auk_mini2/auk_ble.py tests/
git commit -m "feat: AukMini2 client — framing, echo-verified requests, light state ops"
```

---

### Task 4: Clock sync and schedule sequence

**Files:**
- Modify: `custom_components/auk_mini2/auk_ble.py` (append methods to `AukMini2`)
- Create: `tests/test_schedule.py`

**Interfaces:**
- Consumes: Task 3's `AukMini2` internals.
- Produces: `_now() -> datetime` (naive local, monkeypatchable), `sync_clock() -> None`, `_next_occurrence(value: time) -> datetime`, `set_schedule(value: time) -> None`.

- [ ] **Step 1: Write the failing tests**

`tests/test_schedule.py`:
```python
"""The safe schedule sequence: clock sync -> write -> echo -> readback."""
from __future__ import annotations

from datetime import datetime, time

import pytest

from custom_components.auk_mini2.auk_ble import (
    AukProtocolError,
    encode_wallclock,
)

from .conftest import echo_responder

NOW = datetime(2026, 7, 29, 12, 0, 0)


class StatefulResponder:
    """Echo WRITEs and remember the cycle time so READ returns it."""

    def __init__(self) -> None:
        self.cycle_operand: str | None = None
        self.fail_cycle_write = False

    def __call__(self, command: str) -> list[str]:
        key, _, rest = command.partition(" ")
        verb, _, operand = rest.partition(" ")
        if key == "LIGHT_CYCLE_ON_TIME" and verb == "WRITE":
            if self.fail_cycle_write:
                return []
            self.cycle_operand = operand
            return [f"{key} {operand}"]
        if key == "LIGHT_CYCLE_ON_TIME" and verb == "READ":
            assert self.cycle_operand is not None
            return [f"{key} {self.cycle_operand}"]
        return echo_responder(command)


@pytest.fixture
def scheduled(device, monkeypatch):
    dev, client = device
    monkeypatch.setattr(dev, "_now", lambda: NOW)
    responder = StatefulResponder()
    client.responder = responder
    return dev, client, responder


async def test_next_occurrence_today_and_tomorrow(scheduled):
    dev, _, _ = scheduled
    assert dev._next_occurrence(time(18, 0)) == datetime(2026, 7, 29, 18, 0)
    assert dev._next_occurrence(time(6, 0)) == datetime(2026, 7, 30, 6, 0)


async def test_sync_clock_writes_now(scheduled):
    dev, client, _ = scheduled
    await dev.sync_clock()
    assert client.writes == [f"TIME WRITE {encode_wallclock(NOW)}"]


async def test_set_schedule_full_sequence(scheduled):
    dev, client, _ = scheduled
    await dev.set_schedule(time(6, 0))
    anchor = encode_wallclock(datetime(2026, 7, 30, 6, 0))
    assert client.writes == [
        f"TIME WRITE {encode_wallclock(NOW)}",
        f"LIGHT_CYCLE_ON_TIME WRITE {anchor}",
        "LIGHT_CYCLE_ON_TIME READ",
    ]
    assert dev.state.cycle_on_time == time(6, 0)


async def test_set_schedule_partial_failure_reported(scheduled, monkeypatch):
    import custom_components.auk_mini2.auk_ble as auk_ble

    dev, client, responder = scheduled
    monkeypatch.setattr(auk_ble, "RESPONSE_TIMEOUT", 0.05)
    responder.fail_cycle_write = True
    with pytest.raises(AukProtocolError, match="clock synced, schedule unchanged"):
        await dev.set_schedule(time(6, 0))
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_schedule.py -v`
Expected: FAIL — `AttributeError` (methods don't exist yet).

- [ ] **Step 3: Append the methods to `AukMini2`**

```python
    # --- clock & schedule ----------------------------------------------------

    def _now(self) -> datetime:
        """Naive local wall-clock now (separate method so tests can patch it)."""
        return datetime.now(self._tz).replace(tzinfo=None)

    async def sync_clock(self) -> None:
        operand = encode_wallclock(self._now().replace(microsecond=0))
        await self._request(f"TIME WRITE {operand}", f"TIME {operand}", exact=True)

    def _next_occurrence(self, value: time) -> datetime:
        """Anchor a time-of-day to its next occurrence (today if still ahead)."""
        now = self._now()
        anchor = datetime.combine(now.date(), value)
        if anchor <= now:
            anchor += timedelta(days=1)
        return anchor

    async def set_schedule(self, value: time) -> None:
        """Sync clock -> write cycle anchor -> echo check -> readback verify.

        The sequence is non-atomic by nature (aukctl README): a failure after
        the clock sync leaves the clock synced but the schedule unchanged, and
        the error says exactly that.
        """
        await self.sync_clock()
        operand = encode_wallclock(self._next_occurrence(value))
        try:
            await self._request(
                f"LIGHT_CYCLE_ON_TIME WRITE {operand}",
                f"LIGHT_CYCLE_ON_TIME {operand}",
                exact=True,
            )
        except AukError as err:
            raise AukProtocolError(
                f"clock synced, schedule unchanged: {err}"
            ) from err
        readback = await self.read_cycle_on_time()
        if (readback.hour, readback.minute) != (value.hour, value.minute):
            raise AukProtocolError(
                f"schedule readback mismatch: device has {readback}, wanted {value}"
            )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/ -v`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add custom_components/auk_mini2/auk_ble.py tests/test_schedule.py
git commit -m "feat: clock sync and echo/readback-verified schedule sequence"
```

---

### Task 5: Connection lifecycle — always-on with reconnect

**Files:**
- Modify: `custom_components/auk_mini2/auk_ble.py` (append methods to `AukMini2`)
- Create: `tests/test_connection.py`

**Interfaces:**
- Consumes: Tasks 3–4.
- Produces: `start() -> None` (raises on first-connect failure), `stop() -> None`, `test_connection() -> None` (one-shot probe for the config flow), internals `_connect()`, `_disconnect()`, `_on_disconnect(client)`, `_refresh()`, `_maintain()`.

- [ ] **Step 1: Write the failing tests**

`tests/test_connection.py`:
```python
"""Connection lifecycle: start/refresh/stop, reconnect, one-shot probe."""
from __future__ import annotations

import asyncio
from datetime import timezone

import pytest

import custom_components.auk_mini2.auk_ble as auk_ble
from custom_components.auk_mini2.auk_ble import AukMini2

from .conftest import FakeBLEDevice, FakeClient, echo_responder


def make_responder():
    def responder(command: str) -> list[str]:
        if command == "LC_STATE READ":
            return ["LC_STATE 01"]
        if command == "LIGHT_CYCLE_ON_TIME READ":
            return ["LIGHT_CYCLE_ON_TIME 3B 9A CA 00"]
        return echo_responder(command)

    return responder


@pytest.fixture
def connectable(monkeypatch):
    dev = AukMini2(FakeBLEDevice(), timezone.utc)
    clients: list[FakeClient] = []

    async def fake_establish_connection(klass, ble_device, name, **kwargs):
        client = FakeClient(dev)
        client.responder = make_responder()
        clients.append(client)
        return client

    monkeypatch.setattr(auk_ble, "establish_connection", fake_establish_connection)
    monkeypatch.setattr(auk_ble, "RECONNECT_MIN_DELAY", 0.01)
    monkeypatch.setattr(auk_ble, "RECONNECT_MAX_DELAY", 0.02)
    return dev, clients


async def test_start_connects_refreshes_and_syncs(connectable):
    dev, clients = connectable
    await dev.start()
    try:
        assert dev.connected
        assert dev.state.light is not None
        assert dev.state.cycle_on_time is not None
        assert any(w.startswith("TIME WRITE") for w in clients[0].writes)
    finally:
        await dev.stop()
    assert not dev.connected


async def test_start_raises_when_connect_fails(monkeypatch):
    dev = AukMini2(FakeBLEDevice(), timezone.utc)

    async def boom(*args, **kwargs):
        raise OSError("no adapter")

    monkeypatch.setattr(auk_ble, "establish_connection", boom)
    with pytest.raises(OSError):
        await dev.start()


async def test_reconnects_after_disconnect(connectable):
    dev, clients = connectable
    await dev.start()
    try:
        clients[0].is_connected = False
        dev._on_disconnect(clients[0])
        for _ in range(100):
            await asyncio.sleep(0.01)
            if len(clients) > 1 and dev.connected:
                break
        assert len(clients) > 1
        assert dev.connected
    finally:
        await dev.stop()


async def test_test_connection_probe(connectable):
    dev, clients = connectable
    await dev.test_connection()
    assert not dev.connected
    assert "LC_STATE READ" in clients[0].writes
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_connection.py -v`
Expected: FAIL — `AttributeError: 'AukMini2' object has no attribute 'start'`.

- [ ] **Step 3: Append the methods to `AukMini2`**

```python
    # --- connection lifecycle ------------------------------------------------

    async def _connect(self) -> None:
        self._buffer = b""
        self._lines = asyncio.Queue()
        client = await establish_connection(
            BleakClientWithServiceCache,
            self._ble_device,
            self.address,
            disconnected_callback=self._on_disconnect,
            ble_device_callback=lambda: self._ble_device,
        )
        await client.start_notify(NOTIFY_UUID, self._handle_notify)
        self._client = client
        self._disconnected = asyncio.Event()
        self._fire_callbacks()

    def _on_disconnect(self, _client) -> None:
        _LOGGER.debug("%s: disconnected", self.address)
        self._disconnected.set()
        self._fire_callbacks()

    async def _disconnect(self) -> None:
        client = self._client
        self._client = None
        if client is not None:
            with suppress(Exception):
                await client.disconnect()
        self._fire_callbacks()

    async def _refresh(self) -> None:
        await self.read_state()
        await self.read_cycle_on_time()

    async def start(self) -> None:
        """Connect (raising on failure) and keep the connection alive."""
        await self._connect()
        await self._refresh()
        await self.sync_clock()
        self._run_task = asyncio.get_running_loop().create_task(self._maintain())

    async def _maintain(self) -> None:
        """Reconnect on disconnect (with backoff); re-sync the clock daily."""
        while True:
            try:
                async with asyncio.timeout(CLOCK_SYNC_INTERVAL):
                    await self._disconnected.wait()
            except TimeoutError:
                with suppress(AukError):
                    await self.sync_clock()
                continue
            self._client = None
            self._fire_callbacks()
            delay = RECONNECT_MIN_DELAY
            while True:
                try:
                    await self._connect()
                    await self._refresh()
                    await self.sync_clock()
                    break
                except Exception as err:  # noqa: BLE001 — any BLE failure just retries
                    _LOGGER.debug(
                        "%s: reconnect failed (%s), retrying in %.0fs",
                        self.address, err, delay,
                    )
                    await asyncio.sleep(delay)
                    delay = min(delay * 2, RECONNECT_MAX_DELAY)

    async def stop(self) -> None:
        if self._run_task is not None:
            self._run_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._run_task
            self._run_task = None
        await self._disconnect()

    async def test_connection(self) -> None:
        """One-shot probe for the config flow: connect, read, disconnect."""
        await self._connect()
        try:
            await self.read_state()
        finally:
            await self._disconnect()
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/ -v`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add custom_components/auk_mini2/auk_ble.py tests/test_connection.py
git commit -m "feat: always-on connection with auto-reconnect, daily clock sync, probe"
```

---

### Task 6: Config flow

**Files:**
- Create: `custom_components/auk_mini2/config_flow.py`
- Create: `tests/test_config_flow.py`

**Interfaces:**
- Consumes: `AukMini2.test_connection()`, `LOCAL_NAME`, `AukError`, `const.DOMAIN`.
- Produces: config entries with `data == {CONF_ADDRESS: <MAC>}`, `unique_id == <MAC>` — Task 7's `async_setup_entry` reads `entry.data[CONF_ADDRESS]`.

- [ ] **Step 1: Write the config flow**

`custom_components/auk_mini2/config_flow.py`:
```python
"""Config flow: Bluetooth discovery + manual pick, with a connection probe."""
from __future__ import annotations

from datetime import timezone
from typing import Any

import voluptuous as vol
from homeassistant.components.bluetooth import (
    BluetoothServiceInfoBleak,
    async_discovered_service_info,
)
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_ADDRESS

from .auk_ble import LOCAL_NAME, AukMini2
from .const import DOMAIN


class AukMini2ConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle discovery and manual setup of an Auk Mini 2."""

    VERSION = 1

    def __init__(self) -> None:
        self._discovery_info: BluetoothServiceInfoBleak | None = None
        self._discovered: dict[str, BluetoothServiceInfoBleak] = {}

    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        await self.async_set_unique_id(discovery_info.address)
        self._abort_if_unique_id_configured()
        self._discovery_info = discovery_info
        return await self.async_step_bluetooth_confirm()

    async def async_step_bluetooth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        assert self._discovery_info is not None
        info = self._discovery_info
        if user_input is not None:
            return await self._async_probe_and_create(info)
        self._set_confirm_only()
        return self.async_show_form(
            step_id="bluetooth_confirm",
            description_placeholders={"name": info.name or LOCAL_NAME},
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            info = self._discovered[user_input[CONF_ADDRESS]]
            await self.async_set_unique_id(info.address, raise_on_progress=False)
            self._abort_if_unique_id_configured()
            return await self._async_probe_and_create(info)

        current_ids = self._async_current_ids(include_ignore=False)
        for info in async_discovered_service_info(self.hass, connectable=True):
            if info.address in current_ids:
                continue
            if (info.name or "").casefold() != LOCAL_NAME.casefold():
                continue
            self._discovered[info.address] = info
        if not self._discovered:
            return self.async_abort(reason="no_devices_found")
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_ADDRESS): vol.In(
                        {
                            address: f"{info.name} ({address})"
                            for address, info in self._discovered.items()
                        }
                    )
                }
            ),
        )

    async def _async_probe_and_create(
        self, info: BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        device = AukMini2(info.device, timezone.utc)
        try:
            await device.test_connection()
        except Exception:  # noqa: BLE001 — any probe failure means "can't connect"
            return self.async_abort(reason="cannot_connect")
        return self.async_create_entry(
            title=info.name or LOCAL_NAME,
            data={CONF_ADDRESS: info.address},
        )
```

- [ ] **Step 2: Write the smoke tests**

`tests/test_config_flow.py`:
```python
"""Config flow smoke tests (mocked bluetooth — no radio)."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from homeassistant.const import CONF_ADDRESS

from custom_components.auk_mini2.const import DOMAIN

pytestmark = pytest.mark.asyncio

ADDRESS = "AA:BB:CC:DD:EE:FF"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


def make_service_info():
    info = MagicMock()
    info.name = "Auk Mini 2"
    info.address = ADDRESS
    info.device = MagicMock()
    info.device.address = ADDRESS
    return info


async def test_user_step_no_devices_aborts(hass):
    with patch(
        "custom_components.auk_mini2.config_flow.async_discovered_service_info",
        return_value=[],
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "user"}
        )
    assert result["type"] == "abort"
    assert result["reason"] == "no_devices_found"


async def test_user_step_creates_entry(hass):
    info = make_service_info()
    with (
        patch(
            "custom_components.auk_mini2.config_flow.async_discovered_service_info",
            return_value=[info],
        ),
        patch(
            "custom_components.auk_mini2.config_flow.AukMini2.test_connection",
        ),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "user"}
        )
        assert result["type"] == "form"
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_ADDRESS: ADDRESS}
        )
    assert result["type"] == "create_entry"
    assert result["data"] == {CONF_ADDRESS: ADDRESS}


async def test_user_step_probe_failure_aborts(hass):
    info = make_service_info()
    with (
        patch(
            "custom_components.auk_mini2.config_flow.async_discovered_service_info",
            return_value=[info],
        ),
        patch(
            "custom_components.auk_mini2.config_flow.AukMini2.test_connection",
            side_effect=OSError("nope"),
        ),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "user"}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_ADDRESS: ADDRESS}
        )
    assert result["type"] == "abort"
    assert result["reason"] == "cannot_connect"
```

Notes for the implementer:
- `hass` and `enable_custom_integrations` fixtures come from
  `pytest-homeassistant-custom-component` (installed via `requirements_test.txt`).
- These tests exercise the *user* step only; the `bluetooth` discovery step is
  structurally identical (probe + create) and is covered by manual testing.
  Don't build bluetooth-stack fixtures for it — not worth the machinery.
- If flow init fails because HA tries to resolve the `bluetooth_adapters`
  dependency, add `hass.config.components.add("bluetooth_adapters")` at the top
  of each test (known workaround; try without it first).

- [ ] **Step 3: Run the tests**

Run: `python3 -m pytest tests/test_config_flow.py -v`
Expected: 3 passed.

- [ ] **Step 4: Commit**

```bash
git add custom_components/auk_mini2/config_flow.py tests/test_config_flow.py
git commit -m "feat: config flow with bluetooth discovery, manual pick, and probe"
```

---

### Task 7: Coordinator and integration setup

**Files:**
- Create: `custom_components/auk_mini2/coordinator.py`
- Create: `custom_components/auk_mini2/__init__.py`
- Create: `custom_components/auk_mini2/entity.py`
- Create: `tests/test_coordinator.py`

**Interfaces:**
- Consumes: `AukMini2` (Tasks 3–5), `entry.data[CONF_ADDRESS]` (Task 6).
- Produces: `AukConfigEntry` type alias, `AukCoordinator` (attr `device: AukMini2`, data `AukState`), `AukEntity` base class (`__init__(coordinator, key)` sets unique_id `f"{address}_{key}"` and DeviceInfo; `available` also requires `device.connected`), `PLATFORMS = [Platform.BUTTON, Platform.SELECT, Platform.TIME]`. Task 8's platforms read `entry.runtime_data` (an `AukCoordinator`).

- [ ] **Step 1: Write the coordinator**

`custom_components/auk_mini2/coordinator.py`:
```python
"""Push-fed coordinator with a slow poll fallback.

Push: AukMini2 fires a callback on every device notification.
Poll: every 15 min re-read over the open connection — catches the device's
daily auto-revert of dim/off if it isn't announced.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .auk_ble import AukError, AukMini2, AukState
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

POLL_INTERVAL = timedelta(minutes=15)

type AukConfigEntry = ConfigEntry[AukCoordinator]


class AukCoordinator(DataUpdateCoordinator[AukState]):
    """Coordinator for one Auk Mini 2."""

    def __init__(
        self, hass: HomeAssistant, entry: AukConfigEntry, device: AukMini2
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{device.address}",
            update_interval=POLL_INTERVAL,
        )
        self.device = device
        entry.async_on_unload(device.register_callback(self._handle_device_update))

    @callback
    def _handle_device_update(self) -> None:
        self.async_set_updated_data(self.device.state)

    async def _async_update_data(self) -> AukState:
        if not self.device.connected:
            raise UpdateFailed("Auk Mini 2 is not connected")
        try:
            await self.device.read_state()
            await self.device.read_cycle_on_time()
        except AukError as err:
            raise UpdateFailed(str(err)) from err
        return self.device.state
```

- [ ] **Step 2: Write the entity base**

`custom_components/auk_mini2/entity.py`:
```python
"""Shared entity base: device info + availability tied to the connection."""
from __future__ import annotations

from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import AukCoordinator


class AukEntity(CoordinatorEntity[AukCoordinator]):
    """Base entity for the single Auk Mini 2 device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: AukCoordinator, key: str) -> None:
        super().__init__(coordinator)
        address = coordinator.device.address
        self._attr_unique_id = f"{address}_{key}"
        self._attr_device_info = DeviceInfo(
            connections={(CONNECTION_BLUETOOTH, address)},
            name="Auk Mini 2",
            manufacturer="Auk Eco AS",
            model="Mini 2",
        )

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.device.connected
```

- [ ] **Step 3: Write the integration setup**

`custom_components/auk_mini2/__init__.py`:
```python
"""Auk Mini 2 — local BLE control of the Auk smart garden.

Protocol reverse-engineered by xraysight/aukctl (MIT).
"""
from __future__ import annotations

import logging
from zoneinfo import ZoneInfo

from homeassistant.components import bluetooth
from homeassistant.components.bluetooth.match import ADDRESS, BluetoothCallbackMatcher
from homeassistant.const import CONF_ADDRESS, EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady

from .auk_ble import AukMini2
from .coordinator import AukConfigEntry, AukCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.BUTTON, Platform.SELECT, Platform.TIME]


async def async_setup_entry(hass: HomeAssistant, entry: AukConfigEntry) -> bool:
    """Set up the always-on connection and the coordinator."""
    address: str = entry.data[CONF_ADDRESS]
    ble_device = bluetooth.async_ble_device_from_address(
        hass, address.upper(), connectable=True
    )
    if not ble_device:
        # ponytail: plain message; the spec's async_address_reachability_diagnostics
        # is too new to rely on across HA versions — add it when the min HA
        # version in hacs.json guarantees the API exists.
        raise ConfigEntryNotReady(
            f"Auk Mini 2 {address} not found — is it in Bluetooth range?"
        )

    device = AukMini2(ble_device, ZoneInfo(hass.config.time_zone))

    @callback
    def _async_update_ble(
        service_info: bluetooth.BluetoothServiceInfoBleak,
        change: bluetooth.BluetoothChange,
    ) -> None:
        device.set_ble_device_and_advertisement_data(
            service_info.device, service_info.advertisement
        )

    entry.async_on_unload(
        bluetooth.async_register_callback(
            hass,
            _async_update_ble,
            BluetoothCallbackMatcher({ADDRESS: address.upper()}),
            bluetooth.BluetoothScanningMode.PASSIVE,
        )
    )

    coordinator = AukCoordinator(hass, entry, device)
    try:
        await device.start()
    except Exception as err:
        raise ConfigEntryNotReady(
            f"Could not connect to Auk Mini 2 {address}: {err}"
        ) from err

    entry.runtime_data = coordinator
    coordinator.async_set_updated_data(device.state)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    async def _async_stop(_event: Event) -> None:
        await device.stop()

    entry.async_on_unload(
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, _async_stop)
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: AukConfigEntry) -> bool:
    """Tear down the connection."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    await entry.runtime_data.device.stop()
    return unload_ok
```

- [ ] **Step 4: Write the coordinator test**

`tests/test_coordinator.py`:
```python
"""Coordinator: push path and poll-while-disconnected."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.helpers.update_coordinator import UpdateFailed
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.auk_mini2.auk_ble import AukLightState, AukState
from custom_components.auk_mini2.const import DOMAIN
from custom_components.auk_mini2.coordinator import AukCoordinator

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


def make_device():
    device = MagicMock()
    device.address = "AA:BB:CC:DD:EE:FF"
    device.state = AukState(light=AukLightState.FULL)
    device.connected = True
    device.read_state = AsyncMock(return_value=AukLightState.FULL)
    device.read_cycle_on_time = AsyncMock()
    return device


async def test_device_callback_pushes_state(hass):
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    device = make_device()
    coordinator = AukCoordinator(hass, entry, device)
    push = device.register_callback.call_args[0][0]
    device.state.light = AukLightState.DIM
    push()
    assert coordinator.data.light is AukLightState.DIM


async def test_poll_fails_when_disconnected(hass):
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    device = make_device()
    device.connected = False
    coordinator = AukCoordinator(hass, entry, device)
    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()
```

- [ ] **Step 5: Run the tests**

Run: `python3 -m pytest tests/ -v`
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add custom_components/auk_mini2/ tests/test_coordinator.py
git commit -m "feat: coordinator, entity base, and integration setup/teardown"
```

---

### Task 8: Entities — select, time, button

**Files:**
- Create: `custom_components/auk_mini2/select.py`
- Create: `custom_components/auk_mini2/time.py`
- Create: `custom_components/auk_mini2/button.py`
- Create: `tests/test_entities.py`

**Interfaces:**
- Consumes: `AukEntity`, `AukCoordinator` (`entry.runtime_data`), `AukMini2.set_state / set_schedule / sync_clock`, `AukLightState`, `AukError`.
- Produces: the three user-facing entities. Translation keys `garden_light`, `cycle_start`, `sync_clock` must match Task 1's `strings.json` exactly.

- [ ] **Step 1: Write the platforms**

`custom_components/auk_mini2/select.py`:
```python
"""Garden light: full / dim / off — 1:1 with the device's LC_STATE."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .auk_ble import AukError, AukLightState
from .coordinator import AukConfigEntry
from .entity import AukEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AukConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([AukLightSelect(entry.runtime_data)])


class AukLightSelect(AukEntity, SelectEntity):
    """The three light states. dim/off are daily overrides — the device
    reverts to full at the next cycle boundary and the entity follows."""

    _attr_translation_key = "garden_light"
    _attr_options = ["full", "dim", "off"]

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "garden_light")

    @property
    def current_option(self) -> str | None:
        state = self.coordinator.data.light
        return state.name.lower() if state is not None else None

    async def async_select_option(self, option: str) -> None:
        try:
            await self.coordinator.device.set_state(AukLightState[option.upper()])
        except AukError as err:
            raise HomeAssistantError(f"Failed to set light: {err}") from err
```

`custom_components/auk_mini2/time.py`:
```python
"""Daily light-cycle start time (the 16h/8h ratio is fixed by the device)."""
from __future__ import annotations

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .auk_ble import AukError
from .coordinator import AukConfigEntry
from .entity import AukEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AukConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([AukCycleStartTime(entry.runtime_data)])


class AukCycleStartTime(AukEntity, TimeEntity):
    """Reads decode the device timestamp to a time-of-day; writes anchor to
    the next occurrence (today if still ahead, otherwise tomorrow)."""

    _attr_translation_key = "cycle_start"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "cycle_start")

    @property
    def native_value(self) -> time | None:
        return self.coordinator.data.cycle_on_time

    async def async_set_value(self, value: time) -> None:
        try:
            await self.coordinator.device.set_schedule(value)
        except AukError as err:
            raise HomeAssistantError(str(err)) from err
```

`custom_components/auk_mini2/button.py`:
```python
"""Manual device-clock resync (no NTP on the device; it drifts)."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .auk_ble import AukError
from .coordinator import AukConfigEntry
from .entity import AukEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AukConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([AukSyncClockButton(entry.runtime_data)])


class AukSyncClockButton(AukEntity, ButtonEntity):
    """Push the current wall-clock time to the device."""

    _attr_translation_key = "sync_clock"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "sync_clock")

    async def async_press(self) -> None:
        try:
            await self.coordinator.device.sync_clock()
        except AukError as err:
            raise HomeAssistantError(str(err)) from err
```

- [ ] **Step 2: Write the entity mapping test**

`tests/test_entities.py`:
```python
"""Entity mapping logic (pure — mocked coordinator, no HA setup)."""
from __future__ import annotations

from unittest.mock import MagicMock

from custom_components.auk_mini2.auk_ble import AukLightState, AukState
from custom_components.auk_mini2.select import AukLightSelect


def make_coordinator(light):
    coordinator = MagicMock()
    coordinator.device.address = "AA:BB:CC:DD:EE:FF"
    coordinator.data = AukState(light=light)
    return coordinator


def test_current_option_maps_state():
    assert AukLightSelect(make_coordinator(AukLightState.FULL)).current_option == "full"
    assert AukLightSelect(make_coordinator(AukLightState.DIM)).current_option == "dim"
    assert AukLightSelect(make_coordinator(AukLightState.OFF)).current_option == "off"
    assert AukLightSelect(make_coordinator(None)).current_option is None


def test_options_match_strings_json():
    import json
    from pathlib import Path

    strings = json.loads(
        Path("custom_components/auk_mini2/strings.json").read_text()
    )
    ui_states = set(strings["entity"]["select"]["garden_light"]["state"])
    assert ui_states == set(AukLightSelect._attr_options)
```

- [ ] **Step 3: Run the full suite**

Run: `python3 -m pytest tests/ -v`
Expected: all pass.

- [ ] **Step 4: Commit**

```bash
git add custom_components/auk_mini2/select.py custom_components/auk_mini2/time.py custom_components/auk_mini2/button.py tests/test_entities.py
git commit -m "feat: select/time/button entities"
```

---

### Task 9: Final verification

**Files:**
- Modify: none expected (fix anything the checks surface).

**Interfaces:**
- Consumes: everything above.
- Produces: a green, installable integration.

- [ ] **Step 1: Full test suite**

Run: `python3 -m pytest tests/ -v`
Expected: all pass, zero warnings that indicate bugs (deprecation noise from HA internals is fine).

- [ ] **Step 2: Import + syntax sanity**

Run: `python3 -m compileall -q custom_components/ && python3 -c "import ast, pathlib; [ast.parse(p.read_text()) for p in pathlib.Path('custom_components').rglob('*.py')]; print('OK')"`
Expected: `OK`.

- [ ] **Step 3: Verify auk_ble.py is HA-free**

Run: `grep -n "homeassistant" custom_components/auk_mini2/auk_ble.py; echo "exit=$?"`
Expected: no matches, `exit=1`.

- [ ] **Step 4: Verify strings.json == translations/en.json**

Run: `diff custom_components/auk_mini2/strings.json custom_components/auk_mini2/translations/en.json && echo IDENTICAL`
Expected: `IDENTICAL`.

- [ ] **Step 5: Commit any fixes**

```bash
git add -A
git commit -m "chore: final verification fixes" || echo "nothing to fix"
```

---

## Manual verification (post-implementation, requires the physical device — NOT for the implementing agent)

1. Copy `custom_components/auk_mini2/` to the HA instance, restart HA.
2. Confirm the discovery notification appears; complete the flow.
3. Flip the select through full/dim/off; confirm the physical light follows.
4. Set the cycle start time; verify in the Auk app (after disabling the config entry to free the connection).
5. Power-cycle the garden; confirm entities go unavailable and recover.

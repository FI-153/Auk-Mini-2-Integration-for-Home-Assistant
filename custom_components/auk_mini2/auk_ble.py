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
from bleak.exc import BleakError
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection

_LOGGER = logging.getLogger(__name__)

LOCAL_NAME = "Auk Mini 2"
WRITE_UUID = "3a916589-a0b1-4d38-4d38-8f8ecc94ff01"
NOTIFY_UUID = "3a916589-a0b1-4d38-4d38-8f8ecc94ff02"

FRAME_CAP = 4096  # per aukctl: cap the reassembly buffer
QUIET_WINDOW = 0.05  # drain unsolicited notifications until 50 ms of silence
RESPONSE_TIMEOUT = 5.0
# Marginal links occasionally lose a notification; every command is a read or
# an absolute-value write, so re-sending is always safe.
REQUEST_ATTEMPTS = 2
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
    """LC_STATE values.

    01/02/03 are manual overrides (button/app/us). 00 is not in aukctl's
    protocol notes but is what real hardware reports when no override is
    active and the light simply follows its daily cycle — including after
    the device's daily reset of overrides.
    """

    AUTO = "00"
    FULL = "01"
    DIM = "02"
    OFF = "03"


class AukGrowthMode(Enum):
    """MODE values, mapped on real hardware 2026-08-01 (LED colors in
    parentheses). Both READ and WRITE are accepted; the device echoes."""

    HERBS = "00"  # Herbs & Salads (green)
    FRUIT = "01"  # Fruit & Veggies (orange)
    SLOW = "02"  # Slow / holiday (blue)


def cycle_on_hours(mode: AukGrowthMode | None) -> int:
    """Keep the 16-hour default for older firmware without MODE READ."""
    # https://support.auk.com/en/articles/15624402-how-to-control-the-light-auk-mini-2
    return 20 if mode is AukGrowthMode.FRUIT else 16


@dataclass
class AukState:
    """Last known device state."""

    light: AukLightState | None = None
    cycle_on_time: time | None = None
    growth_mode: AukGrowthMode | None = None
    # Device clock minus local wall-clock, in seconds (positive = device fast).
    clock_drift: int | None = None
    fw_version: str | None = None
    # Last non-off light state seen — lets a turn-on restore the previous
    # intensity. In-memory only; defaults to full after a restart.
    last_intensity: AukLightState | None = None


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
    return datetime.fromtimestamp(int.from_bytes(raw, "big"), tz=timezone.utc).replace(
        tzinfo=None
    )


def in_on_window(start: time, now: datetime, mode: AukGrowthMode | None = None) -> bool:
    """True if `now` falls inside the on-window anchored at `start`.

    Used to derive the physical light state while the device is in AUTO.
    """
    anchor = now.replace(
        hour=start.hour, minute=start.minute, second=start.second, microsecond=0
    )
    if anchor > now:
        anchor -= timedelta(days=1)
    return (now - anchor) < timedelta(hours=cycle_on_hours(mode))


def parse_line(line: str) -> tuple[str, str] | None:
    """Split 'LC_STATE 01' -> ('LC_STATE', '01'). None for blank lines."""
    line = line.strip()
    if not line:
        return None
    key, _, operand = line.partition(" ")
    return key, operand.strip()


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
                    if self.state.light in (AukLightState.FULL, AukLightState.DIM):
                        self.state.last_intensity = self.state.light
            elif key == "LIGHT_CYCLE_ON_TIME" and operand:
                with suppress(ValueError):
                    self.state.cycle_on_time = decode_wallclock(operand).time()
            elif key == "MODE" and operand:
                with suppress(ValueError):
                    self.state.growth_mode = AukGrowthMode(operand)
            elif key == "TIME" and operand:
                # TIME READ answers 12 bytes (epoch + zero padding); the echo
                # of TIME WRITE answers 4. Either way the clock is the first 4.
                with suppress(ValueError):
                    device_time = decode_wallclock(" ".join(operand.split()[:4]))
                    self.state.clock_drift = round(
                        (device_time - self._now()).total_seconds()
                    )
            elif key == "FW_VERSION" and operand:
                with suppress(ValueError):
                    self.state.fw_version = ".".join(
                        str(int(byte, 16)) for byte in operand.split()
                    )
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
            for attempt in range(1, REQUEST_ATTEMPTS + 1):
                await self._drain()
                _LOGGER.debug("%s: -> %s", self.address, command)
                try:
                    await client.write_gatt_char(
                        WRITE_UUID, f"{command}\n".encode("ascii"), response=True
                    )
                except BleakError as err:
                    # Sick link (seen live: ATT 0x0E on every write while the
                    # connection stayed up). Drop it so _maintain() rebuilds
                    # it and the device's only slot is freed meanwhile.
                    await self._disconnect()
                    raise AukConnectionError(
                        f"{self.address}: write failed for {command!r}: {err}"
                    ) from err
                try:
                    async with asyncio.timeout(RESPONSE_TIMEOUT):
                        while True:
                            line = await self._lines.get()
                            if line.startswith("ERR"):
                                # e.g. "ERR 04" for unknown verbs — fail fast
                                # instead of waiting out the timeout.
                                raise AukProtocolError(
                                    f"{self.address}: device rejected"
                                    f" {command!r}: {line}"
                                )
                            matched = (
                                (line == expected)
                                if exact
                                else line.startswith(expected)
                            )
                            if matched:
                                return line
                except TimeoutError:
                    if attempt < REQUEST_ATTEMPTS:
                        _LOGGER.debug(
                            "%s: no response to %r (attempt %d/%d), retrying",
                            self.address,
                            command,
                            attempt,
                            REQUEST_ATTEMPTS,
                        )
                        continue
                    await self._disconnect()
                    raise AukProtocolError(
                        f"{self.address}: no matching response to {command!r}"
                        f" after {REQUEST_ATTEMPTS} attempts"
                    ) from None
            raise AssertionError("unreachable")

    # --- operations ---------------------------------------------------------

    async def read_state(self) -> AukLightState | None:
        line = await self._request("LC_STATE READ", "LC_STATE ", exact=False)
        operand = line.partition(" ")[2]
        try:
            return AukLightState(operand)
        except ValueError:
            # Unknown future firmware states must not be fatal: keep the last
            # known state and let the next poll or notification settle it.
            _LOGGER.debug("%s: unrecognized light state %r", self.address, operand)
            return None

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

    async def read_mode(self) -> AukGrowthMode | None:
        """None when unsupported (older firmware answers ERR) or unmapped."""
        try:
            line = await self._request("MODE READ", "MODE ", exact=False)
        except AukProtocolError as err:
            _LOGGER.debug("%s: MODE READ failed: %s", self.address, err)
            return None
        operand = line.partition(" ")[2]
        try:
            return AukGrowthMode(operand)
        except ValueError:
            _LOGGER.debug("%s: unrecognized growth mode %r", self.address, operand)
            return None

    async def set_mode(self, value: AukGrowthMode) -> None:
        await self._request(
            f"MODE WRITE {value.value}", f"MODE {value.value}", exact=True
        )

    async def read_device_time(self) -> None:
        """Refresh state.clock_drift (set by the TIME line handler)."""
        with suppress(AukProtocolError):
            await self._request("TIME READ", "TIME ", exact=False)

    async def read_fw_version(self) -> None:
        with suppress(AukProtocolError):
            await self._request("FW_VERSION READ", "FW_VERSION ", exact=False)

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
            raise AukProtocolError(f"clock synced, schedule unchanged: {err}") from err
        readback = await self.read_cycle_on_time()
        if (readback.hour, readback.minute) != (value.hour, value.minute):
            raise AukProtocolError(
                f"schedule readback mismatch: device has {readback}, wanted {value}"
            )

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
        try:
            await client.start_notify(NOTIFY_UUID, self._handle_notify)
        except BaseException:
            with suppress(Exception):
                await client.disconnect()
            raise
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
        # Wake _maintain() even when bleak's disconnected-callback doesn't fire.
        self._disconnected.set()

    async def _refresh(self) -> None:
        await self.read_state()
        await self.read_cycle_on_time()
        await self.read_mode()
        await self.read_device_time()
        await self.read_fw_version()

    async def start(self) -> None:
        """Connect (raising on failure) and keep the connection alive."""
        await self._connect()
        try:
            await self._refresh()
            await self.sync_clock()
        except BaseException:
            # The Auk accepts a single client: a leaked connection locks
            # ourselves (and the app) out until the device resets.
            await self._disconnect()
            raise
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
                    await self._disconnect()
                    _LOGGER.debug(
                        "%s: reconnect failed (%s), retrying in %.0fs",
                        self.address,
                        err,
                        delay,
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

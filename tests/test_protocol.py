"""Framing, request/response matching, and light-state operations."""

from __future__ import annotations

import pytest
from bleak.exc import BleakError

import custom_components.auk_mini2.auk_ble as auk_ble
from custom_components.auk_mini2.auk_ble import (
    AukConnectionError,
    AukGrowthMode,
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


async def test_last_intensity_survives_turning_off(device):
    dev, _client = device
    dev._handle_notify(None, bytearray(b"LC_STATE 02\n"))
    dev._handle_notify(None, bytearray(b"LC_STATE 03\n"))
    assert dev.state.light is AukLightState.OFF
    assert dev.state.last_intensity is AukLightState.DIM


async def test_read_cycle_on_time(device):
    dev, client = device
    client.responder = lambda cmd: (
        ["LIGHT_CYCLE_ON_TIME 3B 9A CA 00"] if cmd == "LIGHT_CYCLE_ON_TIME READ" else []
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


async def test_read_state_unknown_operand_is_tolerated(device):
    """A future firmware state we don't know must not be fatal."""
    dev, client = device
    client.responder = lambda cmd: ["LC_STATE 7F"] if cmd == "LC_STATE READ" else []
    assert await dev.read_state() is None
    assert dev.state.light is None  # unknown operand never overwrites state


async def test_read_state_auto(device):
    """LC_STATE 00 = auto: no manual override, light follows the daily cycle."""
    dev, client = device
    client.responder = lambda cmd: ["LC_STATE 00"] if cmd == "LC_STATE READ" else []
    assert await dev.read_state() is AukLightState.AUTO
    assert dev.state.light is AukLightState.AUTO


async def test_auto_does_not_clobber_last_intensity(device):
    dev, _client = device
    dev._handle_notify(None, bytearray(b"LC_STATE 02\n"))
    dev._handle_notify(None, bytearray(b"LC_STATE 00\n"))
    assert dev.state.light is AukLightState.AUTO
    assert dev.state.last_intensity is AukLightState.DIM


async def test_err_response_fails_fast(device):
    dev, client = device
    client.responder = lambda cmd: ["ERR 04"]
    with pytest.raises(AukProtocolError, match="ERR 04"):
        await dev.set_state(AukLightState.FULL)


async def test_read_and_set_mode(device):
    dev, client = device
    client.responder = lambda cmd: ["MODE 01"] if cmd == "MODE READ" else []
    assert await dev.read_mode() is AukGrowthMode.FRUIT
    assert dev.state.growth_mode is AukGrowthMode.FRUIT

    from .conftest import echo_responder

    client.responder = echo_responder
    await dev.set_mode(AukGrowthMode.SLOW)
    assert dev.state.growth_mode is AukGrowthMode.SLOW


async def test_read_mode_tolerates_err(device):
    dev, client = device
    client.responder = lambda cmd: ["ERR 04"]
    assert await dev.read_mode() is None


async def test_time_read_updates_clock_drift(device):
    from datetime import datetime

    dev, _client = device
    dev._now = lambda: datetime(2001, 9, 9, 1, 46, 30)  # 10 s behind the device
    dev._handle_notify(None, bytearray(b"TIME 3B 9A CA 00 00 00 00 00 00 00 00 00\n"))
    assert dev.state.clock_drift == 10


async def test_fw_version_parsed(device):
    dev, _client = device
    dev._handle_notify(None, bytearray(b"FW_VERSION 01 00 00 00\n"))
    assert dev.state.fw_version == "1.0.0.0"


async def test_request_retries_once_after_lost_response(device, monkeypatch):
    """A single lost notification (marginal link) must not fail the request."""
    dev, client = device
    monkeypatch.setattr(auk_ble, "RESPONSE_TIMEOUT", 0.05)
    calls = {"n": 0}

    def flaky(cmd):
        calls["n"] += 1
        return [] if calls["n"] == 1 else ["LC_STATE 01"]

    client.responder = flaky
    assert await dev.read_state() is AukLightState.FULL
    assert client.writes == ["LC_STATE READ", "LC_STATE READ"]
    assert client.is_connected


async def test_request_disconnects_when_write_fails(device):
    """A GATT-level write error (sick link, e.g. ATT 0x0E "Unlikely Error")
    must drop the connection so the maintain loop can rebuild it — holding
    the dead link keeps the device's only slot occupied and stops it
    advertising."""
    dev, client = device

    async def broken_write(uuid, data, response=True):
        raise BleakError("GATT Protocol Error: Unlikely Error")

    client.write_gatt_char = broken_write
    with pytest.raises(AukConnectionError):
        await dev.read_state()
    assert client.is_connected is False
    assert dev._disconnected.is_set()


async def test_request_disconnects_after_all_attempts_time_out(device, monkeypatch):
    """A link that accepts writes but never answers is equally sick."""
    dev, client = device
    monkeypatch.setattr(auk_ble, "RESPONSE_TIMEOUT", 0.05)
    client.responder = lambda cmd: []
    with pytest.raises(AukProtocolError):
        await dev.read_state()
    assert client.writes == ["LC_STATE READ", "LC_STATE READ"]
    assert client.is_connected is False
    assert dev._disconnected.is_set()

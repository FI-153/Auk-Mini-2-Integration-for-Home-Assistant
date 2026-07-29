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

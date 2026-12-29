"""Entity mapping logic (pure — mocked coordinator, no HA setup)."""

from __future__ import annotations

from datetime import time
from unittest.mock import AsyncMock, MagicMock

from custom_components.auk_mini2.auk_ble import AukLightState, AukState
from custom_components.auk_mini2.light import AukLight
from custom_components.auk_mini2.select import AukLightSelect
from custom_components.auk_mini2.time import AukCycleFinishTime


def make_coordinator(light, last_intensity=None):
    coordinator = MagicMock()
    coordinator.device.address = "AA:BB:CC:DD:EE:FF"
    coordinator.device.set_state = AsyncMock()
    coordinator.data = AukState(light=light, last_intensity=last_intensity)
    return coordinator


def make_time_coordinator(cycle_on_time):
    coordinator = MagicMock()
    coordinator.device.address = "AA:BB:CC:DD:EE:FF"
    coordinator.device.set_schedule = AsyncMock()
    coordinator.data = AukState(cycle_on_time=cycle_on_time)
    return coordinator


def test_current_option_maps_state():
    assert AukLightSelect(make_coordinator(AukLightState.FULL)).current_option == "full"
    assert AukLightSelect(make_coordinator(AukLightState.DIM)).current_option == "dim"
    # off is not an intensity — the light entity owns on/off
    assert AukLightSelect(make_coordinator(AukLightState.OFF)).current_option is None
    assert AukLightSelect(make_coordinator(None)).current_option is None


def test_options_match_strings_json():
    import json
    from pathlib import Path

    strings = json.loads(Path("custom_components/auk_mini2/strings.json").read_text())
    ui_states = set(strings["entity"]["select"]["light_intensity"]["state"])
    # HA's ABCCachedProperties metaclass turns a class-body `_attr_options`
    # into a descriptor, so read the public `options` off an instance.
    assert ui_states == set(AukLightSelect(make_coordinator(None)).options)


def test_light_is_on_maps_state():
    assert AukLight(make_coordinator(AukLightState.FULL)).is_on is True
    assert AukLight(make_coordinator(AukLightState.DIM)).is_on is True
    assert AukLight(make_coordinator(AukLightState.OFF)).is_on is False
    assert AukLight(make_coordinator(None)).is_on is None


async def test_light_turn_on_off():
    light = AukLight(coordinator := make_coordinator(AukLightState.OFF))
    await light.async_turn_on()
    coordinator.device.set_state.assert_awaited_once_with(AukLightState.FULL)

    coordinator.device.set_state.reset_mock()
    await light.async_turn_off()
    coordinator.device.set_state.assert_awaited_once_with(AukLightState.OFF)


async def test_light_turn_on_restores_last_intensity():
    light = AukLight(
        coordinator := make_coordinator(
            AukLightState.OFF, last_intensity=AukLightState.DIM
        )
    )
    await light.async_turn_on()
    coordinator.device.set_state.assert_awaited_once_with(AukLightState.DIM)


def test_cycle_finish_native_value_wraps_midnight():
    assert AukCycleFinishTime(make_time_coordinator(time(6, 0))).native_value == time(
        22, 0
    )
    assert AukCycleFinishTime(make_time_coordinator(time(14, 0))).native_value == time(
        6, 0
    )


def test_cycle_finish_native_value_none_when_unset():
    assert AukCycleFinishTime(make_time_coordinator(None)).native_value is None


async def test_cycle_finish_set_value_wraps_midnight():
    finish = AukCycleFinishTime(coordinator := make_time_coordinator(time(6, 0)))
    await finish.async_set_value(time(22, 0))
    coordinator.device.set_schedule.assert_awaited_once_with(time(6, 0))

    coordinator.device.set_schedule.reset_mock()
    await finish.async_set_value(time(6, 0))
    coordinator.device.set_schedule.assert_awaited_once_with(time(14, 0))


def test_cycle_progress_math():
    from datetime import datetime

    from custom_components.auk_mini2.sensor import _progress

    # daytime cycle: start 06:00 -> finish 22:00
    assert _progress(time(6, 0), datetime(2026, 7, 29, 14, 0)) == 50
    assert _progress(time(6, 0), datetime(2026, 7, 29, 5, 0)) == 0
    assert _progress(time(6, 0), datetime(2026, 7, 29, 23, 0)) == 100
    # overnight cycle: start 14:00 -> finish 06:00 next day
    assert _progress(time(14, 0), datetime(2026, 7, 30, 2, 0)) == 75
    assert _progress(time(14, 0), datetime(2026, 7, 29, 15, 0)) == 6
    assert _progress(time(14, 0), datetime(2026, 7, 29, 13, 0)) == 100


def test_cycle_progress_none_when_unset():
    from custom_components.auk_mini2.sensor import AukCycleProgressSensor

    assert AukCycleProgressSensor(make_time_coordinator(None)).native_value is None


def test_next_transitions_in_on_window():
    from datetime import datetime

    from custom_components.auk_mini2.sensor import _next_transitions

    next_on, next_off = _next_transitions(time(6, 0), datetime(2026, 7, 29, 14, 0))
    assert next_on == datetime(2026, 7, 30, 6, 0)
    assert next_off == datetime(2026, 7, 29, 22, 0)


def test_next_transitions_in_off_window():
    from datetime import datetime

    from custom_components.auk_mini2.sensor import _next_transitions

    next_on, next_off = _next_transitions(time(6, 0), datetime(2026, 7, 29, 23, 0))
    assert next_on == datetime(2026, 7, 30, 6, 0)
    assert next_off == datetime(2026, 7, 30, 22, 0)


def test_next_transitions_before_todays_start():
    from datetime import datetime

    from custom_components.auk_mini2.sensor import _next_transitions

    next_on, next_off = _next_transitions(time(6, 0), datetime(2026, 7, 29, 5, 0))
    assert next_on == datetime(2026, 7, 29, 6, 0)
    assert next_off == datetime(2026, 7, 29, 22, 0)


def test_next_transitions_overnight_cycle():
    from datetime import datetime

    from custom_components.auk_mini2.sensor import _next_transitions

    next_on, next_off = _next_transitions(time(14, 0), datetime(2026, 7, 29, 2, 0))
    assert next_on == datetime(2026, 7, 29, 14, 0)
    assert next_off == datetime(2026, 7, 29, 6, 0)


def test_next_light_on_off_none_when_unset():
    from custom_components.auk_mini2.sensor import (
        AukNextLightOffSensor,
        AukNextLightOnSensor,
    )

    assert AukNextLightOnSensor(make_time_coordinator(None)).native_value is None
    assert AukNextLightOffSensor(make_time_coordinator(None)).native_value is None


def test_in_on_window():
    from datetime import datetime

    from custom_components.auk_mini2.auk_ble import in_on_window

    assert in_on_window(time(6, 0), datetime(2026, 8, 1, 14, 0)) is True
    assert in_on_window(time(6, 0), datetime(2026, 8, 1, 23, 0)) is False
    assert in_on_window(time(6, 0), datetime(2026, 8, 1, 5, 0)) is False
    assert in_on_window(time(14, 0), datetime(2026, 8, 1, 2, 0)) is True


async def test_light_and_select_in_auto_follow_schedule(monkeypatch):
    from datetime import datetime, timezone

    from homeassistant.util import dt as dt_util

    coordinator = make_coordinator(AukLightState.AUTO)
    coordinator.data.cycle_on_time = time(6, 0)

    monkeypatch.setattr(
        dt_util, "now", lambda: datetime(2026, 8, 1, 14, 0, tzinfo=timezone.utc)
    )
    assert AukLight(coordinator).is_on is True
    assert AukLightSelect(coordinator).current_option == "auto"

    monkeypatch.setattr(
        dt_util, "now", lambda: datetime(2026, 8, 1, 23, 0, tzinfo=timezone.utc)
    )
    assert AukLight(coordinator).is_on is False
    assert AukLightSelect(coordinator).current_option == "auto"


def test_light_in_auto_without_schedule_is_unknown():
    coordinator = make_coordinator(AukLightState.AUTO)
    assert AukLight(coordinator).is_on is None
    assert AukLightSelect(coordinator).current_option == "auto"


async def test_select_auto_sends_auto():
    coordinator = make_coordinator(AukLightState.OFF)
    await AukLightSelect(coordinator).async_select_option("auto")
    coordinator.device.set_state.assert_awaited_once_with(AukLightState.AUTO)


def test_growth_mode_select_mapping():
    from custom_components.auk_mini2.auk_ble import AukGrowthMode
    from custom_components.auk_mini2.select import AukGrowthModeSelect

    coordinator = make_coordinator(None)
    coordinator.data.growth_mode = AukGrowthMode.FRUIT
    assert AukGrowthModeSelect(coordinator).current_option == "fruit"
    coordinator.data.growth_mode = None
    assert AukGrowthModeSelect(coordinator).current_option is None


async def test_growth_mode_select_sends_mode():
    from unittest.mock import AsyncMock

    from custom_components.auk_mini2.auk_ble import AukGrowthMode
    from custom_components.auk_mini2.select import AukGrowthModeSelect

    coordinator = make_coordinator(None)
    coordinator.device.set_mode = AsyncMock()
    await AukGrowthModeSelect(coordinator).async_select_option("slow")
    coordinator.device.set_mode.assert_awaited_once_with(AukGrowthMode.SLOW)


def test_growth_mode_options_match_strings_json():
    import json
    from pathlib import Path

    from custom_components.auk_mini2.select import AukGrowthModeSelect

    strings = json.loads(Path("custom_components/auk_mini2/strings.json").read_text())
    ui_states = set(strings["entity"]["select"]["growth_mode"]["state"])
    assert ui_states == set(AukGrowthModeSelect(make_coordinator(None)).options)


def test_clock_drift_sensor():
    from custom_components.auk_mini2.sensor import AukClockDriftSensor

    coordinator = make_time_coordinator(None)
    coordinator.data.clock_drift = -42
    assert AukClockDriftSensor(coordinator).native_value == -42


async def test_cycle_follows_growth_mode_without_changing_start(monkeypatch):
    """Changing mode updates existing entities, including the inverse finish write."""
    from datetime import UTC, datetime

    from homeassistant.util import dt as dt_util

    from custom_components.auk_mini2.auk_ble import AukGrowthMode
    from custom_components.auk_mini2.sensor import (
        AukCycleProgressSensor,
        AukNextLightOffSensor,
        AukNextLightOnSensor,
    )

    now = datetime(2026, 8, 1, 22, tzinfo=UTC)
    monkeypatch.setattr(dt_util, "now", lambda: now)
    coordinator = make_time_coordinator(time(5))
    coordinator.data.light = AukLightState.AUTO
    finish = AukCycleFinishTime(coordinator)
    progress = AukCycleProgressSensor(coordinator)
    next_on = AukNextLightOnSensor(coordinator)
    next_off = AukNextLightOffSensor(coordinator)
    light = AukLight(coordinator)

    for mode in (AukGrowthMode.HERBS, AukGrowthMode.FRUIT, AukGrowthMode.SLOW, None):
        coordinator.data.growth_mode = mode
        fruit = mode is AukGrowthMode.FRUIT
        assert finish.native_value == (time(1) if fruit else time(21))
        assert progress.native_value == (85 if fruit else 100)
        assert next_on.native_value == now.replace(day=2, hour=5)
        assert next_off.native_value == now.replace(day=2, hour=1 if fruit else 21)
        assert light.is_on is fruit

        await finish.async_set_value(finish.native_value)
        coordinator.device.set_schedule.assert_awaited_once_with(time(5))
        coordinator.device.set_schedule.reset_mock()


def test_fruit_at_midnight_and_exact_finish(monkeypatch):
    from datetime import UTC, datetime

    from homeassistant.util import dt as dt_util

    from custom_components.auk_mini2.auk_ble import AukGrowthMode
    from custom_components.auk_mini2.sensor import AukNextLightOffSensor

    coordinator = make_time_coordinator(time(5))
    coordinator.data.growth_mode = AukGrowthMode.FRUIT
    coordinator.data.light = AukLightState.AUTO
    light = AukLight(coordinator)
    next_off = AukNextLightOffSensor(coordinator)
    now = datetime(2026, 8, 2, 0, tzinfo=UTC)
    monkeypatch.setattr(dt_util, "now", lambda: now)
    assert light.is_on is True
    assert next_off.native_value == now.replace(hour=1)

    now = now.replace(hour=1)
    assert light.is_on is False
    assert next_off.native_value == now.replace(day=3)
    coordinator.data.light = AukLightState.DIM
    assert light.is_on is True

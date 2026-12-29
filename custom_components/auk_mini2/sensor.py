"""Progress through the daily light-on window, as a percentage."""

from __future__ import annotations

from datetime import datetime, time, timedelta

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .auk_ble import AukGrowthMode, cycle_on_hours
from .coordinator import AukConfigEntry
from .entity import AukEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AukConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(
        [
            AukCycleProgressSensor(entry.runtime_data),
            AukNextLightOnSensor(entry.runtime_data),
            AukNextLightOffSensor(entry.runtime_data),
            AukClockDriftSensor(entry.runtime_data),
        ]
    )


def _progress(start_t: time, now: datetime, mode: AukGrowthMode | None = None) -> int:
    """Percent elapsed of the on-window anchored at today's start, 0..100.

    Overnight cycles (a start late enough that the on-window crosses
    midnight): a `now` before today's start belongs to yesterday's
    still-running window, so it counts from yesterday's anchor.
    """
    start = now.replace(
        hour=start_t.hour, minute=start_t.minute, second=start_t.second, microsecond=0
    )
    finish = start + timedelta(hours=cycle_on_hours(mode))
    current = now
    if finish.date() > start.date() and current < start:
        current += timedelta(days=1)
    pct = (current - start) / (finish - start) * 100
    return round(min(100.0, max(0.0, pct)))


class AukCycleProgressSensor(AukEntity, SensorEntity):
    """Recomputed on every coordinator update (push or the 5-minute poll),
    so the value advances in ~0.5 % steps at worst."""

    _attr_translation_key = "cycle_progress"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "cycle_progress")

    @property
    def native_value(self) -> int | None:
        start = self.coordinator.data.cycle_on_time
        if start is None:
            return None
        return _progress(start, dt_util.now(), self.coordinator.data.growth_mode)


def _next_transitions(
    start_t: time, now: datetime, mode: AukGrowthMode | None = None
) -> tuple[datetime, datetime]:
    """Next light-on and light-off timestamps, anchored at the daily start time.

    During the on-window the next finish belongs to the current cycle.
    Otherwise it belongs to the cycle beginning at `next_on`.
    """
    anchor = now.replace(
        hour=start_t.hour, minute=start_t.minute, second=start_t.second, microsecond=0
    )
    most_recent_start = anchor if anchor <= now else anchor - timedelta(days=1)
    next_on = anchor if anchor > now else anchor + timedelta(days=1)
    duration = timedelta(hours=cycle_on_hours(mode))
    next_off = most_recent_start + duration
    if next_off <= now:
        next_off = next_on + duration
    return next_on, next_off


class AukNextLightOnSensor(AukEntity, SensorEntity):
    """Timestamp of the next light-on transition, recomputed each coordinator update."""

    _attr_translation_key = "next_light_on"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "next_light_on")

    @property
    def native_value(self) -> datetime | None:
        start = self.coordinator.data.cycle_on_time
        if start is None:
            return None
        return _next_transitions(
            start, dt_util.now(), self.coordinator.data.growth_mode
        )[0]


class AukNextLightOffSensor(AukEntity, SensorEntity):
    """Timestamp of the next light-off transition, recomputed each coordinator update."""

    _attr_translation_key = "next_light_off"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "next_light_off")

    @property
    def native_value(self) -> datetime | None:
        start = self.coordinator.data.cycle_on_time
        if start is None:
            return None
        return _next_transitions(
            start, dt_util.now(), self.coordinator.data.growth_mode
        )[1]


class AukClockDriftSensor(AukEntity, SensorEntity):
    """Device clock minus local wall-clock (positive = device runs fast).

    The device has no NTP; we already re-sync daily, this shows how far it
    wanders between syncs. Refreshed on every poll via TIME READ."""

    _attr_translation_key = "clock_drift"
    _attr_native_unit_of_measurement = UnitOfTime.SECONDS
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "clock_drift")

    @property
    def native_value(self) -> int | None:
        return self.coordinator.data.clock_drift

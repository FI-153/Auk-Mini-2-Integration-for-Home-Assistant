"""Progress through the daily 16 h light-on window, as a percentage."""

from __future__ import annotations

from datetime import datetime, time, timedelta

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .auk_ble import CYCLE_ON_HOURS
from .coordinator import AukConfigEntry
from .entity import AukEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AukConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([AukCycleProgressSensor(entry.runtime_data)])


def _progress(start_t: time, now: datetime) -> int:
    """Percent elapsed of the on-window anchored at today's start, 0..100.

    Overnight cycles (a start late enough that start + 16 h crosses
    midnight): a `now` before today's start belongs to yesterday's
    still-running window, so it counts from yesterday's anchor.
    """
    start = now.replace(
        hour=start_t.hour, minute=start_t.minute, second=start_t.second, microsecond=0
    )
    finish = start + timedelta(hours=CYCLE_ON_HOURS)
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
        return _progress(start, dt_util.now())

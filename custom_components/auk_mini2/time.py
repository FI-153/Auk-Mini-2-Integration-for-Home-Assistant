"""Daily light-cycle start and finish times."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from homeassistant.components.time import TimeEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .auk_ble import AukError, cycle_on_hours
from .coordinator import AukConfigEntry
from .entity import AukEntity


def _shift(value: time, hours: int) -> time:
    """Shift a time-of-day by `hours`, wrapping around midnight."""
    return (datetime.combine(date(2000, 1, 1), value) + timedelta(hours=hours)).time()


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AukConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(
        [AukCycleStartTime(entry.runtime_data), AukCycleFinishTime(entry.runtime_data)]
    )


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


class AukCycleFinishTime(AukEntity, TimeEntity):
    """Derived from the start time + the growth mode's on-duration; writing it
    back-computes the start time the device actually stores."""

    _attr_translation_key = "cycle_finish"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "cycle_finish")

    @property
    def native_value(self) -> time | None:
        start = self.coordinator.data.cycle_on_time
        if start is None:
            return None
        return _shift(start, cycle_on_hours(self.coordinator.data.growth_mode))

    async def async_set_value(self, value: time) -> None:
        start = _shift(value, -cycle_on_hours(self.coordinator.data.growth_mode))
        try:
            await self.coordinator.device.set_schedule(start)
        except AukError as err:
            raise HomeAssistantError(str(err)) from err

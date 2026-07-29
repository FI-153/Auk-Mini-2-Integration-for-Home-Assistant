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

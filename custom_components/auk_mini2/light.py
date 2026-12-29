"""The garden light as a light entity: on/off, restoring the last intensity."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import ColorMode, LightEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from homeassistant.util import dt as dt_util

from .auk_ble import AukError, AukLightState, in_on_window
from .coordinator import AukConfigEntry
from .entity import AukEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AukConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([AukLight(entry.runtime_data)])


class AukLight(AukEntity, LightEntity):
    """Primary entity. `dim` reads as on — use the Light intensity select to
    pick between full and dim; turning on restores the last intensity seen
    (full if none is known yet, e.g. right after a restart)."""

    _attr_name = None  # primary entity: takes the device name
    _attr_color_mode = ColorMode.ONOFF
    _attr_supported_color_modes = {ColorMode.ONOFF}

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "light")

    @property
    def is_on(self) -> bool | None:
        data = self.coordinator.data
        state = data.light
        if state is None:
            return None
        if state is AukLightState.AUTO:
            # No override: the light follows its daily cycle.
            if data.cycle_on_time is None:
                return None
            return in_on_window(
                data.cycle_on_time, dt_util.now().replace(tzinfo=None), data.growth_mode
            )
        return state is not AukLightState.OFF

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(self.coordinator.data.last_intensity or AukLightState.FULL)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(AukLightState.OFF)

    async def _set(self, state: AukLightState) -> None:
        try:
            await self.coordinator.device.set_state(state)
        except AukError as err:
            raise HomeAssistantError(f"Failed to set light: {err}") from err

"""Light intensity: full / dim (turning off lives on the light entity)."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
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
    async_add_entities([AukLightSelect(entry.runtime_data)])


class AukLightSelect(AukEntity, SelectEntity):
    """Intensity only; no selection while the light is off. dim is a daily
    override — the device reverts to full at the next cycle boundary and the
    entity follows. Picking an intensity while off turns the light on."""

    _attr_translation_key = "light_intensity"
    _attr_options = ["full", "dim"]

    def __init__(self, coordinator) -> None:
        # Key stays "garden_light": renaming it would orphan existing installs'
        # entity registry entries.
        super().__init__(coordinator, "garden_light")

    @property
    def current_option(self) -> str | None:
        data = self.coordinator.data
        state = data.light
        if state is AukLightState.AUTO:
            # In auto the light runs at normal (full) intensity during the
            # on-window; outside it the light is off, so no intensity.
            if data.cycle_on_time is not None and in_on_window(
                data.cycle_on_time, dt_util.now().replace(tzinfo=None)
            ):
                return "full"
            return None
        if state is None or state is AukLightState.OFF:
            return None
        return state.name.lower()

    async def async_select_option(self, option: str) -> None:
        try:
            await self.coordinator.device.set_state(AukLightState[option.upper()])
        except AukError as err:
            raise HomeAssistantError(f"Failed to set light: {err}") from err

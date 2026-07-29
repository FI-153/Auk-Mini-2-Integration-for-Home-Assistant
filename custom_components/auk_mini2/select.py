"""Garden light: full / dim / off — 1:1 with the device's LC_STATE."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .auk_ble import AukError, AukLightState
from .coordinator import AukConfigEntry
from .entity import AukEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AukConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([AukLightSelect(entry.runtime_data)])


class AukLightSelect(AukEntity, SelectEntity):
    """The three light states. dim/off are daily overrides — the device
    reverts to full at the next cycle boundary and the entity follows."""

    _attr_translation_key = "light_intensity"
    _attr_options = ["full", "dim", "off"]

    def __init__(self, coordinator) -> None:
        # Key stays "garden_light": renaming it would orphan existing installs'
        # entity registry entries.
        super().__init__(coordinator, "garden_light")

    @property
    def current_option(self) -> str | None:
        state = self.coordinator.data.light
        return state.name.lower() if state is not None else None

    async def async_select_option(self, option: str) -> None:
        try:
            await self.coordinator.device.set_state(AukLightState[option.upper()])
        except AukError as err:
            raise HomeAssistantError(f"Failed to set light: {err}") from err

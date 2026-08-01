"""Light mode: auto (follow the daily cycle) / full / dim.

Turning off lives on the light entity. `auto` writes LC_STATE 00, which the
device accepts (verified on real hardware) to clear any manual override.
"""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .auk_ble import AukError, AukGrowthMode, AukLightState
from .coordinator import AukConfigEntry
from .entity import AukEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AukConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(
        [
            AukLightSelect(entry.runtime_data),
            AukGrowthModeSelect(entry.runtime_data),
        ]
    )


class AukLightSelect(AukEntity, SelectEntity):
    """auto follows the daily cycle; full/dim are manual overrides that the
    device itself reverts to auto at the next cycle boundary. No selection
    while the light is manually off. Picking an option while off turns the
    light back on (or hands it back to the schedule, for auto)."""

    _attr_translation_key = "light_intensity"
    _attr_options = ["auto", "full", "dim"]

    def __init__(self, coordinator) -> None:
        # Key stays "garden_light": renaming it would orphan existing installs'
        # entity registry entries.
        super().__init__(coordinator, "garden_light")

    @property
    def current_option(self) -> str | None:
        state = self.coordinator.data.light
        if state is None or state is AukLightState.OFF:
            return None
        return state.name.lower()

    async def async_select_option(self, option: str) -> None:
        try:
            await self.coordinator.device.set_state(AukLightState[option.upper()])
        except AukError as err:
            raise HomeAssistantError(f"Failed to set light: {err}") from err


class AukGrowthModeSelect(AukEntity, SelectEntity):
    """Herbs & Salads / Fruit & Veggies / Slow — the MODE verb, discovered
    by probing (scripts/probe_verbs.py) and mapped on real hardware."""

    _attr_translation_key = "growth_mode"
    _attr_options = ["herbs", "fruit", "slow"]

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "growth_mode")

    @property
    def current_option(self) -> str | None:
        mode = self.coordinator.data.growth_mode
        return mode.name.lower() if mode is not None else None

    async def async_select_option(self, option: str) -> None:
        try:
            await self.coordinator.device.set_mode(AukGrowthMode[option.upper()])
        except AukError as err:
            raise HomeAssistantError(f"Failed to set growth mode: {err}") from err

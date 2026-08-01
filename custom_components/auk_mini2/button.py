"""Buttons: manual clock resync, and the experimental return-to-auto."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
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
    async_add_entities(
        [
            AukSyncClockButton(entry.runtime_data),
            AukSetAutoButton(entry.runtime_data),
        ]
    )


class AukSyncClockButton(AukEntity, ButtonEntity):
    """Push the current wall-clock time to the device."""

    _attr_translation_key = "sync_clock"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "sync_clock")

    async def async_press(self) -> None:
        try:
            await self.coordinator.device.sync_clock()
        except AukError as err:
            raise HomeAssistantError(str(err)) from err


class AukSetAutoButton(AukEntity, ButtonEntity):
    """Send LC_STATE WRITE 00 — experimentally clears the manual override so
    the light returns to its daily cycle. Undocumented: 00 is what the device
    *reports* in auto; whether it also accepts it as a write is unverified.
    The echo check surfaces a rejection as an error in the UI."""

    _attr_translation_key = "set_auto"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "set_auto")

    async def async_press(self) -> None:
        try:
            await self.coordinator.device.set_state(AukLightState.AUTO)
        except AukError as err:
            raise HomeAssistantError(str(err)) from err

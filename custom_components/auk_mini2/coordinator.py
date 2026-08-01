"""Push-fed coordinator with a slow poll fallback.

Push: AukMini2 fires a callback on every device notification.
Poll: every 5 min re-read over the open connection — catches the device's
daily auto-revert of dim/off if it isn't announced.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .auk_ble import AukError, AukMini2, AukState
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

POLL_INTERVAL = timedelta(minutes=5)

type AukConfigEntry = ConfigEntry[AukCoordinator]


class AukCoordinator(DataUpdateCoordinator[AukState]):
    """Coordinator for one Auk Mini 2."""

    def __init__(
        self, hass: HomeAssistant, entry: AukConfigEntry, device: AukMini2
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{device.address}",
            update_interval=POLL_INTERVAL,
        )
        self.device = device
        entry.async_on_unload(device.register_callback(self._handle_device_update))

    @callback
    def _handle_device_update(self) -> None:
        self.async_set_updated_data(self.device.state)

    async def _async_update_data(self) -> AukState:
        if not self.device.connected:
            raise UpdateFailed("Auk Mini 2 is not connected")
        try:
            await self.device.read_state()
            await self.device.read_cycle_on_time()
            await self.device.read_mode()
            await self.device.read_device_time()
        except AukError as err:
            raise UpdateFailed(str(err)) from err
        return self.device.state

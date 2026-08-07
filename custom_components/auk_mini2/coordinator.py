"""Push-fed coordinator with a slow poll fallback.

Push: AukMini2 fires a callback on every device notification.
Poll: every 5 min re-read over the open connection — catches the device's
daily auto-revert of dim/off if it isn't announced.
"""

from __future__ import annotations

import logging
import time
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .auk_ble import AukError, AukMini2, AukState
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

POLL_INTERVAL = timedelta(minutes=5)

# A hard-wedged Auk (GATT stack hung; only a power-cycle revives it) must be
# surfaced to the user — the integration retries forever but cannot fix it.
UNREACHABLE_ISSUE_AFTER = timedelta(minutes=30)


def _issue_id(entry) -> str:
    return f"device_unreachable_{entry.entry_id}"


def report_unreachable(hass, entry, address: str) -> None:
    """Track a failed contact; raise a repair once the outage exceeds the threshold.

    Called opportunistically from every failed setup attempt and every failed
    poll — those loops are the heartbeat, so no timer is needed.
    """
    store = hass.data.setdefault(DOMAIN, {})
    since = store.get(entry.entry_id)
    if since is None:
        store[entry.entry_id] = time.monotonic()
        return
    if time.monotonic() - since >= UNREACHABLE_ISSUE_AFTER.total_seconds():
        ir.async_create_issue(
            hass,
            DOMAIN,
            _issue_id(entry),
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="device_unreachable",
            translation_placeholders={"name": entry.title, "address": address},
        )


def report_reachable(hass, entry) -> None:
    """Reset the outage clock and clear the repair issue, if any."""
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = None
    ir.async_delete_issue(hass, DOMAIN, _issue_id(entry))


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
            report_unreachable(self.hass, self.config_entry, self.device.address)
            raise UpdateFailed("Auk Mini 2 is not connected")
        try:
            await self.device.read_state()
            await self.device.read_cycle_on_time()
            await self.device.read_mode()
            await self.device.read_device_time()
        except AukError as err:
            raise UpdateFailed(str(err)) from err
        report_reachable(self.hass, self.config_entry)
        return self.device.state

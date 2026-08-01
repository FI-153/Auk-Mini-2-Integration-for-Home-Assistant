"""Auk Mini 2 — local BLE control of the Auk smart garden.

Protocol reverse-engineered by xraysight/aukctl (MIT).
"""

from __future__ import annotations

import asyncio
import logging
from zoneinfo import ZoneInfo

from homeassistant.components import bluetooth
from homeassistant.components.bluetooth.match import ADDRESS, BluetoothCallbackMatcher
from homeassistant.const import CONF_ADDRESS, EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady

from .auk_ble import AukMini2
from .coordinator import AukConfigEntry, AukCoordinator

_LOGGER = logging.getLogger(__name__)

# Bound how long setup may block HA bootstrap. A device that is slow to
# accept a connection (e.g. still holding the previous session's link after
# an abrupt restart) raises ConfigEntryNotReady instead, and HA keeps
# retrying in the background while boot proceeds.
SETUP_TIMEOUT = 10.0

PLATFORMS = [
    Platform.BUTTON,
    Platform.LIGHT,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.TIME,
]


async def async_setup_entry(hass: HomeAssistant, entry: AukConfigEntry) -> bool:
    """Set up the always-on connection and the coordinator."""
    address: str = entry.data[CONF_ADDRESS]
    ble_device = bluetooth.async_ble_device_from_address(
        hass, address.upper(), connectable=True
    )
    if not ble_device:
        # ponytail: plain message; the spec's async_address_reachability_diagnostics
        # is too new to rely on across HA versions — add it when the min HA
        # version in hacs.json guarantees the API exists.
        raise ConfigEntryNotReady(
            f"Auk Mini 2 {address} not found — is it in Bluetooth range?"
        )

    device = AukMini2(ble_device, ZoneInfo(hass.config.time_zone))

    @callback
    def _async_update_ble(
        service_info: bluetooth.BluetoothServiceInfoBleak,
        change: bluetooth.BluetoothChange,
    ) -> None:
        device.set_ble_device_and_advertisement_data(
            service_info.device, service_info.advertisement
        )

    entry.async_on_unload(
        bluetooth.async_register_callback(
            hass,
            _async_update_ble,
            BluetoothCallbackMatcher({ADDRESS: address.upper()}),
            bluetooth.BluetoothScanningMode.PASSIVE,
        )
    )

    coordinator = AukCoordinator(hass, entry, device)
    try:
        async with asyncio.timeout(SETUP_TIMEOUT):
            await device.start()
    except TimeoutError as err:
        raise ConfigEntryNotReady(
            f"Auk Mini 2 {address} did not connect within {SETUP_TIMEOUT:.0f}s;"
            " retrying in the background"
        ) from err
    except Exception as err:
        raise ConfigEntryNotReady(
            f"Could not connect to Auk Mini 2 {address}: {err}"
        ) from err

    entry.runtime_data = coordinator
    coordinator.async_set_updated_data(device.state)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    async def _async_stop(_event: Event) -> None:
        await device.stop()

    entry.async_on_unload(
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, _async_stop)
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: AukConfigEntry) -> bool:
    """Tear down the connection."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    await entry.runtime_data.device.stop()
    return unload_ok

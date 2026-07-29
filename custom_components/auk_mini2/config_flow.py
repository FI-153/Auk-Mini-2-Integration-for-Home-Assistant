"""Config flow: Bluetooth discovery + manual pick, with a connection probe."""

from __future__ import annotations

from datetime import timezone
from typing import Any

import voluptuous as vol
from homeassistant.components.bluetooth import (
    BluetoothServiceInfoBleak,
    async_discovered_service_info,
)
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_ADDRESS

from .auk_ble import LOCAL_NAME, AukMini2
from .const import DOMAIN


class AukMini2ConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle discovery and manual setup of an Auk Mini 2."""

    VERSION = 1

    def __init__(self) -> None:
        self._discovery_info: BluetoothServiceInfoBleak | None = None
        self._discovered: dict[str, BluetoothServiceInfoBleak] = {}

    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        await self.async_set_unique_id(discovery_info.address)
        self._abort_if_unique_id_configured()
        self._discovery_info = discovery_info
        return await self.async_step_bluetooth_confirm()

    async def async_step_bluetooth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        assert self._discovery_info is not None
        info = self._discovery_info
        if user_input is not None:
            return await self._async_probe_and_create(info)
        self._set_confirm_only()
        return self.async_show_form(
            step_id="bluetooth_confirm",
            description_placeholders={"name": info.name or LOCAL_NAME},
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            info = self._discovered[user_input[CONF_ADDRESS]]
            await self.async_set_unique_id(info.address, raise_on_progress=False)
            self._abort_if_unique_id_configured()
            return await self._async_probe_and_create(info)

        current_ids = self._async_current_ids(include_ignore=False)
        for info in async_discovered_service_info(self.hass, connectable=True):
            if info.address in current_ids:
                continue
            if (info.name or "").casefold() != LOCAL_NAME.casefold():
                continue
            self._discovered[info.address] = info
        if not self._discovered:
            return self.async_abort(reason="no_devices_found")
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_ADDRESS): vol.In(
                        {
                            address: f"{info.name} ({address})"
                            for address, info in self._discovered.items()
                        }
                    )
                }
            ),
        )

    async def _async_probe_and_create(
        self, info: BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        device = AukMini2(info.device, timezone.utc)
        try:
            await device.test_connection()
        except Exception:  # noqa: BLE001 — any probe failure means "can't connect"
            return self.async_abort(reason="cannot_connect")
        return self.async_create_entry(
            title=info.name or LOCAL_NAME,
            data={CONF_ADDRESS: info.address},
        )

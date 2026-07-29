"""Config flow smoke tests (mocked bluetooth — no radio)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from homeassistant.const import CONF_ADDRESS

from custom_components.auk_mini2.const import DOMAIN

pytestmark = pytest.mark.asyncio

ADDRESS = "AA:BB:CC:DD:EE:FF"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


def make_service_info():
    info = MagicMock()
    info.name = "Auk Mini 2"
    info.address = ADDRESS
    info.device = MagicMock()
    info.device.address = ADDRESS
    return info


async def test_user_step_no_devices_aborts(hass):
    with patch(
        "custom_components.auk_mini2.config_flow.async_discovered_service_info",
        return_value=[],
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "user"}
        )
    assert result["type"] == "abort"
    assert result["reason"] == "no_devices_found"


async def test_user_step_creates_entry(hass):
    info = make_service_info()
    with (
        patch(
            "custom_components.auk_mini2.config_flow.async_discovered_service_info",
            return_value=[info],
        ),
        patch(
            "custom_components.auk_mini2.config_flow.AukMini2.test_connection",
        ),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "user"}
        )
        assert result["type"] == "form"
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_ADDRESS: ADDRESS}
        )
    assert result["type"] == "create_entry"
    assert result["data"] == {CONF_ADDRESS: ADDRESS}


async def test_user_step_probe_failure_aborts(hass):
    info = make_service_info()
    with (
        patch(
            "custom_components.auk_mini2.config_flow.async_discovered_service_info",
            return_value=[info],
        ),
        patch(
            "custom_components.auk_mini2.config_flow.AukMini2.test_connection",
            side_effect=OSError("nope"),
        ),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "user"}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_ADDRESS: ADDRESS}
        )
    assert result["type"] == "abort"
    assert result["reason"] == "cannot_connect"

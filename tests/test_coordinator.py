"""Coordinator: push path and poll-while-disconnected."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.helpers.update_coordinator import UpdateFailed
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.auk_mini2.auk_ble import AukLightState, AukState
from custom_components.auk_mini2.const import DOMAIN
from custom_components.auk_mini2.coordinator import AukCoordinator

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


def make_device():
    device = MagicMock()
    device.address = "AA:BB:CC:DD:EE:FF"
    device.state = AukState(light=AukLightState.FULL)
    device.connected = True
    device.read_state = AsyncMock(return_value=AukLightState.FULL)
    device.read_cycle_on_time = AsyncMock()
    device.read_mode = AsyncMock()
    device.read_device_time = AsyncMock()
    return device


async def test_device_callback_pushes_state(hass):
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    device = make_device()
    coordinator = AukCoordinator(hass, entry, device)
    push = device.register_callback.call_args[0][0]
    device.state.light = AukLightState.DIM
    push()
    assert coordinator.data.light is AukLightState.DIM


async def test_poll_fails_when_disconnected(hass):
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    device = make_device()
    device.connected = False
    coordinator = AukCoordinator(hass, entry, device)
    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()

"""Entity mapping logic (pure — mocked coordinator, no HA setup)."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from custom_components.auk_mini2.auk_ble import AukLightState, AukState
from custom_components.auk_mini2.light import AukLight
from custom_components.auk_mini2.select import AukLightSelect


def make_coordinator(light):
    coordinator = MagicMock()
    coordinator.device.address = "AA:BB:CC:DD:EE:FF"
    coordinator.device.set_state = AsyncMock()
    coordinator.data = AukState(light=light)
    return coordinator


def test_current_option_maps_state():
    assert AukLightSelect(make_coordinator(AukLightState.FULL)).current_option == "full"
    assert AukLightSelect(make_coordinator(AukLightState.DIM)).current_option == "dim"
    assert AukLightSelect(make_coordinator(AukLightState.OFF)).current_option == "off"
    assert AukLightSelect(make_coordinator(None)).current_option is None


def test_options_match_strings_json():
    import json
    from pathlib import Path

    strings = json.loads(Path("custom_components/auk_mini2/strings.json").read_text())
    ui_states = set(strings["entity"]["select"]["light_intensity"]["state"])
    # HA's ABCCachedProperties metaclass turns a class-body `_attr_options`
    # into a descriptor, so read the public `options` off an instance.
    assert ui_states == set(AukLightSelect(make_coordinator(None)).options)


def test_light_is_on_maps_state():
    assert AukLight(make_coordinator(AukLightState.FULL)).is_on is True
    assert AukLight(make_coordinator(AukLightState.DIM)).is_on is True
    assert AukLight(make_coordinator(AukLightState.OFF)).is_on is False
    assert AukLight(make_coordinator(None)).is_on is None


async def test_light_turn_on_off():
    light = AukLight(coordinator := make_coordinator(AukLightState.OFF))
    await light.async_turn_on()
    coordinator.device.set_state.assert_awaited_once_with(AukLightState.FULL)

    coordinator.device.set_state.reset_mock()
    await light.async_turn_off()
    coordinator.device.set_state.assert_awaited_once_with(AukLightState.OFF)

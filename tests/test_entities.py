"""Entity mapping logic (pure — mocked coordinator, no HA setup)."""
from __future__ import annotations

from unittest.mock import MagicMock

from custom_components.auk_mini2.auk_ble import AukLightState, AukState
from custom_components.auk_mini2.select import AukLightSelect


def make_coordinator(light):
    coordinator = MagicMock()
    coordinator.device.address = "AA:BB:CC:DD:EE:FF"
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

    strings = json.loads(
        Path("custom_components/auk_mini2/strings.json").read_text()
    )
    ui_states = set(strings["entity"]["select"]["garden_light"]["state"])
    # HA's ABCCachedProperties metaclass turns a class-body `_attr_options`
    # into a descriptor, so read the public `options` off an instance.
    assert ui_states == set(AukLightSelect(make_coordinator(None)).options)

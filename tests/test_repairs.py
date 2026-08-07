"""Unreachable-device repair issue: created after the threshold, cleared on contact."""

from __future__ import annotations

from datetime import timedelta

import pytest
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import MockConfigEntry

import custom_components.auk_mini2.coordinator as coordinator_module
from custom_components.auk_mini2.const import DOMAIN
from custom_components.auk_mini2.coordinator import (
    report_reachable,
    report_unreachable,
)

pytestmark = pytest.mark.asyncio

ADDRESS = "AA:BB:CC:DD:EE:FF"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


def get_issue(hass, entry):
    registry = ir.async_get(hass)
    return registry.async_get_issue(DOMAIN, f"device_unreachable_{entry.entry_id}")


async def test_no_issue_before_threshold(hass):
    entry = MockConfigEntry(domain=DOMAIN, title="Auk Mini 2")
    entry.add_to_hass(hass)
    report_unreachable(hass, entry, ADDRESS)
    assert get_issue(hass, entry) is None


async def test_issue_created_once_threshold_elapsed(hass, monkeypatch):
    entry = MockConfigEntry(domain=DOMAIN, title="Auk Mini 2")
    entry.add_to_hass(hass)
    monkeypatch.setattr(
        coordinator_module, "UNREACHABLE_ISSUE_AFTER", timedelta(seconds=0)
    )
    report_unreachable(hass, entry, ADDRESS)  # stamps the outage start
    report_unreachable(hass, entry, ADDRESS)  # threshold (0s) elapsed -> issue
    issue = get_issue(hass, entry)
    assert issue is not None
    assert issue.severity is ir.IssueSeverity.WARNING
    assert issue.is_fixable is False


async def test_issue_cleared_when_reachable(hass, monkeypatch):
    entry = MockConfigEntry(domain=DOMAIN, title="Auk Mini 2")
    entry.add_to_hass(hass)
    monkeypatch.setattr(
        coordinator_module, "UNREACHABLE_ISSUE_AFTER", timedelta(seconds=0)
    )
    report_unreachable(hass, entry, ADDRESS)
    report_unreachable(hass, entry, ADDRESS)
    assert get_issue(hass, entry) is not None
    report_reachable(hass, entry)
    assert get_issue(hass, entry) is None
    # A fresh outage starts the clock from zero again.
    report_unreachable(hass, entry, ADDRESS)
    assert get_issue(hass, entry) is None


from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.auk_mini2.coordinator import AukCoordinator

from .test_coordinator import make_device


async def test_coordinator_polls_drive_the_repair(hass, monkeypatch):
    entry = MockConfigEntry(domain=DOMAIN, title="Auk Mini 2")
    entry.add_to_hass(hass)
    monkeypatch.setattr(
        coordinator_module, "UNREACHABLE_ISSUE_AFTER", timedelta(seconds=0)
    )
    device = make_device()
    coordinator = AukCoordinator(hass, entry, device)

    device.connected = False
    for _ in range(2):
        with pytest.raises(UpdateFailed):
            await coordinator._async_update_data()
    assert get_issue(hass, entry) is not None

    device.connected = True
    await coordinator._async_update_data()
    assert get_issue(hass, entry) is None

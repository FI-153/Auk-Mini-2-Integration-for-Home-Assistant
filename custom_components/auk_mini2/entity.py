"""Shared entity base: device info + availability tied to the connection."""

from __future__ import annotations

from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import AukCoordinator


class AukEntity(CoordinatorEntity[AukCoordinator]):
    """Base entity for the single Auk Mini 2 device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: AukCoordinator, key: str) -> None:
        super().__init__(coordinator)
        address = coordinator.device.address
        self._attr_unique_id = f"{address}_{key}"
        self._attr_device_info = DeviceInfo(
            connections={(CONNECTION_BLUETOOTH, address)},
            name="Auk Mini 2",
            manufacturer="Auk Eco AS",
            model="Mini 2",
            sw_version=coordinator.device.state.fw_version,
        )

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.device.connected

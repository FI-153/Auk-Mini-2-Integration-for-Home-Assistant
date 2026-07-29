"""Shared fakes: a FakeClient standing in for the bleak client.

The responder is a callable (command_line: str) -> list[str]; returned lines
are injected back through the real notification path so framing, parsing and
matching are all exercised.
"""

from __future__ import annotations

from datetime import timezone

import pytest

from custom_components.auk_mini2.auk_ble import AukMini2


class FakeBLEDevice:
    address = "AA:BB:CC:DD:EE:FF"
    name = "Auk Mini 2"


class FakeClient:
    def __init__(self, device: AukMini2) -> None:
        self._device = device
        self.is_connected = True
        self.writes: list[str] = []
        self.responder = None

    async def write_gatt_char(self, uuid, data, response=True):
        command = data.decode("ascii").rstrip("\n")
        self.writes.append(command)
        if self.responder is not None:
            for line in self.responder(command):
                self._device._handle_notify(
                    None, bytearray((line + "\n").encode("ascii"))
                )

    async def disconnect(self):
        self.is_connected = False

    async def start_notify(self, uuid, cb):
        pass


def echo_responder(command: str) -> list[str]:
    """Behave like the real device for WRITE commands: echo the accepted value."""
    key, _, rest = command.partition(" ")
    verb, _, operand = rest.partition(" ")
    if verb == "WRITE":
        return [f"{key} {operand}"]
    return []


@pytest.fixture
def device():
    dev = AukMini2(FakeBLEDevice(), timezone.utc)
    client = FakeClient(dev)
    dev._client = client
    return dev, client

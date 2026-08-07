"""Connection lifecycle: start/refresh/stop, reconnect, one-shot probe."""

from __future__ import annotations

import asyncio
from datetime import timezone

import pytest
from bleak.exc import BleakError

import custom_components.auk_mini2.auk_ble as auk_ble
from custom_components.auk_mini2.auk_ble import AukConnectionError, AukMini2

from .conftest import FakeBLEDevice, FakeClient, echo_responder


def make_responder():
    def responder(command: str) -> list[str]:
        if command == "LC_STATE READ":
            return ["LC_STATE 01"]
        if command == "LIGHT_CYCLE_ON_TIME READ":
            return ["LIGHT_CYCLE_ON_TIME 3B 9A CA 00"]
        if command == "MODE READ":
            return ["MODE 00"]
        if command == "TIME READ":
            return ["TIME 3B 9A CA 00 00 00 00 00 00 00 00 00"]
        if command == "FW_VERSION READ":
            return ["FW_VERSION 01 00 00 00"]
        return echo_responder(command)

    return responder


@pytest.fixture
def connectable(monkeypatch):
    dev = AukMini2(FakeBLEDevice(), timezone.utc)
    clients: list[FakeClient] = []

    async def fake_establish_connection(klass, ble_device, name, **kwargs):
        client = FakeClient(dev)
        client.responder = make_responder()
        clients.append(client)
        return client

    monkeypatch.setattr(auk_ble, "establish_connection", fake_establish_connection)
    monkeypatch.setattr(auk_ble, "RECONNECT_MIN_DELAY", 0.01)
    monkeypatch.setattr(auk_ble, "RECONNECT_MAX_DELAY", 0.02)
    return dev, clients


async def test_start_connects_refreshes_and_syncs(connectable):
    dev, clients = connectable
    await dev.start()
    try:
        assert dev.connected
        assert dev.state.light is not None
        assert dev.state.cycle_on_time is not None
        assert any(w.startswith("TIME WRITE") for w in clients[0].writes)
    finally:
        await dev.stop()
    assert not dev.connected


async def test_start_raises_when_connect_fails(monkeypatch):
    dev = AukMini2(FakeBLEDevice(), timezone.utc)

    async def boom(*args, **kwargs):
        raise OSError("no adapter")

    monkeypatch.setattr(auk_ble, "establish_connection", boom)
    with pytest.raises(OSError):
        await dev.start()


async def test_reconnects_after_disconnect(connectable):
    dev, clients = connectable
    await dev.start()
    try:
        clients[0].is_connected = False
        dev._on_disconnect(clients[0])
        for _ in range(100):
            await asyncio.sleep(0.01)
            if len(clients) > 1 and dev.connected:
                break
        assert len(clients) > 1
        assert dev.connected
    finally:
        await dev.stop()


async def test_test_connection_probe(connectable):
    dev, clients = connectable
    await dev.test_connection()
    assert not dev.connected
    assert "LC_STATE READ" in clients[0].writes


async def test_start_disconnects_on_refresh_failure(monkeypatch):
    """A failure after connect must not leak the device's single client slot."""
    dev = AukMini2(FakeBLEDevice(), timezone.utc)
    clients: list[FakeClient] = []

    async def fake_establish_connection(klass, ble_device, name, **kwargs):
        client = FakeClient(dev)  # no responder: every request times out
        clients.append(client)
        return client

    monkeypatch.setattr(auk_ble, "establish_connection", fake_establish_connection)
    monkeypatch.setattr(auk_ble, "RESPONSE_TIMEOUT", 0.05)
    with pytest.raises(auk_ble.AukProtocolError):
        await dev.start()
    assert clients[0].is_connected is False


async def test_reconnect_failure_disconnects_before_retry(monkeypatch):
    """A silent device mid-boot must not leave a zombie connection behind."""
    dev = AukMini2(FakeBLEDevice(), timezone.utc)
    clients: list[FakeClient] = []

    async def fake_establish_connection(klass, ble_device, name, **kwargs):
        client = FakeClient(dev)
        # the first reconnect attempt (clients[1]) stays silent, like the
        # device booting at the cycle boundary; all others behave.
        if len(clients) != 1:
            client.responder = make_responder()
        clients.append(client)
        return client

    monkeypatch.setattr(auk_ble, "establish_connection", fake_establish_connection)
    monkeypatch.setattr(auk_ble, "RECONNECT_MIN_DELAY", 0.01)
    monkeypatch.setattr(auk_ble, "RECONNECT_MAX_DELAY", 0.02)
    monkeypatch.setattr(auk_ble, "RESPONSE_TIMEOUT", 0.05)

    await dev.start()
    try:
        clients[0].is_connected = False
        dev._on_disconnect(clients[0])
        for _ in range(200):
            await asyncio.sleep(0.01)
            if len(clients) >= 3 and dev.connected:
                break
        assert len(clients) >= 3
        assert dev.connected
        assert clients[1].is_connected is False  # failed attempt was torn down
    finally:
        await dev.stop()


async def test_recovers_from_sick_link(connectable):
    """The end-of-day wedge: every write errors but no disconnect event ever
    fires. The watchdog must drop the link and _maintain must rebuild it."""
    dev, clients = connectable
    await dev.start()
    try:

        async def broken_write(uuid, data, response=True):
            raise BleakError("GATT Protocol Error: Unlikely Error")

        clients[0].write_gatt_char = broken_write
        with pytest.raises(AukConnectionError):
            await dev.read_state()
        for _ in range(100):
            await asyncio.sleep(0.01)
            if len(clients) > 1 and dev.connected:
                break
        assert len(clients) > 1
        assert dev.connected
    finally:
        await dev.stop()

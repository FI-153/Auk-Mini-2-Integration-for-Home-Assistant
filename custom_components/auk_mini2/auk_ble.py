"""BLE client for the Auk Mini 2 grow light.

HA-free by design: imports bleak / bleak-retry-connector only, so it can be
lifted to PyPI unchanged. Protocol reverse-engineered and published by
xraysight/aukctl (MIT) — see the repo README acknowledgements.

The protocol is newline-delimited ASCII. Operands are space-separated
uppercase hex byte pairs. The device echoes every accepted write.
Timestamps are 4-byte big-endian Unix epoch of the naive local wall-clock
reinterpreted as UTC (the device has no timezone concept).
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone, tzinfo
from enum import Enum

from bleak import BleakClient
from bleak.backends.device import BLEDevice
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection

_LOGGER = logging.getLogger(__name__)

LOCAL_NAME = "Auk Mini 2"
WRITE_UUID = "3a916589-a0b1-4d38-4d38-8f8ecc94ff01"
NOTIFY_UUID = "3a916589-a0b1-4d38-4d38-8f8ecc94ff02"

FRAME_CAP = 4096  # per aukctl: cap the reassembly buffer
QUIET_WINDOW = 0.05  # drain unsolicited notifications until 50 ms of silence
RESPONSE_TIMEOUT = 5.0
CLOCK_SYNC_INTERVAL = 24 * 3600  # the device has no NTP and drifts
RECONNECT_MIN_DELAY = 1.0
RECONNECT_MAX_DELAY = 60.0


class AukError(Exception):
    """Base error."""


class AukConnectionError(AukError):
    """Not connected / connection failed."""


class AukProtocolError(AukError):
    """Device replied unexpectedly or not at all."""


class AukLightState(Enum):
    """The three light states of LC_STATE."""

    FULL = "01"
    DIM = "02"
    OFF = "03"


@dataclass
class AukState:
    """Last known device state."""

    light: AukLightState | None = None
    cycle_on_time: time | None = None


def encode_wallclock(value: datetime) -> str:
    """Naive local wall-clock -> 'AA BB CC DD' (big-endian epoch, relabeled UTC)."""
    if value.tzinfo is not None:
        raise ValueError("expected a naive local datetime")
    ts = int(value.replace(tzinfo=timezone.utc).timestamp())
    return ts.to_bytes(4, "big").hex(" ").upper()


def decode_wallclock(operand: str) -> datetime:
    """'AA BB CC DD' -> naive local wall-clock datetime."""
    raw = bytes.fromhex(operand.replace(" ", ""))
    if len(raw) != 4:
        raise ValueError(f"expected 4 bytes, got {len(raw)}")
    return datetime.fromtimestamp(
        int.from_bytes(raw, "big"), tz=timezone.utc
    ).replace(tzinfo=None)


def parse_line(line: str) -> tuple[str, str] | None:
    """Split 'LC_STATE 01' -> ('LC_STATE', '01'). None for blank lines."""
    line = line.strip()
    if not line:
        return None
    key, _, operand = line.partition(" ")
    return key, operand.strip()

"""Probe the Auk Mini 2 for undocumented ASCII verbs. READ-only — safe.

The protocol is newline-terminated ASCII with an obvious verb pattern
(LC_STATE READ, LIGHT_CYCLE_ON_TIME READ, ...). The growth-mode verb is
not publicly known; this script tries plausible candidates and prints
anything the device answers.

Usage (from the repo root, garden in Bluetooth range of this machine):

    uv run python scripts/probe_verbs.py

Disable the Home Assistant config entry first (Settings -> Devices &
Services -> Auk Mini 2 -> Disable) so this machine can take the
connection cleanly, and re-enable it afterwards.
"""

import asyncio
import sys

from bleak import BleakClient, BleakScanner

WRITE_UUID = "3a916589-a0b1-4d38-4d38-8f8ecc94ff01"
NOTIFY_UUID = "3a916589-a0b1-4d38-4d38-8f8ecc94ff02"
LOCAL_NAME = "Auk Mini 2"

VERBS = [
    "LC_STATE",  # known — sanity check that the session works
    "LIGHT_CYCLE_ON_TIME",  # known
    "TIME",  # only WRITE is documented; a readable clock would be a bonus
    "LIGHT_CYCLE_OFF_TIME",
    "LIGHT_CYCLE",
    "MODE",
    "LC_MODE",
    "GROW_MODE",
    "GROWTH_MODE",
    "GROWING_MODE",
    "PLANT_MODE",
    "LIGHT_MODE",
    "GM_STATE",
    "MODE_STATE",
    "GROW_STATE",
    "GROWTH_STATE",
    "PROGRAM",
    "PROFILE",
    "RECIPE",
    "SPECTRUM",
    "LC_SPECTRUM",
    "COLOR",
    "COLOUR",
    "LIGHT_COLOR",
    "INTENSITY",
    "LC_INTENSITY",
    "BRIGHTNESS",
    "PLANT_TYPE",
    "PLANT",
    "CROP",
    "SLOW",
    "SLOW_MODE",
    "BOOST",
    "VERSION",
    "FW_VERSION",
    "FIRMWARE",
    "HW_REV",
    "SERIAL",
    "INFO",
    "STATUS",
    "HELP",
]

RESPONSE_WAIT = 1.2  # seconds to listen after each probe


async def main() -> None:
    print(f"Scanning for {LOCAL_NAME!r} ...")
    device = await BleakScanner.find_device_by_name(LOCAL_NAME, timeout=15.0)
    if device is None:
        sys.exit("Not found. In range? Is the HA config entry disabled?")
    print(f"Found {device}. Connecting ...")

    hits: list[tuple[str, str]] = []
    current: dict[str, str | None] = {"verb": None}

    def on_notify(_char, data: bytearray) -> None:
        for raw in bytes(data).decode("ascii", errors="replace").split("\n"):
            line = raw.strip()
            if line:
                print(f"    <- {line}")
                if current["verb"]:
                    hits.append((current["verb"], line))

    async with BleakClient(device) as client:
        await client.start_notify(NOTIFY_UUID, on_notify)
        print("Connected. Probing READ commands ...\n")
        for verb in VERBS:
            print(f"-> {verb} READ")
            current["verb"] = verb
            try:
                await client.write_gatt_char(
                    WRITE_UUID, f"{verb} READ\n".encode("ascii"), response=True
                )
            except Exception as err:  # noqa: BLE001 — report and keep probing
                print(f"    !! write failed: {err}")
            await asyncio.sleep(RESPONSE_WAIT)
            current["verb"] = None

        print("\n--- Summary: verbs that answered ---")
        for verb, line in hits:
            print(f"{verb}: {line}")
        if all(v in ("LC_STATE", "LIGHT_CYCLE_ON_TIME") for v, _ in hits):
            print("(only the already-known verbs responded)")


asyncio.run(main())

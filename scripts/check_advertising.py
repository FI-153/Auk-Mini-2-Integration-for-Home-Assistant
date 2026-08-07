"""Check whether the Auk Mini 2 is currently advertising.

Run from the repo root:  uv run python scripts/check_advertising.py
"""

import asyncio

from bleak import BleakScanner

TIMEOUT = 20.0


async def main() -> None:
    print(f"Scanning for 'Auk Mini 2' ({TIMEOUT:.0f}s)...")
    device = await BleakScanner.find_device_by_name("Auk Mini 2", timeout=TIMEOUT)
    if device is not None:
        print(f"ADVERTISING: {device.address} (RSSI visible to scanner)")
    else:
        print("NOT advertising — something holds its connection slot, or it is wedged.")


if __name__ == "__main__":
    asyncio.run(main())

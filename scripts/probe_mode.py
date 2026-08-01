"""Map the Auk Mini 2 MODE values to growth modes, interactively.

Phase 1 (read-only): you cycle modes with the physical Mode button on the
device; the script reads MODE after each press. Three presses = full cycle.

Phase 2 (optional, gated on your confirmation): tests MODE WRITE by
switching modes from this machine and restoring the original at the end.
Watch the device's mode LED (green=Herbs, orange=Fruit&Veg, blue=Slow).

Usage: uv run python scripts/probe_mode.py
Disable the HA config entry first; re-enable it afterwards.
"""

import asyncio
import sys

from bleak import BleakClient, BleakScanner

WRITE_UUID = "3a916589-a0b1-4d38-4d38-8f8ecc94ff01"
NOTIFY_UUID = "3a916589-a0b1-4d38-4d38-8f8ecc94ff02"
LOCAL_NAME = "Auk Mini 2"


async def main() -> None:
    print(f"Scanning for {LOCAL_NAME!r} ...")
    device = await BleakScanner.find_device_by_name(LOCAL_NAME, timeout=15.0)
    if device is None:
        sys.exit("Not found. In range? Is the HA config entry disabled?")

    lines: asyncio.Queue[str] = asyncio.Queue()

    def on_notify(_char, data: bytearray) -> None:
        for raw in bytes(data).decode("ascii", errors="replace").split("\n"):
            if raw.strip():
                lines.put_nowait(raw.strip())

    async def request(client: BleakClient, command: str) -> str:
        while not lines.empty():
            lines.get_nowait()
        await client.write_gatt_char(
            WRITE_UUID, f"{command}\n".encode("ascii"), response=True
        )
        try:
            async with asyncio.timeout(5.0):
                line = await lines.get()
        except TimeoutError:
            return "(no response)"
        return line

    async with BleakClient(device) as client:
        await client.start_notify(NOTIFY_UUID, on_notify)
        print("Connected.\n--- Phase 1: physical button mapping (read-only) ---")
        start = await request(client, "MODE READ")
        print(f"Current: {start}")
        seen = [start]
        for i in range(3):
            await asyncio.to_thread(
                input, f"Press the physical Mode button once ({i + 1}/3), then Enter: "
            )
            line = await request(client, "MODE READ")
            print(f"  -> {line}")
            seen.append(line)
        print("\nCycle observed:")
        for line in seen:
            print(f"  {line}")

        answer = await asyncio.to_thread(
            input, "\n--- Phase 2: test MODE WRITE from here? [y/N]: "
        )
        if answer.strip().lower() == "y":
            values = []
            for line in seen[:3]:
                operand = line.partition(" ")[2]
                if operand and operand not in values:
                    values.append(operand)
            for value in values:
                reply = await request(client, f"MODE WRITE {value}")
                print(f"MODE WRITE {value} -> {reply}")
                await asyncio.to_thread(
                    input, "  Check the mode LED on the device, then Enter: "
                )
            final = seen[0].partition(" ")[2]
            reply = await request(client, f"MODE WRITE {final}")
            print(f"Restored original mode {final} -> {reply}")
        print("Done. Re-enable the HA config entry.")


asyncio.run(main())

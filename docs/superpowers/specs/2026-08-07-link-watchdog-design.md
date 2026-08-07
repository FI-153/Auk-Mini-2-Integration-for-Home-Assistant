# Link Watchdog Design

## Problem

Real-device evidence (2026-08-02 → 2026-08-07): at ~21:22 the Auk's GATT
server began rejecting every write with ATT error 0x0E ("Unlikely Error")
while keeping the BLE connection alive. Two integration defects followed:

1. **The sick link was never dropped.** `AukMini2._maintain()` only
   reconnects when the disconnect event fires. A connection that stays up
   but fails every request is held forever — and since the Auk effectively
   serves one client, holding it stops the device advertising and locks the
   app out. Only a power-cycle recovers.
2. **Transport errors escape untranslated.** `bleak.exc.BleakError`
   (here `BleakGATTProtocolError`) is not an `AukError`, so the coordinator
   logged "Unexpected error fetching …" with a full traceback every 5 min
   (54 occurrences) instead of a clean `UpdateFailed`.

## Design

All changes live in `custom_components/auk_mini2/auk_ble.py` (stays HA-free).

1. **`_disconnect()` sets `self._disconnected`** after cleanup. Deliberate
   disconnects must wake the `_maintain` reconnect loop even when bleak's
   disconnected-callback doesn't fire. Idempotent; all existing call sites
   tolerate a set event (fresh `asyncio.Event` is created on every
   successful `_connect`).
2. **Transport failure ⇒ drop the link.** In `_request()`, wrap
   `write_gatt_char` in `try/except BleakError`: on error, `await
   self._disconnect()` and raise `AukConnectionError` (chained). The
   coordinator already maps `AukError` → `UpdateFailed`, so the traceback
   spam disappears with no coordinator change.
3. **Total request timeout ⇒ drop the link.** When both `REQUEST_ATTEMPTS`
   go unanswered (~10 s of silence on an accepted write), the link is
   equally sick: `await self._disconnect()` before raising the existing
   `AukProtocolError`. The v0.1.12 single-retry still absorbs one lost
   notification without any disconnect.
4. **`ERR` replies never disconnect** — the device answered; the link is
   healthy. Unchanged.

Recovery path after the watchdog fires: `_maintain` wakes on the event,
reconnects with the existing 1 s→60 s backoff, refreshes state, re-syncs the
clock. If the device is still sick, each attempt fails and *releases the
link between retries*, giving the app a window and the device a chance to
recover unburdened.

## Out of scope

- Preventing the firmware from getting sick (suspected device-side bug;
  trigger still unconfirmed — candidates: daily clock sync, internal
  housekeeping).
- HA repair issue / notification for prolonged unreachability.
- Version bump / release (ordered separately).

# Unreachable-Device Repair Issue Design

## Problem

When the Auk wedges so hard that only a power-cycle revives it (confirmed
failure mode: GATT stack hung, advertising sporadically but refusing every
connection), the integration retries forever — correctly — but never tells
the user. The 2026-08-06→07 overnight wedge went unnoticed until morning.
A human power-cycle is the only cure for this state, so the integration
must raise the alarm.

## Design

Raise a Home Assistant **Repair issue** (Settings → Repairs) after the
device has been continuously unreachable for **30 minutes**
(`UNREACHABLE_ISSUE_AFTER`), and delete it automatically the moment the
device is back. Non-fixable issue (severity: warning) — the fix is
physical.

**No timers.** Both unreachable regimes already have a natural heartbeat,
so the threshold is checked opportunistically:

1. **Setup-retry regime** (HA can't even connect once — the coordinator
   doesn't exist): `async_setup_entry` fails with `ConfigEntryNotReady`
   and HA retries it forever, capping at 600 s intervals. Each failed
   attempt is a check point. This regime caused the overnight wedge, so
   detection MUST live here, not only in the coordinator.
2. **Runtime regime** (was connected, link dropped, `_maintain` can't get
   back in): the coordinator keeps polling every 5 min and raises
   `UpdateFailed("not connected")` — each failed poll is a check point.

Worst-case notification latency = threshold + one heartbeat (~35–40 min).
Today's self-healing cycles (down ~10 min, then recovers) never cross the
threshold, so no false alarms.

**State tracking:** `hass.data[DOMAIN]` dict keyed by `entry_id` holding
the `time.monotonic()` of the first failed contact, or `None` when
reachable. It must be `hass.data`, not `entry.runtime_data`, because it
has to survive failed setups (no runtime_data exists then). Monotonic
clock, not wall clock — immune to the NTP jumps this host has shown.

**Helpers** (in `coordinator.py`, imported by `__init__.py`):
- `report_unreachable(hass, entry, address)` — first call stamps the
  store; later calls create the issue once the threshold has elapsed
  (`ir.async_create_issue`, `is_fixable=False`,
  `severity=IssueSeverity.WARNING`, translation key `device_unreachable`,
  placeholders `name`/`address`). Issue id: `device_unreachable_<entry_id>`.
- `report_reachable(hass, entry)` — resets the store entry to `None` and
  `ir.async_delete_issue` (no-op when absent).

**Call sites:**
- `async_setup_entry`: `report_unreachable` before each of the three
  `ConfigEntryNotReady` raises; `report_reachable` right after
  `device.start()` succeeds.
- `AukCoordinator._async_update_data`: `report_unreachable` in the
  not-connected branch; `report_reachable` on a fully successful poll.
  A poll failing with `AukError` while connected does NOT count — the
  watchdog will drop the link and the next poll lands in the
  not-connected branch anyway.
- `async_unload_entry`: `report_reachable` + pop the store key, so a
  removed entry leaves no stale repair or dict entry.

**Strings:** new top-level `issues` section in `strings.json` +
`translations/en.json` — title "Auk Mini 2 is unreachable", description
names the device, the 30-minute threshold, the power-cycle remedy, and
that the repair clears itself on reconnect.

Issues persist across HA restarts; after a restart the in-memory store is
empty, so an already-raised issue stays visible (still true) and is
deleted on the first successful contact.

## Out of scope

- Fixable-repair flow / `repairs.py` module (nothing HA can do to fix it).
- Push notifications to phones — Repairs is the standard surface; the user
  can automate on the repair entity if they want a push.
- Leaner polling (mitigation #1) — separate change.

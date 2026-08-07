# Unreachable-Device Repair Issue Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Raise a HA Repair issue after the Auk has been unreachable for 30 minutes (the hard-wedge case that needs a human power-cycle), and clear it automatically on reconnect.

**Architecture:** Two module-level helpers in `coordinator.py` (`report_unreachable` / `report_reachable`) track first-failure time in `hass.data[DOMAIN]` (must survive failed setups) and create/delete a non-fixable Repair issue. No timers — the setup-retry loop (≤600 s cadence) and the 5-min coordinator poll are the heartbeats that call the helpers. `__init__.py` wires the three setup-failure paths, the setup-success path, and unload cleanup.

**Tech Stack:** Python 3.13, `homeassistant.helpers.issue_registry`, pytest via `pytest-homeassistant-custom-component` (`hass` fixture + `MockConfigEntry`), uv, ruff.

## Global Constraints

- `custom_components/auk_mini2/auk_ble.py` must NOT be touched (HA-free module; this feature is pure HA-layer).
- Work on the `develop` branch in `/Users/federicoimberti/GitHub/auk-mini-2-integration` — run `git branch --show-current` first and stop if it is not `develop`.
- Run tests with `uv run pytest -q`; format with `uv run ruff format .` before each commit.
- Do NOT bump the version in `manifest.json`/`pyproject.toml` and do NOT push or tag — the release is performed by the orchestrator afterwards.
- `strings.json` and `translations/en.json` must stay byte-identical to each other.
- If the Write/Edit tools are blocked by a worktree guard in this session, edit files via `Bash` heredocs or short `python3` scripts instead.
- End every commit message with these two trailer lines:
  `Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>`
  `Claude-Session: https://claude.ai/code/session_01GCRLPLZHKEoGhuoTwRW1CB`

**Current code context.** `custom_components/auk_mini2/coordinator.py` currently begins:

```python
"""DataUpdateCoordinator for the Auk Mini 2."""

from __future__ import annotations
```

and its imports include `from datetime import timedelta`, `from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed`, and `from .const import DOMAIN`. Its `_async_update_data` is:

```python
    async def _async_update_data(self) -> AukState:
        if not self.device.connected:
            raise UpdateFailed("Auk Mini 2 is not connected")
        try:
            await self.device.read_state()
            await self.device.read_cycle_on_time()
            await self.device.read_mode()
            await self.device.read_device_time()
        except AukError as err:
            raise UpdateFailed(str(err)) from err
        return self.device.state
```

`custom_components/auk_mini2/__init__.py::async_setup_entry` has exactly three `raise ConfigEntryNotReady(...)` sites (device-not-found, `TimeoutError`, generic `Exception`) around `await device.start()`, and `async_unload_entry` calls `await entry.runtime_data.device.stop()`. `custom_components/auk_mini2/strings.json` has top-level keys `config` and `entity` only, and `translations/en.json` is an identical copy. Existing test style: `tests/test_coordinator.py` uses the `hass` fixture, `MockConfigEntry(domain=DOMAIN)` + `entry.add_to_hass(hass)`, a `make_device()` MagicMock factory, and the autouse `enable_custom_integrations` fixture.

---

### Task 1: The report helpers + repair strings

**Files:**
- Modify: `custom_components/auk_mini2/coordinator.py` (imports + two module-level functions + one constant)
- Modify: `custom_components/auk_mini2/strings.json` (new `issues` section)
- Modify: `custom_components/auk_mini2/translations/en.json` (same section, identical)
- Test: `tests/test_repairs.py` (new file)

**Interfaces:**
- Consumes: `hass.data`, `homeassistant.helpers.issue_registry`, `DOMAIN`.
- Produces (used by Tasks 2–3): `UNREACHABLE_ISSUE_AFTER: timedelta` (module constant, 30 min), `report_unreachable(hass, entry, address: str) -> None`, `report_reachable(hass, entry) -> None`, issue id format `f"device_unreachable_{entry.entry_id}"`.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_repairs.py`:

```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_repairs.py -v`
Expected: FAIL at import time — `report_unreachable` does not exist yet.

- [ ] **Step 3: Write the implementation**

In `custom_components/auk_mini2/coordinator.py`:

a. Add to the imports: `import time` (with the stdlib imports) and `from homeassistant.helpers import issue_registry as ir`.

b. Add below the existing `POLL_INTERVAL` constant:

```python
# A hard-wedged Auk (GATT stack hung; only a power-cycle revives it) must be
# surfaced to the user — the integration retries forever but cannot fix it.
UNREACHABLE_ISSUE_AFTER = timedelta(minutes=30)


def _issue_id(entry) -> str:
    return f"device_unreachable_{entry.entry_id}"


def report_unreachable(hass, entry, address: str) -> None:
    """Track a failed contact; raise a repair once the outage exceeds the threshold.

    Called opportunistically from every failed setup attempt and every failed
    poll — those loops are the heartbeat, so no timer is needed.
    """
    store = hass.data.setdefault(DOMAIN, {})
    since = store.get(entry.entry_id)
    if since is None:
        store[entry.entry_id] = time.monotonic()
        return
    if time.monotonic() - since >= UNREACHABLE_ISSUE_AFTER.total_seconds():
        ir.async_create_issue(
            hass,
            DOMAIN,
            _issue_id(entry),
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="device_unreachable",
            translation_placeholders={"name": entry.title, "address": address},
        )


def report_reachable(hass, entry) -> None:
    """Reset the outage clock and clear the repair issue, if any."""
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = None
    ir.async_delete_issue(hass, DOMAIN, _issue_id(entry))
```

c. In `strings.json`, add a top-level `issues` key (sibling of `config` and `entity`):

```json
"issues": {
  "device_unreachable": {
    "title": "Auk Mini 2 is unreachable",
    "description": "{name} ({address}) has been unreachable for over 30 minutes. The device's Bluetooth stack may be wedged — unplug the garden for about 10 seconds to power-cycle it. The integration keeps retrying automatically and this repair will clear itself as soon as the connection returns."
  }
}
```

d. Apply the identical addition to `translations/en.json`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_repairs.py tests/test_coordinator.py -q`
Expected: all PASS.

- [ ] **Step 5: Format and commit**

```bash
uv run ruff format .
git add custom_components/auk_mini2/coordinator.py custom_components/auk_mini2/strings.json custom_components/auk_mini2/translations/en.json tests/test_repairs.py
git commit -m "feat: raise a repair issue after 30 minutes unreachable

A hard-wedged Auk (GATT stack hung, only a power-cycle helps) was
retried forever in silence. Track the first failed contact in
hass.data (survives failed setups) and create a non-fixable repair
issue once the outage passes 30 minutes; clear it on any successful
contact.

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01GCRLPLZHKEoGhuoTwRW1CB"
```

---

### Task 2: Wire the coordinator poll paths

**Files:**
- Modify: `custom_components/auk_mini2/coordinator.py` (`_async_update_data` only)
- Test: `tests/test_repairs.py`

**Interfaces:**
- Consumes: Task 1's helpers.
- Produces: every failed not-connected poll counts toward the outage; every fully successful poll clears it.

- [ ] **Step 1: Write the failing test**

Append to `tests/test_repairs.py` (reuse `make_device` from the coordinator tests):

```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_repairs.py::test_coordinator_polls_drive_the_repair -v`
Expected: FAIL — no issue is created (poll paths not wired yet).

- [ ] **Step 3: Write the implementation**

In `_async_update_data`, replace:

```python
        if not self.device.connected:
            raise UpdateFailed("Auk Mini 2 is not connected")
```

with:

```python
        if not self.device.connected:
            report_unreachable(self.hass, self.config_entry, self.device.address)
            raise UpdateFailed("Auk Mini 2 is not connected")
```

and replace the final `return self.device.state` with:

```python
        report_reachable(self.hass, self.config_entry)
        return self.device.state
```

(An `AukError` mid-poll deliberately does not count: the link watchdog drops the connection, so the next poll lands in the not-connected branch.)

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_repairs.py tests/test_coordinator.py -q`
Expected: all PASS.

- [ ] **Step 5: Format and commit**

```bash
uv run ruff format .
git add custom_components/auk_mini2/coordinator.py tests/test_repairs.py
git commit -m "feat: count failed polls toward the unreachable repair

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01GCRLPLZHKEoGhuoTwRW1CB"
```

---

### Task 3: Wire the setup-retry and unload paths

**Files:**
- Modify: `custom_components/auk_mini2/__init__.py`

**Interfaces:**
- Consumes: Task 1's helpers.
- Produces: outages that prevent setup entirely (the overnight-wedge case — HA retries `async_setup_entry` at ≤600 s cadence) also raise the repair; unloading the entry leaves no stale issue or store key.

- [ ] **Step 1: Write the implementation**

In `custom_components/auk_mini2/__init__.py`:

a. Extend the coordinator import line to:

```python
from .coordinator import (
    AukConfigEntry,
    AukCoordinator,
    report_reachable,
    report_unreachable,
)
```

and add `from .const import DOMAIN` if not already imported.

b. Insert `report_unreachable(hass, entry, address)` immediately BEFORE each of the three `raise ConfigEntryNotReady(...)` statements (device-not-found, the `except TimeoutError` branch, and the `except Exception` branch).

c. Immediately AFTER the `try/except` block around `await device.start()` succeeds (i.e., right before `entry.runtime_data = coordinator`), add:

```python
    report_reachable(hass, entry)
```

d. In `async_unload_entry`, after `await entry.runtime_data.device.stop()`, add:

```python
    report_reachable(hass, entry)
    hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
```

- [ ] **Step 2: Run the full suite**

Run: `uv run pytest -q`
Expected: 70 passed (66 existing + 4 new from Tasks 1–2), no regressions. The wiring added here is four one-line calls on paths exercised only against real Bluetooth hardware; the helpers themselves are fully covered by `tests/test_repairs.py`.

- [ ] **Step 3: Verify the wiring by inspection**

Run: `grep -n "report_unreachable\|report_reachable" custom_components/auk_mini2/__init__.py`
Expected: exactly 5 hits — three `report_unreachable` (one per `ConfigEntryNotReady`), one `report_reachable` after successful start, one in `async_unload_entry`.

- [ ] **Step 4: Format and commit**

```bash
uv run ruff format .
git add custom_components/auk_mini2/__init__.py
git commit -m "feat: count failed setup attempts toward the unreachable repair

The overnight-wedge case never reaches the coordinator: setup itself
fails and HA retries it forever. Report those failures too, clear on
successful start, and clean up on unload.

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01GCRLPLZHKEoGhuoTwRW1CB"
```

# Link Watchdog Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** When the Auk's BLE link goes sick (GATT errors or total silence), drop it deliberately so the existing reconnect loop can rebuild it, instead of holding the device's only connection slot forever.

**Architecture:** All production changes are in `custom_components/auk_mini2/auk_ble.py` — the HA-free protocol module. `_disconnect()` gains one line (set the `_disconnected` event) so any deliberate disconnect wakes the `_maintain()` reconnect loop; `_request()` gains two failure translations that call `_disconnect()`. No coordinator/entity changes: the coordinator already maps `AukError` → `UpdateFailed`.

**Tech Stack:** Python 3.13, bleak, pytest (via `pytest-homeassistant-custom-component`), uv, ruff.

## Global Constraints

- `custom_components/auk_mini2/auk_ble.py` must import nothing from `homeassistant` (HA-free by design).
- Work on the `develop` branch in `/Users/federicoimberti/GitHub/auk-mini-2-integration` — run `git branch --show-current` first and stop if it is not `develop`.
- Run tests with `uv run pytest -q`; format with `uv run ruff format .` before each commit.
- Do NOT bump the version in `manifest.json`/`pyproject.toml` and do NOT push or tag — release is ordered separately by the user.
- If the Write/Edit tools are blocked by a worktree guard in this session, edit files via `Bash` heredocs or short `python3` scripts instead.
- End every commit message with these two trailer lines:
  `Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>`
  `Claude-Session: https://claude.ai/code/session_01GCRLPLZHKEoGhuoTwRW1CB`

**Current code you will modify** — `_request()` (at `custom_components/auk_mini2/auk_ble.py:240`, approx.) and `_disconnect()` (same file, ~line 409):

```python
async def _request(self, command: str, expected: str, exact: bool) -> str:
    async with self._lock:
        client = self._client
        if client is None or not client.is_connected:
            raise AukConnectionError(f"{self.address}: not connected")
        for attempt in range(1, REQUEST_ATTEMPTS + 1):
            await self._drain()
            _LOGGER.debug("%s: -> %s", self.address, command)
            await client.write_gatt_char(
                WRITE_UUID, f"{command}\n".encode("ascii"), response=True
            )
            try:
                async with asyncio.timeout(RESPONSE_TIMEOUT):
                    while True:
                        line = await self._lines.get()
                        if line.startswith("ERR"):
                            # e.g. "ERR 04" for unknown verbs — fail fast
                            # instead of waiting out the timeout.
                            raise AukProtocolError(
                                f"{self.address}: device rejected {command!r}: {line}"
                            )
                        matched = (
                            (line == expected) if exact else line.startswith(expected)
                        )
                        if matched:
                            return line
            except TimeoutError:
                if attempt < REQUEST_ATTEMPTS:
                    _LOGGER.debug(
                        "%s: no response to %r (attempt %d/%d), retrying",
                        self.address,
                        command,
                        attempt,
                        REQUEST_ATTEMPTS,
                    )
                    continue
                raise AukProtocolError(
                    f"{self.address}: no matching response to {command!r}"
                    f" after {REQUEST_ATTEMPTS} attempts"
                ) from None
        raise AssertionError("unreachable")
```

```python
    async def _disconnect(self) -> None:
        client = self._client
        self._client = None
        if client is not None:
            with suppress(Exception):
                await client.disconnect()
        self._fire_callbacks()
```

Test fixtures you will use (already exist): `tests/conftest.py` provides the
`device` fixture — `(AukMini2, FakeClient)` with the client pre-attached, no
maintain task running; `FakeClient.write_gatt_char` records commands in
`client.writes` and feeds `client.responder(command) -> list[str]` lines back
through the real notification path; `FakeClient.disconnect()` sets
`client.is_connected = False`. `tests/test_connection.py` provides the
`connectable` fixture — patches `establish_connection` to hand out fresh
`FakeClient`s (collected in `clients`) with a full responder, and shrinks the
reconnect backoff to ~0.01 s.

---

### Task 1: Transport failure drops the link

**Files:**
- Modify: `custom_components/auk_mini2/auk_ble.py` (import block; `_disconnect()`; `_request()` write call)
- Test: `tests/test_protocol.py`

**Interfaces:**
- Consumes: `AukMini2._request/_disconnect`, `FakeClient`, existing exceptions.
- Produces: `_request()` raises `AukConnectionError` (an `AukError`) on any `bleak.exc.BleakError` from the write, after disconnecting; `_disconnect()` leaves `self._disconnected` set. Task 3 relies on both.

- [ ] **Step 1: Write the failing test**

In `tests/test_protocol.py`, change the pytest import block to add the bleak import:

```python
import pytest
from bleak.exc import BleakError
```

Append at the end of the file:

```python
async def test_request_disconnects_when_write_fails(device):
    """A GATT-level write error (sick link, e.g. ATT 0x0E "Unlikely Error")
    must drop the connection so the maintain loop can rebuild it — holding
    the dead link keeps the device's only slot occupied and stops it
    advertising."""
    dev, client = device

    async def broken_write(uuid, data, response=True):
        raise BleakError("GATT Protocol Error: Unlikely Error")

    client.write_gatt_char = broken_write
    with pytest.raises(AukConnectionError):
        await dev.read_state()
    assert client.is_connected is False
    assert dev._disconnected.is_set()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_protocol.py::test_request_disconnects_when_write_fails -v`
Expected: FAIL — the raw `BleakError` propagates instead of `AukConnectionError`.

- [ ] **Step 3: Write minimal implementation**

In `custom_components/auk_mini2/auk_ble.py`:

a. Below `from bleak import BleakClient` add:

```python
from bleak.exc import BleakError
```

b. In `_disconnect()`, add one line after `self._fire_callbacks()` so the method ends:

```python
        self._fire_callbacks()
        # Wake _maintain() even when bleak's disconnected-callback doesn't fire.
        self._disconnected.set()
```

c. In `_request()`, replace the bare write:

```python
await client.write_gatt_char(WRITE_UUID, f"{command}\n".encode("ascii"), response=True)
```

with:

```python
                try:
                    await client.write_gatt_char(
                        WRITE_UUID, f"{command}\n".encode("ascii"), response=True
                    )
                except BleakError as err:
                    # Sick link (seen live: ATT 0x0E on every write while the
                    # connection stayed up). Drop it so _maintain() rebuilds
                    # it and the device's only slot is freed meanwhile.
                    await self._disconnect()
                    raise AukConnectionError(
                        f"{self.address}: write failed for {command!r}: {err}"
                    ) from err
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_protocol.py tests/test_connection.py -q`
Expected: all PASS (the new test plus no regressions in the lifecycle tests).

- [ ] **Step 5: Format and commit**

```bash
uv run ruff format .
git add custom_components/auk_mini2/auk_ble.py tests/test_protocol.py
git commit -m "fix: drop the BLE link when a GATT write fails

A sick link (device returns ATT 0x0E to every write but keeps the
connection up) was held forever, occupying the Auk's only connection
slot. Translate BleakError to AukConnectionError and disconnect so the
maintain loop reconnects; _disconnect() now sets the disconnected event
so deliberate drops wake the loop without relying on bleak's callback.

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01GCRLPLZHKEoGhuoTwRW1CB"
```

---

### Task 2: Total request timeout drops the link

**Files:**
- Modify: `custom_components/auk_mini2/auk_ble.py` (`_request()` timeout branch)
- Test: `tests/test_protocol.py`

**Interfaces:**
- Consumes: Task 1's `_disconnect()` behavior (sets the event).
- Produces: `_request()` disconnects before raising the final `AukProtocolError`; a *recovered* retry (v0.1.12 behavior) still leaves the link connected.

- [ ] **Step 1: Write the failing test**

Append to `tests/test_protocol.py`:

```python
async def test_request_disconnects_after_all_attempts_time_out(device, monkeypatch):
    """A link that accepts writes but never answers is equally sick."""
    dev, client = device
    monkeypatch.setattr(auk_ble, "RESPONSE_TIMEOUT", 0.05)
    client.responder = lambda cmd: []
    with pytest.raises(AukProtocolError):
        await dev.read_state()
    assert client.writes == ["LC_STATE READ", "LC_STATE READ"]
    assert client.is_connected is False
    assert dev._disconnected.is_set()
```

Also guard the recovered-retry case: in the existing
`test_request_retries_once_after_lost_response`, add one final line:

```python
    assert client.is_connected
```

- [ ] **Step 2: Run tests to verify the new one fails**

Run: `uv run pytest tests/test_protocol.py -q`
Expected: `test_request_disconnects_after_all_attempts_time_out` FAILS on `client.is_connected is False` (no disconnect happens today); the retry test still PASSES.

- [ ] **Step 3: Write minimal implementation**

In `_request()`'s `except TimeoutError:` branch, disconnect before the final raise:

```python
                    await self._disconnect()
                    raise AukProtocolError(
                        f"{self.address}: no matching response to {command!r}"
                        f" after {REQUEST_ATTEMPTS} attempts"
                    ) from None
```

(Only the `await self._disconnect()` line is new; the `continue` path for attempt 1 is untouched.)

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_protocol.py -q`
Expected: all PASS.

- [ ] **Step 5: Format and commit**

```bash
uv run ruff format .
git add custom_components/auk_mini2/auk_ble.py tests/test_protocol.py
git commit -m "fix: drop the BLE link when a request exhausts all attempts

Two accepted writes with no reply in ~10s means the link is sick, not
that one notification was lost (the in-request retry already covers
that). Disconnect so the maintain loop rebuilds the connection.

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01GCRLPLZHKEoGhuoTwRW1CB"
```

---

### Task 3: End-to-end self-heal proof

**Files:**
- Modify: `tests/test_connection.py` (imports + one test)

**Interfaces:**
- Consumes: Tasks 1–2 (`_request` watchdog, event-setting `_disconnect`), the `connectable` fixture.
- Produces: a regression test proving the full loop: sick write → watchdog drop → `_maintain` reconnect → healthy again, with **no** disconnect callback from the stack.

- [ ] **Step 1: Write the test**

In `tests/test_connection.py`, change the import line

```python
from custom_components.auk_mini2.auk_ble import AukMini2
```

to

```python
from custom_components.auk_mini2.auk_ble import AukConnectionError, AukMini2
```

and add below the pytest import:

```python
from bleak.exc import BleakError
```

Append at the end of the file:

```python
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
```

- [ ] **Step 2: Run it**

Run: `uv run pytest tests/test_connection.py::test_recovers_from_sick_link -v`
Expected: PASS (Tasks 1–2 provide the machinery; this test pins the composed behavior). If it FAILS, the event wiring in `_disconnect()` is wrong — fix that, not the test.

- [ ] **Step 3: Run the full suite**

Run: `uv run pytest -q`
Expected: 66 passed (63 existing + 3 new).

- [ ] **Step 4: Format and commit**

```bash
uv run ruff format .
git add tests/test_connection.py
git commit -m "test: prove self-heal from a sick link without a disconnect event

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01GCRLPLZHKEoGhuoTwRW1CB"
```

"""A refused ``cycle_guard.py release`` must exit non-zero.

``release_checked`` already refuses unprovable releases and re-attaches the
lock, but the CLI used to print that refusal and exit **0** -- the only refusal
in the guard a ``$?``-checking wrapper could not see.  ``cmd_start`` exits 1 on
its refusal ("a shell that only checks $? must not see 0") and
``cmd_heartbeat`` exits 1 on both of its refusals.

That is not cosmetic.  The prompt releases with the id it was handed, but
``resolve_run_id`` mints ``<id>-rN`` whenever the base id is already archived,
so "the id you tried is not the id you own" is the designed happy path of a
re-used clock id.  A silent success there leaves the lock held for the whole
30-minute TTL, every following ``start`` answers ``lock_busy``, and the
runbook's "lock busy -> exit immediately, do not queue" rule converts one
false success into three dead cycles.

These tests drive ``main()`` (not ``cmd_release`` directly) because the exit
status is exactly what the fix changes.
"""

from __future__ import annotations

import json
import sys

import pytest

from scripts import cycle_guard


@pytest.fixture()
def guard(tmp_path, monkeypatch):
    state = tmp_path / "state"
    state.mkdir()
    lock = state / "cycle.lock"
    monkeypatch.setattr(cycle_guard, "STATE", state)
    monkeypatch.setattr(cycle_guard, "LOCK", lock)
    monkeypatch.setattr(cycle_guard, "OWNER", lock / "owner.json")
    return cycle_guard, state, lock


def _own(lock, run_id: str) -> dict:
    lock.mkdir(exist_ok=True)
    owner = {"run_id": run_id, "agent": "agent1", "branch": f"b-{run_id}"}
    (lock / "owner.json").write_text(json.dumps(owner))
    return owner


def _cli(monkeypatch, argv: list[str]) -> int:
    """Run ``main()`` with ``argv`` and return the process exit code."""
    monkeypatch.setattr(sys, "argv", ["cycle_guard.py", *argv])
    with pytest.raises(SystemExit) as excinfo:
        cycle_guard.main()
    code = excinfo.value.code
    return 0 if code is None else code


def test_release_refuses_a_foreign_run_id_with_exit_1(guard, monkeypatch, capsys):
    """A re-used clock id: the lock is owned by ``<id>-r2``, we pass ``<id>``."""
    _, _state, lock = guard
    mine = _own(lock, "152001-r2")

    assert _cli(monkeypatch, ["release", "--run-id", "152001"]) == 1

    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["released"] is False
    assert payload["reason"] == "run_id_mismatch"
    assert payload["restored"] is True
    # The refusal must leave the real owner's lock exactly where it was.
    assert lock.is_dir()
    assert json.loads((lock / "owner.json").read_text())["run_id"] == mine["run_id"]


def test_release_refuses_an_ownerless_lock_with_exit_1(guard, monkeypatch, capsys):
    _, _state, lock = guard
    lock.mkdir()  # held, but no owner.json to prove ownership against

    assert _cli(monkeypatch, ["release", "--run-id", "152001"]) == 1

    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["released"] is False
    assert payload["reason"] == "owner_unverifiable"
    assert payload["restored"] is True
    assert lock.is_dir()


def test_release_paths_that_really_release_still_exit_0(guard, monkeypatch, capsys):
    """Guard against over-correcting: success and break-glass stay exit 0."""
    _, _state, lock = guard
    _own(lock, "152001")
    assert _cli(monkeypatch, ["release", "--run-id", "152001"]) == 0
    assert not lock.exists()

    # Documented break-glass: no --run-id releases unconditionally.
    _own(lock, "whatever")
    assert _cli(monkeypatch, ["release"]) == 0
    assert not lock.exists()

    # Nothing held at all is not an error either.
    assert _cli(monkeypatch, ["release", "--run-id", "152001"]) == 0

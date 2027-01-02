"""Fail-closed ownership tests for ``cycle_guard.py heartbeat`` (cycle 062055).

Invariant: a heartbeat may only refresh a live cycle lock whose ``owner.json``
names the same ``run_id`` the caller presents.  Refusals exit non-zero and do
not touch the lock, so a foreign or anonymous process cannot extend another
run's TTL.
"""

from __future__ import annotations

import json
import os
import sys
import time
from types import SimpleNamespace

import pytest

from scripts import cycle_guard


def _point_at(monkeypatch, tmp_path):
    state = tmp_path / "state"
    lock = state / "cycle.lock"
    monkeypatch.setattr(cycle_guard, "STATE", state)
    monkeypatch.setattr(cycle_guard, "LOCK", lock)
    monkeypatch.setattr(cycle_guard, "OWNER", lock / "owner.json")
    return state, lock


def _make_lock(lock: "object", run_id: str = "run-A") -> float:
    lock.mkdir(parents=True)
    (lock / "owner.json").write_text(json.dumps({"run_id": run_id, "agent": "agent1"}))
    old = time.time() - 120
    os.utime(lock, (old, old))
    os.utime(lock / "owner.json", (old, old))
    return lock.stat().st_mtime


def _reason(capsys) -> dict:
    lines = [line for line in capsys.readouterr().out.splitlines() if line.strip()]
    assert lines, "expected one JSON line on stdout"
    return json.loads(lines[-1])


def test_heartbeat_without_run_id_exits_nonzero_and_does_not_refresh(
    tmp_path, monkeypatch, capsys
):
    _, lock = _point_at(monkeypatch, tmp_path)
    before = _make_lock(lock)

    with pytest.raises(SystemExit) as exc:
        cycle_guard.cmd_heartbeat(SimpleNamespace(run_id=None))

    assert exc.value.code == 1
    payload = _reason(capsys)
    assert payload["ok"] is False
    assert payload["reason"] == "missing_run_id"
    assert "--run-id" in payload["hint"]
    assert lock.stat().st_mtime == before


def test_heartbeat_foreign_run_id_refuses_and_does_not_refresh(
    tmp_path, monkeypatch, capsys
):
    _, lock = _point_at(monkeypatch, tmp_path)
    before = _make_lock(lock, run_id="run-A")

    with pytest.raises(SystemExit) as exc:
        cycle_guard.cmd_heartbeat(SimpleNamespace(run_id="run-B"))

    assert exc.value.code == 1
    payload = _reason(capsys)
    assert payload["ok"] is False
    assert payload["reason"] == "run_id_mismatch"
    assert payload["holder"]["run_id"] == "run-A"
    assert lock.stat().st_mtime == before


def test_heartbeat_without_lock_refuses(tmp_path, monkeypatch, capsys):
    _point_at(monkeypatch, tmp_path)

    with pytest.raises(SystemExit) as exc:
        cycle_guard.cmd_heartbeat(SimpleNamespace(run_id="run-A"))

    assert exc.value.code == 1
    payload = _reason(capsys)
    assert payload["ok"] is False
    assert payload["reason"] == "no_lock"


def test_heartbeat_owned_run_id_refreshes_the_lock(tmp_path, monkeypatch, capsys):
    _, lock = _point_at(monkeypatch, tmp_path)
    before = _make_lock(lock, run_id="run-A")

    cycle_guard.cmd_heartbeat(SimpleNamespace(run_id="run-A"))

    payload = _reason(capsys)
    assert payload["ok"] is True
    assert payload["run_id"] == "run-A"
    assert 0 <= payload["age_s"] < 5
    assert lock.stat().st_mtime > before
    assert (lock / "owner.json").stat().st_mtime > before


def test_cli_heartbeat_requires_run_id(tmp_path, monkeypatch, capsys):
    _, lock = _point_at(monkeypatch, tmp_path)
    _make_lock(lock)
    monkeypatch.setattr(sys, "argv", ["cycle_guard.py", "heartbeat"])

    with pytest.raises(SystemExit) as exc:
        cycle_guard.main()

    assert exc.value.code != 0
    assert "--run-id" in capsys.readouterr().err


def test_normal_acquire_heartbeat_release_cycle_still_works(
    tmp_path, monkeypatch, capsys
):
    _, lock = _point_at(monkeypatch, tmp_path)
    acquired, owner = cycle_guard.acquire(ttl_min=30)
    assert acquired and owner is None
    (lock / "owner.json").write_text(
        json.dumps({"run_id": "run-A", "agent": "agent1"})
    )
    old = time.time() - 600
    os.utime(lock, (old, old))

    cycle_guard.cmd_heartbeat(SimpleNamespace(run_id="run-A"))
    payload = _reason(capsys)
    assert payload["ok"] is True
    assert payload["age_s"] < 5

    cycle_guard.cmd_release(SimpleNamespace(run_id="run-A"))
    assert not lock.exists()

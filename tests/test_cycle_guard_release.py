"""Ownership-checked release for ``scripts/cycle_guard.py``.

The old release was check-then-delete: read OWNER, compare ``run_id``, then
``shutil.rmtree(LOCK)``.  Between the comparison and the delete a second owner
can acquire, and the delete then destroys *that* owner's fresh lock while it is
benchmarking.  These tests pin the interleaving deterministically: the "steal"
is injected exactly when the guard is about to delete something, performed with
the module's own ``acquire()`` so it is the real code path, not a mock.
"""

from __future__ import annotations

import json
import os
import time
import argparse
from pathlib import Path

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


def _own(lock: Path, run_id: str, *, age_s: float = 0.0) -> dict:
    """Materialise a lock dir owned by ``run_id``, optionally aged."""
    lock.mkdir(exist_ok=True)
    owner = {"run_id": run_id, "agent": "agent1", "branch": f"b-{run_id}"}
    (lock / "owner.json").write_text(json.dumps(owner))
    if age_s:
        old = time.time() - age_s
        os.utime(lock, (old, old))
        os.utime(lock / "owner.json", (old, old))
    return owner


def _release(run_id: str | None) -> dict:
    ns = argparse.Namespace(run_id=run_id)
    captured = {}
    orig_emit = cycle_guard.emit
    cycle_guard.emit = lambda payload: captured.update(payload)
    try:
        cycle_guard.cmd_release(ns)
    finally:
        cycle_guard.emit = orig_emit
    return captured


def _steal(lock: Path, run_id: str) -> None:
    """Another process: take the lock the way the real acquire path does."""
    ok, _ = cycle_guard.acquire(ttl_min=30)
    assert ok is True, "steal must succeed for the test to be meaningful"
    (lock / "owner.json").write_text(json.dumps({"run_id": run_id, "agent": "agent2"}))


def test_release_never_deletes_a_lock_stolen_before_the_delete(guard, monkeypatch):
    cyc, state, lock = guard
    # A owns a lock that has exceeded the TTL, i.e. exactly the window in which
    # a second cycle is allowed to take over while A is still running.
    _own(lock, "A", age_s=60 * 60)

    real_rmtree = cyc.shutil.rmtree
    fired = {"done": False}

    def rmtree_hook(path, *a, **kw):
        if not fired["done"]:
            fired["done"] = True
            _steal(lock, "B")  # B acquires between A's check and A's delete
        return real_rmtree(path, *a, **kw)

    monkeypatch.setattr(cyc.shutil, "rmtree", rmtree_hook)

    out = _release("A")

    assert fired["done"] is True
    assert out.get("released") is True
    # B still owns a usable lock: its dir and owner.json survived A's release.
    assert lock.is_dir(), "release deleted the lock a live owner had just acquired"
    assert json.loads((lock / "owner.json").read_text())["run_id"] == "B"


def test_release_removes_its_own_lock(guard):
    cyc, state, lock = guard
    _own(lock, "A")

    out = _release("A")

    assert out["released"] is True
    assert out["run_id"] == "A"
    assert not lock.exists()
    assert not [p for p in state.iterdir()]  # no .releasing-* residue


def test_release_refuses_a_foreign_lock(guard):
    cyc, state, lock = guard
    _own(lock, "B")

    out = _release("A")

    assert out["released"] is False
    assert out["reason"] == "run_id_mismatch"
    assert out["holder"]["run_id"] == "B"
    assert json.loads((lock / "owner.json").read_text())["run_id"] == "B"


def test_release_without_run_id_stays_a_break_glass(guard):
    cyc, state, lock = guard
    _own(lock, "B")

    out = _release(None)

    assert out["released"] is True
    assert not lock.exists()


def test_unverifiable_owner_fails_closed(guard):
    """--run-id + no owner.json cannot prove ownership: keep the lock."""
    cyc, state, lock = guard
    lock.mkdir()

    out = _release("A")

    assert out["released"] is False
    assert out["reason"] == "owner_unverifiable"
    assert out["restored"] is True
    assert lock.is_dir()


def test_failed_start_does_not_delete_a_lock_stolen_mid_bootstrap(guard, monkeypatch):
    """cmd_start's failure paths share the guard."""
    cyc, state, lock = guard

    def dirty_git(*args, **kwargs):
        if args[:1] == ("status",):
            # B takes the lock while A is deciding that the worktree is dirty.
            lock.rename(state / "stolen-by-b")
            cyc.shutil.rmtree(state / "stolen-by-b", ignore_errors=True)
            lock.mkdir()
            (lock / "owner.json").write_text(json.dumps({"run_id": "B"}))
            return " M mini_vllm/x.py"
        return ""

    monkeypatch.setattr(cyc, "git", dirty_git)
    captured = {}
    monkeypatch.setattr(cyc, "emit", lambda payload: captured.update(payload))

    cyc.cmd_start(argparse.Namespace(agent="agent1", run_id="A", ttl_min=30))

    assert captured["acquired"] is False
    assert captured["reason"] == "dirty_worktree"
    assert lock.is_dir(), "failed start deleted the lock another run had acquired"
    assert json.loads((lock / "owner.json").read_text())["run_id"] == "B"


def test_failed_start_still_releases_its_own_ownerless_lock(guard, monkeypatch):
    """Normal failure path must not leak the lock (no residue, no TTL wait)."""
    cyc, state, lock = guard
    monkeypatch.setattr(cyc, "git", lambda *a, **k: " M mini_vllm/x.py")
    captured = {}
    monkeypatch.setattr(cyc, "emit", lambda payload: captured.update(payload))

    cyc.cmd_start(argparse.Namespace(agent="agent1", run_id="A", ttl_min=30))

    assert captured["reason"] == "dirty_worktree"
    assert "lock_warning" not in captured
    assert not lock.exists()
    assert cyc.acquire(ttl_min=30)[0] is True  # next cycle is not blocked


def test_widened_window_steal_is_never_deleted_over_20_rounds(guard):
    """Replay the audit's 20-round measurement ("20/20 double ownership")."""
    cyc, state, lock = guard
    real_rmtree = cyc.shutil.rmtree
    rounds = 20
    stolen = 0
    try:
        for _ in range(rounds):
            if lock.exists():
                real_rmtree(lock, ignore_errors=True)
            _own(lock, "A", age_s=60 * 60)
            fired = {"done": False}

            def hook(path, *a, __fired=fired, **kw):
                if not __fired["done"]:
                    __fired["done"] = True
                    ok, _ = cyc.acquire(ttl_min=30)
                    if ok:
                        (lock / "owner.json").write_text(json.dumps({"run_id": "B"}))
                return real_rmtree(path, *a, **kw)

            cyc.shutil.rmtree = hook
            _release("A")
            cyc.shutil.rmtree = real_rmtree
            try:
                held = json.loads((lock / "owner.json").read_text())["run_id"]
            except (OSError, json.JSONDecodeError):
                held = None
            if held != "B":
                stolen += 1
    finally:
        cyc.shutil.rmtree = real_rmtree
    assert stolen == 0, f"{stolen}/{rounds} rounds deleted a lock a live owner had just acquired"

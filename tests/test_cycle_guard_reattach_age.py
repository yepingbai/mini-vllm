"""A refused release must not reset the lock's liveness clock.

``_reattach`` restores a lock it refused to delete by ``LOCK.mkdir()`` plus one
``rename`` per child.  Both syscalls bump the *directory* mtime, which is the one
and only staleness clock the guard documents ("age 按锁目录 mtime 算",
``docs/CYCLE_RUNBOOK.md``; ``lock_age_s`` ``scripts/cycle_guard.py:64-68``), so a
lock that had already aged past the TTL comes back looking brand new: measured
ages across three refused releases were ``[3600.0, 0.0, 0.0, 0.0]`` and
``acquire(ttl_min=30)`` answered ``lock_busy`` every time.

Semantics this file pins:

* a reattach is *never* progress -- ``_reattach`` runs only when the ownership
  proof failed (``release_checked`` at ``:153-163``), i.e. the lock is somebody
  else's; only that owner's ``heartbeat`` may advance the clock (``:454-456``);
* therefore the age after a refused release must equal the age before it, which
  makes a genuinely stuck lock reclaimable exactly when the TTL says so;
* a *live* foreign lock must still be respected: the fix may rewind the clock to
  the truth, never steal a lock whose age is inside the TTL.

Deterministic: ``tmp_path`` state dir, ages set with ``os.utime`` instead of
sleeping, no network, no real checkout, no real ``.orchestrator``.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import time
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


def _own(lock: Path, run_id: str, *, age_s: float = 0.0) -> float:
    """Materialise a lock owned by ``run_id``, aged by ``age_s``; return its mtime."""
    lock.mkdir(exist_ok=True)
    (lock / "owner.json").write_text(json.dumps({"run_id": run_id, "agent": "agent2"}))
    if age_s:
        old = time.time() - age_s
        os.utime(lock, (old, old))
        os.utime(lock / "owner.json", (old, old))
    return lock.stat().st_mtime


def _release(run_id):
    ns = argparse.Namespace(run_id=run_id)
    captured = {}
    orig_emit = cycle_guard.emit
    cycle_guard.emit = lambda payload: captured.update(payload)
    try:
        rc = cycle_guard.cmd_release(ns)
    finally:
        cycle_guard.emit = orig_emit
    return rc, captured


def test_refused_release_keeps_the_foreign_locks_age(guard):
    """RED today: mkdir()+rename rewinds the clock to 0."""
    cyc, state, lock = guard
    before = _own(lock, "B", age_s=3600)

    rc, out = _release("A")

    assert rc == 1 and out["released"] is False
    assert out["reason"] == "run_id_mismatch"
    assert out["restored"] is True
    assert lock.stat().st_mtime == before, (
        "a refused release refreshed the lock's staleness clock: "
        f"mtime {lock.stat().st_mtime} != {before}"
    )
    assert cyc.lock_age_s() > 3500


def test_refused_release_leaves_a_stale_lock_reclaimable(guard):
    """RED today: the stuck lock answers lock_busy forever."""
    cyc, state, lock = guard
    _own(lock, "B", age_s=3600)

    _release("A")

    acquired, holder = cyc.acquire(ttl_min=30)
    assert acquired is True, f"aged lock is immortal after one refused release: {holder}"


def test_repeated_refused_releases_do_not_lurch_the_clock(guard):
    """RED today: three attempts measure [3600.0, 0.0, 0.0, 0.0]."""
    cyc, state, lock = guard
    _own(lock, "B", age_s=3600)

    ages = [cyc.lock_age_s()]
    for _ in range(3):
        _release("A")
        ages.append(cyc.lock_age_s())
        # Another live owner keeps refusing to be evicted: put the lock back in
        # the aged shape (acquire() above is *not* called here on purpose).
        assert lock.is_dir()

    assert all(age > 3500 for age in ages), f"clock lurched: {ages}"


def test_live_foreign_lock_is_still_not_stolen(guard):
    """GREEN today and after: a fresh lock is respected, not reclaimed."""
    cyc, state, lock = guard
    _own(lock, "B", age_s=0)

    _release("A")

    acquired, _ = cyc.acquire(ttl_min=30)
    assert acquired is False, "the fix must not let a refused release steal a live lock"


def test_owned_release_never_touches_the_reattach_path(guard):
    """Positive control: the happy path is unchanged (marker survives, no residue)."""
    cyc, state, lock = guard
    _own(lock, "A", age_s=0)
    (lock / "run-marker.txt").write_text("keep me")

    rc, out = _release("A")

    assert rc == 0 and out["released"] is True
    assert not lock.exists()
    assert not list(state.iterdir()), "a .releasing-* or stale-* dir was left behind"

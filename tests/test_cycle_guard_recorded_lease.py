"""The lock's lease must be the one its owner declared, not the newcomer's guess.

``acquire(ttl_min)`` decides whether an existing lock is stale, and it used to
decide that with the *incoming caller's* argument
(``scripts/cycle_guard.py:193`` ``if age <= ttl_min * 60:``).  The owner's
declared value was only ever printed -- ``ensure_branch`` writes it into the
``start`` receipt (``:410``) and the owner record it writes at ``:394-402`` has
exactly seven keys (``run_id``, ``agent``, ``branch``, ``base_sha``,
``started_at``, ``pid``, ``host``) and no lease at all.  Two lies follow:

* ``start --ttl-min 90`` advertises a 90 minute lease that a peer running the
  default steals as soon as the lock is older than 1800 s;
* ``start --ttl-min 5`` advertises five minutes that are silently extended to
  thirty, because every default peer answers ``lock_busy`` until minute 30.

``docs/CYCLE_RUNBOOK.md:59-60`` promises operators that the echoed
``lock_ttl_min`` "is" the TTL, and
``tests/test_cycle_guard_ttl_receipt.py:8-10`` already admits the gap in prose
("``owner.json`` has no ``ttl`` field"): the receipt is the only record, so
nothing can enforce the lease a cycle announced.

Semantics this file pins:

* a lock whose owner recorded a lease is judged by *that* lease, in both
  directions -- a long lease is not stolen early, a short lease does expire;
* a lock with no recorded lease (every lock taken before this field existed,
  and every existing fixture) is still judged by the caller's argument, which is
  the control: a fix that ignores the fallback would strand pre-existing locks;
* the record survives a refused release, because ``_reattach`` restores the
  owner file (``scripts/cycle_guard.py:126-128``) and the lease is part of it.

Deterministic: ``tmp_path`` state dir, ages set with ``os.utime`` instead of
sleeping, no network, no real checkout, no real ``.orchestrator``.
"""

from __future__ import annotations

import json
import os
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


def _own(lock: Path, run_id: str, *, age_s: float = 0.0, ttl_min: int | None = None) -> None:
    """Materialise a lock owned by ``run_id``, aged by ``age_s``, lease ``ttl_min``."""
    lock.mkdir(exist_ok=True)
    owner = {"run_id": run_id, "agent": "agent2"}
    if ttl_min is not None:
        owner["lock_ttl_min"] = ttl_min
    (lock / "owner.json").write_text(json.dumps(owner))
    if age_s:
        old = time.time() - age_s
        os.utime(lock, (old, old))
        os.utime(lock / "owner.json", (old, old))


def test_a_recorded_long_lease_is_not_stolen_by_a_default_peer(guard):
    """``start --ttl-min 90`` then a default peer at minute 31: the lock holds."""
    cg, _state, lock = guard
    _own(lock, "120000", age_s=1860.0, ttl_min=90)
    acquired, owner = cg.acquire(30)
    assert acquired is False, (
        "the owner declared a 90 minute lease; a peer running the default 30 "
        "stole the lock at age 1860 s, so the advertised lease means nothing"
    )
    assert owner["run_id"] == "120000"


def test_a_recorded_short_lease_expires_at_its_own_ttl(guard):
    """``start --ttl-min 5``: the lock is reclaimable at minute 6, not minute 30."""
    cg, _state, lock = guard
    _own(lock, "120001", age_s=360.0, ttl_min=5)
    acquired, owner = cg.acquire(30)
    assert acquired is True, (
        "the owner declared a 5 minute lease and the lock is 6 minutes old, but "
        "the peer's own 30 minute default kept it alive past the declared lease"
    )
    assert owner is None


def test_an_owner_record_without_a_lease_still_uses_the_callers_value(guard):
    """Control: pre-existing locks and every existing fixture take this path."""
    cg, _state, lock = guard
    _own(lock, "120002", age_s=60.0)
    assert cg.acquire(30)[0] is False, "a 1 minute old lock must not be stolen by a 30 minute lease"
    _own(lock, "120003", age_s=3600.0)
    assert cg.acquire(30)[0] is True, "a 60 minute old ttl-less lock must be reclaimable at 30"


def test_ensure_branch_records_the_lease_it_announces(guard, monkeypatch):
    """The echoed ``lock_ttl_min`` must also be written into ``owner.json``."""
    cg, _state, lock = guard
    lock.mkdir()
    def fake_git(*argv: str) -> str:
        # branch --list must come back empty or every run id looks taken
        return "deadbeef" if argv[:1] == ("rev-parse",) else ""

    monkeypatch.setattr(cg, "git", fake_git)
    # ``resolve_run_id`` probes the real archive; it is not what is under test.
    monkeypatch.setattr(cg, "archive_taken", lambda run_id: False)
    cg.ensure_branch("agent1", "120004", ttl_min=90)
    owner = json.loads((lock / "owner.json").read_text())
    assert owner["lock_ttl_min"] == 90, (
        "the receipt says 90 minutes but the owner record carries no lease, so "
        "the guard's own staleness test cannot honour it"
    )
    assert owner["run_id"] == "120004" and owner["agent"] == "agent1"

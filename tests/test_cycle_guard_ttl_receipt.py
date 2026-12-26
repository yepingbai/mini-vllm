"""The ``start`` receipt must echo the TTL the lock actually enforces.

``docs/CYCLE_RUNBOOK.md`` tells an operator that "the ``lock_ttl_min`` echoed in
the ``start`` payload *is* the TTL" -- the number ``acquire()`` compares the lock
age against.  ``acquire(args.ttl_min)`` honours ``--ttl-min`` (default 30), but
the receipt emitted by ``ensure_branch`` used to carry a hardcoded ``30``, so
``start --ttl-min 45`` produced a payload promising 30 minutes while the lock
lived 45.  The receipt is what an operator reads, so a lying receipt is the only
thing they have to go on when deciding whether a lock may be stolen -- and since
cycle 205219 the same value is also *stored* in ``owner.json`` as
``lock_ttl_min``, where ``acquire()`` reads it to judge a held lock by its own
declared lease (``tests/test_cycle_guard_recorded_lease.py``).  The echo stays
``args.ttl_min`` so that the announcement and the record cannot disagree.

These tests drive ``cmd_start`` and the real ``main`` dispatch and pin both
directions: a non-default TTL is echoed, and the default path still prints
``30`` (the fix must not turn every receipt into "whatever argparse defaulted
to" in a different way).  ``ttl_min=0`` is not covered on purpose: it is a
degenerate value that makes every lock instantly stale, not a contract.
"""

from __future__ import annotations

import argparse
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
    # The published-base check shells out to git; it is not what is under test.
    monkeypatch.setattr(cycle_guard, "base_ref_refusal", lambda: None)
    return cycle_guard, state, lock


def _args(**over):
    base = {"agent": "agent1", "run_id": "192599", "ttl_min": 30}
    base.update(over)
    return argparse.Namespace(**base)


def _fake_git(monkeypatch, *, status: str = ""):
    def fake(*argv: str) -> str:
        if argv == ("status", "--porcelain=v1"):
            return status
        return ""

    monkeypatch.setattr(cycle_guard, "git", fake)


def _receipt(capsys) -> dict:
    return json.loads(capsys.readouterr().out.strip().splitlines()[-1])


def test_a_non_default_ttl_is_echoed_by_the_receipt(guard, monkeypatch, capsys):
    """RED before the fix: the receipt said 30 while ``acquire`` got 45."""
    _, _state, lock = guard
    _fake_git(monkeypatch)

    assert (cycle_guard.cmd_start(_args(ttl_min=45)) or 0) == 0

    payload = _receipt(capsys)
    assert payload["acquired"] is True
    assert payload["lock_ttl_min"] == 45
    assert lock.exists()


def test_the_default_ttl_still_reads_30(guard, monkeypatch, capsys):
    """Control: the default path must stay byte-for-byte 30."""
    _, _state, lock = guard
    _fake_git(monkeypatch)

    assert (cycle_guard.cmd_start(_args()) or 0) == 0

    payload = _receipt(capsys)
    assert payload["lock_ttl_min"] == 30
    assert lock.exists()


def test_the_cli_plumbs_ttl_min_into_the_receipt(guard, monkeypatch, capsys):
    """The shell contract: ``--ttl-min 90`` must reach the payload, not just the API."""
    _, _state, _lock = guard
    _fake_git(monkeypatch)
    monkeypatch.setattr(sys, "argv",
                        ["cycle_guard.py", "start", "--run-id", "192599",
                         "--agent", "agent1", "--ttl-min", "90"])
    with pytest.raises(SystemExit) as excinfo:
        cycle_guard.main()
    assert (excinfo.value.code or 0) == 0

    payload = _receipt(capsys)
    assert payload["lock_ttl_min"] == 90

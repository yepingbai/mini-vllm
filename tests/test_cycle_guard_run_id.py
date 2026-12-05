"""The cycle identifier must be free in the archive, not just in the branches.

Cycle 143001 derived its run id from the clock (``HHMMSS`` = 143001), found
``bench-dev-improved-143001-agent1`` already taken by a cycle two days earlier,
and suffixed *only the branch* (``...-agent1-r2``) while keeping run_id 143001.
``benchmarks/ledger/143001.json`` and ``benchmarks/results/gates/143001/``
already existed, so the cycle overwrote the archived ``no_gate.json`` /
``pytest.json`` (restored from git by hand) and ``scripts/record_ledger.py``
then refused to record ("already exists; ledger entries are immutable"),
forcing a manual ``143001-r2`` re-record, a registry rebuild and a restore
commit.

These tests drive the guard's own helpers (``ensure_branch`` /
``resolve_run_id`` / ``cmd_release``) with a frozen clock, a fake ``git`` and a
throwaway ledger+gate tree: no real git, no repo mutation, no sleeping.
"""

from __future__ import annotations

import argparse
import json

import pytest

from scripts import cycle_guard


class FrozenClock:
    """Deterministic ``time`` stand-in: the clock always reads 14:40:02."""

    hhmmss = "144002"

    def strftime(self, fmt: str) -> str:
        if fmt == "%H%M%S":
            return self.hhmmss
        return "2026-12-02T14:40:02+0800"

    def time(self) -> float:
        return 1_800_000_002.0

    def time_ns(self) -> int:
        return 1_800_000_002_000_000_000


class FakeGit:
    """Minimal in-memory git: only the calls ``ensure_branch`` makes."""

    def __init__(self, branches=()) -> None:
        self.branches = set(branches)
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, *args: str) -> str:
        self.calls.append(args)
        if args == ("rev-parse", "HEAD"):
            return "deadbeef" * 5
        if args[:2] == ("branch", "--list"):
            return f"  {args[2]}" if args[2] in self.branches else ""
        if args[:2] == ("checkout", "-b"):
            assert args[2] not in self.branches, "branch would already exist"
            self.branches.add(args[2])
            return ""
        raise AssertionError(f"unexpected git call: {args}")


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    """Throwaway repo root: ledger+gate tree, lock state, frozen clock."""
    root = tmp_path / "repo"
    (root / "benchmarks" / "ledger").mkdir(parents=True)
    gates = root / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    state = root / ".orchestrator"
    lock = state / "cycle.lock"
    monkeypatch.setattr(cycle_guard, "ROOT", root)
    monkeypatch.setattr(cycle_guard, "STATE", state)
    monkeypatch.setattr(cycle_guard, "LOCK", lock)
    monkeypatch.setattr(cycle_guard, "OWNER", lock / "owner.json")
    monkeypatch.setattr(cycle_guard, "time", FrozenClock())
    lock.mkdir(parents=True)
    return root, gates, lock


def _start(monkeypatch, gitfake, run_id=None):
    """Run ``ensure_branch`` and return the emitted receipt."""
    monkeypatch.setattr(cycle_guard, "git", gitfake)
    captured: dict = {}
    monkeypatch.setattr(cycle_guard, "emit", lambda payload: captured.update(payload))
    cycle_guard.ensure_branch("agent1", run_id)
    return captured


def test_ledger_collision_suffixes_run_id_and_receipt(repo, monkeypatch):
    root, _gates, lock = repo
    (root / "benchmarks" / "ledger" / "144002.json").write_text("{}\n")
    out = _start(monkeypatch, FakeGit())

    assert out["run_id"] == "144002-r2"
    assert out["branch"] == "bench-dev-improved-144002-r2-agent1"
    owner = json.loads((lock / "owner.json").read_text())
    assert owner["run_id"] == out["run_id"]
    assert owner["branch"] == out["branch"]
    assert "release --run-id 144002-r2" in out["hint"]


def test_gate_dir_collision_suffixes_run_id(repo, monkeypatch):
    _root, gates, lock = repo
    (gates / "144002").mkdir()
    (gates / "144002" / "pytest.json").write_text("{}\n")
    out = _start(monkeypatch, FakeGit())

    assert out["run_id"] == "144002-r2"
    assert out["branch"] == "bench-dev-improved-144002-r2-agent1"
    assert json.loads((lock / "owner.json").read_text())["run_id"] == "144002-r2"


def test_branch_collision_alone_also_suffixes_run_id(repo, monkeypatch):
    out = _start(monkeypatch, FakeGit({"bench-dev-improved-144002-agent1"}))

    assert out["run_id"] == "144002-r2"
    assert out["branch"] == "bench-dev-improved-144002-r2-agent1"


def test_free_identifier_keeps_exact_hhmmss(repo, monkeypatch):
    out = _start(monkeypatch, FakeGit())

    assert out["run_id"] == "144002"
    assert out["branch"] == "bench-dev-improved-144002-agent1"
    assert "release --run-id 144002" in out["hint"]


def test_suffix_walks_upward_while_taken(repo, monkeypatch):
    root, gates, _lock = repo
    for name in ("144002", "144002-r2"):
        (root / "benchmarks" / "ledger" / f"{name}.json").write_text("{}\n")
    (gates / "144002-r3").mkdir()
    monkeypatch.setattr(cycle_guard, "git", FakeGit())
    assert cycle_guard.resolve_run_id("144002", "agent1") == "144002-r4"
    # The suffixed id is itself checked, so a duplicate r2 is impossible.
    assert cycle_guard.archive_taken("144002-r2") is True
    assert cycle_guard.archive_taken("144002-r4") is False


def test_suffix_search_is_bounded_and_fails_loud(repo, monkeypatch):
    root, _gates, _lock = repo
    for name in ["144002"] + [f"144002-r{n}" for n in range(2, 6)]:
        (root / "benchmarks" / "ledger" / f"{name}.json").write_text("{}\n")
    monkeypatch.setattr(cycle_guard, "git", FakeGit())
    with pytest.raises(cycle_guard.NoFreeRunId, match="no free run id"):
        cycle_guard.resolve_run_id("144002", "agent1", limit=5)
    # It is a RuntimeError so existing callers keep their broad handling.
    assert issubclass(cycle_guard.NoFreeRunId, RuntimeError)


def test_release_clears_the_lock_of_a_suffixed_start(repo, monkeypatch):
    root, _gates, lock = repo
    (root / "benchmarks" / "ledger" / "144002.json").write_text("{}\n")
    out = _start(monkeypatch, FakeGit(), run_id="144002-r2")
    assert out["run_id"] == "144002-r2"
    assert json.loads((lock / "owner.json").read_text())["run_id"] == "144002-r2"

    released: dict = {}
    monkeypatch.setattr(cycle_guard, "emit", lambda payload: released.update(payload))
    cycle_guard.cmd_release(argparse.Namespace(run_id="144002-r2"))

    assert released == {"released": True, "run_id": "144002-r2"}
    assert not lock.exists(), "a matching suffixed run id must clear the lock"

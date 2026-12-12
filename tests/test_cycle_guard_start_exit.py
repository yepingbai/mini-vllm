"""A refused ``cycle_guard.py start`` must exit non-zero.

``cmd_start`` refuses a start for three reasons: the published base ref is not
the local one, the worktree is dirty, or the branch bootstrap raised.  Only the
first exits non-zero; the other two printed their refusal payload and then fell
off the end of a ``-> None`` handler, so ``main``'s ``sys.exit(args.func(args)
or 0)`` turned them into **exit 0**.

That matters because the cycle prompt is a ``&&``-style sequence: the lock is
already released by then, no cycle branch was cut, and every later step
(cherry-pick, ledger, publish) runs against whatever branch the shell happened
to be on.  The runbook's compaction rule ("commit by T+6 or stop") also keys off
a step that can no longer fail.

``test_cycle_guard_release_exit`` fixed the same class for ``release``; these
tests pin ``start``.  ``lock_busy`` is deliberately left at 0 -- it is the
documented "skip this cycle" answer, not a failure, and is asserted as the
control so the fix cannot over-correct.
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
    base = {"agent": "agent1", "run_id": "172001", "ttl_min": 30}
    base.update(over)
    return argparse.Namespace(**base)


def _fake_git(monkeypatch, *, status: str = "", checkout_exc: Exception | None = None):
    calls: list[tuple[str, ...]] = []

    def fake(*argv: str) -> str:
        calls.append(argv)
        if argv == ("status", "--porcelain=v1"):
            return status
        if argv[0] == "checkout" and checkout_exc is not None:
            raise checkout_exc
        return ""

    monkeypatch.setattr(cycle_guard, "git", fake)
    return calls


def _cli(monkeypatch, argv: list[str]) -> int:
    monkeypatch.setattr(sys, "argv", ["cycle_guard.py", *argv])
    with pytest.raises(SystemExit) as excinfo:
        cycle_guard.main()
    code = excinfo.value.code
    return 0 if code is None else code


def test_cmd_start_returns_1_on_a_dirty_worktree(guard, monkeypatch, capsys):
    _, _state, lock = guard
    _fake_git(monkeypatch, status="?? scratch.py\n M mini_vllm/config.py\n")
    monkeypatch.setattr(cycle_guard, "ensure_branch", lambda *a: pytest.fail("cut a branch"))

    assert cycle_guard.cmd_start(_args()) == 1

    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["acquired"] is False
    assert payload["reason"] == "dirty_worktree"
    assert payload["files"] == ["?? scratch.py", " M mini_vllm/config.py"]
    # A refused start must not leave the lock behind for the next cycle.
    assert not lock.exists()


def test_cmd_start_returns_1_when_the_branch_bootstrap_raises(guard, monkeypatch, capsys):
    _, _state, lock = guard
    _fake_git(monkeypatch, checkout_exc=RuntimeError("fatal: checkout failed"))

    assert cycle_guard.cmd_start(_args()) == 1

    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["acquired"] is False
    assert payload["reason"] == "bootstrap_failed"
    assert "checkout failed" in payload["error"]
    assert not lock.exists()


def test_the_cli_turns_a_refused_start_into_systemexit_1(guard, monkeypatch, capsys):
    """The shell-visible contract, through the real ``main`` dispatch."""
    _, _state, lock = guard
    _fake_git(monkeypatch, status="?? scratch.py\n")

    assert _cli(monkeypatch, ["start", "--run-id", "172001"]) == 1
    assert "dirty_worktree" in capsys.readouterr().out


def test_a_start_that_really_runs_still_exits_0(guard, monkeypatch, capsys):
    """Control: success stays 0, and a busy lock stays 0 too (documented skip)."""
    _, _state, lock = guard
    _fake_git(monkeypatch)
    cut: list[tuple[str, str, int]] = []
    monkeypatch.setattr(cycle_guard, "ensure_branch",
                        lambda a, r, t: cut.append((a, r, t)))

    assert _cli(monkeypatch, ["start", "--run-id", "172001", "--agent", "agent1"]) == 0
    # The TTL is plumbed through to the receipt; ``--ttl-min`` was not passed,
    # so the argparse default (30) is the one that must arrive.
    assert cut == [("agent1", "172001", 30)]
    assert lock.exists()

    # Second start while the first lock is live: ``cycle skipped: lock_busy``.
    assert _cli(monkeypatch, ["start", "--run-id", "172002"]) == 0
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["reason"] == "lock_busy"
    assert len(cut) == 1

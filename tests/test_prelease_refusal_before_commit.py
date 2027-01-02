"""A blocking publish refusal must be decided before the irreversible writes.

``scripts/prelease_publish.py --commit --push`` used to run ``git add -A
benchmarks``, ``git commit`` and ``git push origin prerelease`` and only
*then* evaluate ``registry_blocks_publish`` / ``ledger_history_violations``
and print "refusing to publish" with exit 1.  A run the tool declares
refused was therefore already on the remote, and no re-run can undo it --
the exact unrecoverable publish this pipeline exists to prevent.

These tests drive the real ``main()`` with the git layer stubbed, so they
pin ordering (which side of the write the refusal sits on) rather than any
message or policy.
"""

from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

from scripts import prelease_publish as pp


class _Recorder:
    """Stands in for ``pp.git`` and records every argv it is handed."""

    def __init__(self, status: str = "M benchmarks/ledger/150004.json") -> None:
        self.calls: list[tuple[str, ...]] = []
        self.status = status

    def __call__(self, *argv: str, check: bool = True) -> str:
        self.calls.append(tuple(argv))
        if argv[:2] == ("rev-parse", "--abbrev-ref"):
            return "prerelease"
        if argv[:2] == ("status", "--porcelain"):
            return self.status
        return ""

    @property
    def writes(self) -> list[tuple[str, ...]]:
        return [call for call in self.calls if call[0] in ("add", "commit", "push")]


def _drive(
    monkeypatch, *, blocked: bool, history: bool, flags=None, quiet: bool = True,
    status: str = "M benchmarks/ledger/150004.json",
) -> tuple[int, _Recorder]:
    """Run ``main()`` as ``--commit --push`` with everything but git stubbed."""
    recorder = _Recorder(status=status)
    monkeypatch.setattr(pp, "git", recorder)
    monkeypatch.setattr(pp, "read_ledger", lambda: [])
    monkeypatch.setattr(pp, "unrecorded_run", lambda run_id: None)
    monkeypatch.setattr(pp, "registry_blocks_publish", lambda run_id, registry: blocked)
    monkeypatch.setattr(pp, "ledger_history_violations", lambda: ["x"] if history else [])
    monkeypatch.setattr(pp, "py", lambda *a, **k: None)
    monkeypatch.setattr(
        pp, "run", lambda *a, **k: SimpleNamespace(stdout="", stderr="", returncode=0)
    )
    monkeypatch.setattr(pp, "summarise", lambda entries, run_id: "summary")
    argv = [
        "prelease_publish.py",
        "--run-id", "150004",
        *(["--commit", "--push"] if flags is None else flags),
        "--no-registry",
        "--no-trend",
        "--no-dashboard",
    ]
    if quiet:
        argv.append("--quiet")
    monkeypatch.setattr(sys, "argv", argv)
    return pp.main(), recorder


def test_history_violation_refuses_before_any_git_write(monkeypatch):
    """A rewritten ledger row must stop the run *before* it is published."""
    rc, recorder = _drive(monkeypatch, blocked=False, history=True)
    assert rc == 1
    assert recorder.writes == [], (
        "refused run still wrote: "
        f"{recorder.writes} -- the refusal is downstream of the push again"
    )


def test_ledger_violation_refuses_before_the_first_artifact_write(monkeypatch):
    """A refused run must not stamp the gate record before it decides.

    The git-write tests above only see ``add``/``commit``/``push``.  The first
    irreversible write is earlier than those: 0g rewrites
    ``benchmarks/results/gates/<run>/pytest.json`` with a ``published`` block,
    which is what made a refused publish leave behind evidence of a
    publication it then declined to perform.  ``stamp_run_tree`` is the
    witness, because it is the first writer 0g reaches: on a run the
    append-only ledger check refuses, it must never be called.
    """
    stamped: list[str] = []
    monkeypatch.setattr(
        pp, "stamp_run_tree", lambda run_id: (stamped.append(run_id), ([], None))[1]
    )
    rc, recorder = _drive(monkeypatch, blocked=False, history=True)
    assert rc == 1
    assert stamped == [], (
        "refused run already stamped the gate record: "
        f"{stamped} -- the ledger check is downstream of the first write again"
    )
    assert recorder.writes == []


def test_registry_violation_refuses_before_any_git_write(monkeypatch):
    """Same for the G4 registry invariant, which shares the commit path."""
    rc, recorder = _drive(monkeypatch, blocked=True, history=False)
    assert rc == 1
    assert recorder.writes == [], f"refused run still wrote: {recorder.writes}"


def test_a_clean_run_still_commits_and_pushes(monkeypatch):
    """Positive control: the refusal must not swallow every publish."""
    rc, recorder = _drive(monkeypatch, blocked=False, history=False)
    assert rc == 0
    verbs = [call[0] for call in recorder.writes]
    assert verbs == ["add", "commit", "push"], verbs
    assert ("push", "origin", "prerelease") in recorder.writes


def test_refusal_block_is_above_the_commit_block():
    """Source-order pins, so a later edit cannot quietly move them back down."""
    source = open(pp.__file__, encoding="utf-8").read()
    # The append-only ledger check is evaluated where it stands, so pin its
    # evaluation above the first write (0g's stamp), not merely above the
    # commit: the write it used to sit behind runs seven artifact writers.
    ledger_check = source.index("ledger_history = ledger_history_violations()")
    first_write = source.index("stamp_run_tree(args.run_id)")
    assert ledger_check < first_write, (
        "the append-only ledger check is below 0g's stamp again: a refused "
        "publish would write artifacts first"
    )
    # Anchor on the refusal *decision*, not on any registry_blocks_publish() call:
    # there is an earlier preflight call site, so anchoring on the call name made
    # this pin pass on the unpatched source as well.
    refusal = source.index("if stale or blocked:")
    # Anchor on the commit *branch*, not on its first statement: the block gained a
    # precondition (``--commit`` must not sweep non-artifact paths), and pinning
    # `if not changed` made an unrelated, later hardening look like a regression.
    # 033711: the branch precondition gained ``and not args.check`` (``--check``
    # documents "verify only, write nothing" yet used to run add/commit/push),
    # so the pinned literal is the whole guard, not the old ``if args.commit:``.
    commit = source.index("if args.commit and not args.check:")
    assert refusal < commit, "the blocking refusal is below the git writes again"


def test_the_script_still_calls_main_when_executed():
    """The tool must remain runnable: `python3 scripts/prelease_publish.py`.

    Moving the refusal block is a source edit in a file whose only entry point
    is the trailing ``if __name__ == "__main__": raise SystemExit(main())``.
    An edit that drops that trailer leaves a tool that imports cleanly, passes
    every in-process test that calls ``main()`` directly, and silently does
    nothing (exit 0) when the operator runs it.  Executing it with ``--help``
    is the cheapest proof that the trailer still runs ``main()``.
    """
    import subprocess

    root = __import__("pathlib").Path(__file__).resolve().parent.parent
    proc = subprocess.run(
        [sys.executable, str(root / "scripts" / "prelease_publish.py"), "--help"],
        capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 0, proc.stderr
    assert "usage:" in proc.stdout.lower(), (
        "running the script printed no usage line -- the __main__ trailer is gone, "
        f"so the tool is a no-op (stdout={proc.stdout!r})"
    )


def test_check_mode_never_commits_even_when_asked_to(monkeypatch):
    """``--check`` promises "verify only, write nothing".

    The artifact writers were all gated on ``args.check``; the git block at
    ``scripts/prelease_publish.py:1827`` was gated only on ``args.commit``, so
    ``--check --commit [--push]`` performed the irreversible publication it
    claims merely to preview.  The dirty path here is a version bundle: derived
    (so the pre-commit sweep accepts it) yet outside the stale set, which is the
    ordinary state in which the block was reachable.
    """
    rc, recorder = _drive(
        monkeypatch, blocked=False, history=False,
        flags=["--check", "--commit", "--push"],
        status="M benchmarks/results/versions/v011/README.md",
    )
    assert recorder.writes == [], (
        "--check published: "
        f"{recorder.writes} -- the flag claims verify-only and wrote to git"
    )
    assert rc == 0


def test_check_mode_does_not_claim_a_commit_in_its_summary(monkeypatch, capsys):
    """The printed summary must not say 已提交 for a run that committed nothing."""
    _drive(
        monkeypatch, blocked=False, history=False,
        flags=["--check", "--commit"], quiet=False,
        status="M benchmarks/results/versions/v011/README.md",
    )
    out = capsys.readouterr().out
    assert "已提交" not in out, (
        "the summary claimed the artifacts were committed while --check wrote nothing:\n" + out
    )

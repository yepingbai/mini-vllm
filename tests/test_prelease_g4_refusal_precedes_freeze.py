"""This run's own G4 violation must be refused before the first write.

``registry_blocks_publish`` decided at step 2, i.e. after 0g had stamped the
run's gate record (``published`` in ``pytest.json``) and after step 1 had handed
out an immutable ``vNNN``: the publish it refuses had already written evidence
of a publication it then declined to perform, and a frozen version number cannot
be given back.  ``--no-registry`` made it worse -- that shape builds no registry
at all, step 2 evaluated the predicate on ``{}``, and
``registry_blocks_publish`` answers ``False`` for ``{}``, so the refusal was
unreachable on exactly the runs that stamp and freeze.

The fix is a relocation, not a new rule: 0d already builds the same registry in
memory, so the same predicate is evaluated there, before 0g.  These tests drive
the real ``main()`` with the git layer stubbed and pin the ordering, not any
message.  The registry those runs are judged against is fabricated on purpose:
what is under test is *where* the predicate is asked, and a fabricated registry
keeps the answer independent of what the shipped archive happens to contain
today.
"""

from __future__ import annotations

import sys
from types import SimpleNamespace

from scripts import prelease_publish as pp

RUN = "150004"


class _Recorder:
    """Stands in for ``pp.git`` and records every argv it is handed."""

    def __init__(self, status: str = f"M benchmarks/ledger/{RUN}.json") -> None:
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


def _drive(monkeypatch, *, violations: list[str], argv_extra: list[str] | None = None):
    """Run ``main()`` against a fabricated registry, recording the first writers."""
    recorder = _Recorder()
    stamped: list[str] = []
    registry = {"entries": [], "invariant": {"violations": list(violations)}}

    monkeypatch.setattr(pp, "git", recorder)
    monkeypatch.setattr(pp, "read_ledger", lambda: [])
    monkeypatch.setattr(pp, "unrecorded_run", lambda run_id: None)
    monkeypatch.setattr(pp, "ledger_history_violations", lambda: [])
    monkeypatch.setattr(pp, "py", lambda *a, **k: None)
    monkeypatch.setattr(
        pp, "run", lambda *a, **k: SimpleNamespace(stdout="", stderr="", returncode=0)
    )
    monkeypatch.setattr(pp, "summarise", lambda entries, run_id: "summary")
    monkeypatch.setattr(pp.gate_registry, "build_registry", lambda *a, **k: registry)
    # Both have their own suites (tests/test_prelease_freeze_violation.py and
    # tests/test_prelease_pin_preflight_precedes_freeze.py).  A fabricated
    # registry would make their answers meaningless -- e.g. an empty "entries"
    # list looks exactly like pin drift -- so they are neutralised, not weakened.
    monkeypatch.setattr(pp, "violation_before_freeze", lambda registry: None)
    monkeypatch.setattr(pp, "unstable_pin_problem", lambda registry: None)
    monkeypatch.setattr(
        pp, "stamp_run_tree", lambda run_id: (stamped.append(run_id), ([], None))[1]
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "prelease_publish.py",
            "--run-id", RUN,
            "--commit",
            *(argv_extra if argv_extra is not None else ["--push", "--no-registry", "--no-trend", "--no-dashboard"]),
            "--quiet",
        ],
    )
    return pp.main(), recorder, stamped


def test_a_no_registry_run_cannot_escape_the_refusal(monkeypatch):
    """The hole: ``--no-registry`` left the predicate reading ``{}``.

    ``registry_blocks_publish`` is the real function here, so the ``{}`` answer
    below is the shipped semantics, not a stub's opinion.  On the unpatched
    source this run stamps and commits (rc 0) while 0d holds the very registry
    that names it as a violation.
    """
    rc, recorder, stamped = _drive(monkeypatch, violations=[RUN])
    assert rc == 1, "--no-registry published a run its own registry calls a G4 violation"
    assert stamped == [], f"refused run stamped the gate record first: {stamped}"
    assert recorder.writes == [], f"refused run still wrote: {recorder.writes}"


def test_the_refusal_lands_before_the_stamp_and_the_freeze(monkeypatch):
    """Same shape as 0c/0d/0d-ter: the verdict precedes every irreversible write."""
    rc, recorder, stamped = _drive(monkeypatch, violations=[RUN])
    assert rc == 1
    source = open(pp.__file__, encoding="utf-8").read()
    # Distinct literals: the step-2 backstop asks about ``registry``, the
    # preflight about ``preflight``, so this anchor names exactly one call site.
    preflight = source.index("if registry_blocks_publish(args.run_id, preflight):")
    stamp = source.index("stamp_run_tree(args.run_id)")
    freeze = source.index('py("scripts/version_snapshot.py", "--latest")')
    # The commit block used to be located by the literal ``if args.commit:``, which
    # ``b3ccafa4`` (033711-p6: ``--check`` must never commit or push) rewrote as
    # ``if args.commit and not args.check:``.  That flag test is a branch
    # condition, not a write: pinning it makes the test fail whenever the
    # condition gains a conjunct, and says nothing about the order of the write.
    # Anchor on the first irreversible verb instead -- the refusal has to sit
    # above it, and a ``--check`` run never reaches it at all.
    first_write = source.index('git("add", "-A", "benchmarks")')
    assert preflight < stamp, "the G4 refusal is below 0g's stamp again"
    assert preflight < freeze, "the G4 refusal is below step 1's immutable vNNN again"
    assert preflight < first_write, "the G4 refusal is below the publish commit again"


def test_a_clean_run_still_stamps_and_commits(monkeypatch):
    """Positive control: the relocation must not swallow every publish."""
    rc, recorder, stamped = _drive(monkeypatch, violations=[])
    assert rc == 0
    assert stamped == [RUN], "a clean run stopped before its gate record was stamped"
    verbs = [call[0] for call in recorder.writes]
    assert verbs == ["add", "commit", "push"], verbs

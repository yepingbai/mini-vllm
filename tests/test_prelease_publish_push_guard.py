"""``--push`` must only ever publish an actual ``prerelease`` checkout.

``prelease_publish.py --push`` runs ``git push origin prerelease``, which pushes
the SHA HEAD points at.  From a ``bench-dev-improved-*`` cycle branch that
fast-forwards ``origin/prerelease`` onto an unmerged candidate: the warn-only
branch probe (``if branch != "prerelease": say(...)``) printed a line and then
pushed anyway.  These tests pin the refusal, its exit code, and the fact that it
happens before anything is written or committed.
"""

from __future__ import annotations

import sys

import pytest

from scripts import prelease_publish


def test_prerelease_is_allowed():
    assert prelease_publish.push_branch_refusal("prerelease") is None


def test_cycle_branch_is_refused_and_named():
    branch = "bench-dev-improved-145002-agent1"
    message = prelease_publish.push_branch_refusal(branch)
    assert message is not None
    assert branch in message
    assert "prerelease" in message
    assert "fast-forward" in message


@pytest.mark.parametrize("probe", [None, "", "HEAD"])
def test_detached_or_empty_probe_is_refused(probe):
    message = prelease_publish.push_branch_refusal(probe)
    assert message is not None
    assert "detached HEAD" in message
    assert "prerelease" in message


def test_main_returns_2_before_writing_on_a_cycle_branch(monkeypatch, capsys):
    monkeypatch.setattr(
        prelease_publish, "git", lambda *a, **k: "bench-dev-improved-145002-agent1"
    )
    monkeypatch.setattr(sys, "argv", ["prelease_publish.py", "--push", "--commit"])

    def boom(*a, **k):  # any write/commit/read after the guard is a failure
        raise AssertionError(f"guard is not first: {a}")

    for name in ("run", "py", "read_ledger", "version_snapshot", "unrecorded_run"):
        if hasattr(prelease_publish, name):
            monkeypatch.setattr(prelease_publish, name, boom)

    assert prelease_publish.main() == 2
    out = capsys.readouterr().out
    assert "refusing to push" in out
    assert "bench-dev-improved-145002-agent1" in out


def test_main_does_not_refuse_a_plain_commit_on_a_cycle_branch(monkeypatch):
    """``--commit`` without ``--push`` stays a local, reversible operation."""
    monkeypatch.setattr(
        prelease_publish, "git", lambda *a, **k: "bench-dev-improved-145002-agent1"
    )
    monkeypatch.setattr(sys, "argv", ["prelease_publish.py", "--commit"])
    monkeypatch.setattr(
        prelease_publish, "read_ledger", lambda: (_ for _ in ()).throw(RuntimeError("reached"))
    )
    # The guard is push-only: execution reaches the next step, which we aborted
    # with a sentinel instead of doing any real work.
    with pytest.raises(RuntimeError, match="reached"):
        prelease_publish.main()


def test_guard_precedes_the_first_write_in_the_source():
    source = (prelease_publish.__file__)
    with open(source, encoding="utf-8") as handle:
        text = handle.read()
    guard = text.index("if args.push:")
    refusal = text.index("refusal = push_branch_refusal(branch)")
    first_write = text.index('if args.check:\n        proc = run(')
    assert guard < refusal < first_write
    assert "return 2" in text[refusal:first_write]
    # The old warn-only probe must not be the only response to a wrong branch.
    assert text.index("push_branch_refusal(branch)") < text.index("entries = read_ledger()")

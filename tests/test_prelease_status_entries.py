"""Pins the one reader every ``git status --porcelain`` consumer goes through.

The publisher reads ``git status`` twice: to decide which artifacts publish
regenerated, and to decide whether ``--commit`` would sweep a file it does not
own.  A one-character hazard hides in both, and both lost the same file:

``git()`` returns ``run(...).stdout.strip()``, so the *first* porcelain line
arrives without its leading space -- ``" M path"`` becomes ``"M path"``, one
character short of the ``XY <path>`` layout.  A reader that slices ``line[3:]``
skips it.  The last cycle saw the first half of this: the projection stamp
reported 8 projections where the tree had 9, and the missing one was
``GATE_REGISTRY.md`` because it sorted first.  The second half was never
observed -- ``commit_sweep_violations`` would have adopted the first foreign
file into the publish commit instead of refusing the commit -- and that is the
expensive direction: ``--commit`` stages ``benchmarks/`` with ``git add -A``, so
"adopted" means "shipped inside a commit whose message says it contains
artifacts".
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import prelease_publish as pp  # noqa: E402


def test_keeps_a_first_line_whose_leading_space_git_stripped():
    stripped = "M docs/CYCLE_RUNBOOK.md\n M docs/TEAM_PROTOCOL.md\n"
    assert pp.status_entries(stripped) == ["docs/CYCLE_RUNBOOK.md", "docs/TEAM_PROTOCOL.md"]


def test_does_not_mangle_a_genuinely_staged_entry():
    # "M  path" is staged with a clean worktree: the third column is the
    # separator, so the repair above must not fire and invent a status.
    assert pp.status_entries("M  docs/CYCLE_RUNBOOK.md\n") == ["docs/CYCLE_RUNBOOK.md"]
    assert pp.status_entries("?? benchmarks/ledger/094414.json\n") == ["benchmarks/ledger/094414.json"]


def test_reads_both_sides_of_a_rename_and_unquotes_spaces():
    assert pp.status_entries("R  old.html -> new.html\n") == ["old.html", "new.html"]
    assert pp.status_entries(' M "docs/a b.md"\n') == ["docs/a b.md"]


def test_ignores_lines_that_are_not_entries():
    assert pp.status_entries("") == []
    assert pp.status_entries("garbage\n") == []
    assert pp.status_entries(" M \n") == []


def test_commit_sweep_refuses_the_first_foreign_file():
    """The regression: the buggy reader skipped exactly this line."""
    stripped = "M benchmarks/make_trend.py\n M benchmarks/results/PERF_TREND.md\n"
    assert pp.commit_sweep_violations(stripped) == ["benchmarks/make_trend.py"]


def test_commit_sweep_still_allows_what_publish_renders():
    porcelain = (
        "M benchmarks/results/GATE_REGISTRY.md\n"
        " M benchmarks/results/dashboard/index.html\n"
        " M benchmarks/results/gates/094414/no_gate.json\n"
        "?? benchmarks/ledger/094414.json\n"
    )
    # ``benchmarks/results/``, ``benchmarks/ledger/`` and ``benchmarks/figs/``
    # are all publish's own territory (``DERIVED_ROOTS``), so nothing here is
    # foreign; the repair above must not turn a rendered path into a refusal.
    assert pp.commit_sweep_violations(porcelain) == []

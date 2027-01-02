"""Every run the runbook narrates must exist in the archive.

Each runbook section starts by naming the round it tells the story of.  Every
reader arm reads ledgers, gate directories and bundles; nothing followed a
heading back to its round.

Measured: 73 sections name a round, all 73 have a ledger row and a gate
directory, and no round is narrated twice.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _run(root, run, ledger=True, gates=True):
    if ledger:
        folder = Path(root) / "benchmarks" / "ledger"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{run}.json").write_text("{}")
    if gates:
        (Path(root) / "benchmarks" / "results" / "gates" / run).mkdir(parents=True, exist_ok=True)


def _runbook(root, *sections):
    docs = Path(root) / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    body = "\n\n".join(f"## {n} Cycle {run} (tooling): title\n\ntext" for n, run in sections)
    (docs / "CYCLE_RUNBOOK.md").write_text(body + "\n")


def test_a_section_backed_by_a_row_and_a_directory_is_green(tmp_path):
    _run(tmp_path, "210000")
    _runbook(tmp_path, ("7.1", "210000"))
    assert crs._runbook_section_run_unbound(tmp_path) == []


def test_a_missing_ledger_row_is_red(tmp_path):
    _run(tmp_path, "210001", ledger=False)
    _runbook(tmp_path, ("7.1", "210001"))
    bad = crs._runbook_section_run_unbound(tmp_path)
    assert len(bad) == 1 and "benchmarks/ledger/210001.json" in bad[0]


def test_a_missing_run_directory_is_red(tmp_path):
    _run(tmp_path, "210002", gates=False)
    _runbook(tmp_path, ("7.1", "210002"))
    bad = crs._runbook_section_run_unbound(tmp_path)
    assert len(bad) == 1 and "run directory" in bad[0]


def test_a_round_narrated_twice_is_red(tmp_path):
    _run(tmp_path, "210003")
    _runbook(tmp_path, ("7.1", "210003"), ("7.2", "210003"))
    bad = crs._runbook_section_run_unbound(tmp_path)
    assert len(bad) == 1 and "2 times" in bad[0]


def test_the_text_names_the_run(tmp_path):
    _run(tmp_path, "210004", ledger=False)
    _runbook(tmp_path, ("7.4", "210004"))
    assert "210004" in crs._runbook_section_run_unbound(tmp_path)[0]


def test_a_retry_suffix_is_a_run_id_too(tmp_path):
    _run(tmp_path, "210005-r2")
    _runbook(tmp_path, ("7.5", "210005-r2"))
    assert crs._runbook_section_run_unbound(tmp_path) == []


def test_a_retry_suffix_missing_from_the_archive_is_red(tmp_path):
    _run(tmp_path, "210005-r2", ledger=False)
    _runbook(tmp_path, ("7.6", "210006-r2"))
    assert len(crs._runbook_section_run_unbound(tmp_path)) == 1


def test_a_section_with_no_run_id_is_not_judged(tmp_path):
    docs = Path(tmp_path) / "docs"
    docs.mkdir(parents=True)
    (docs / "CYCLE_RUNBOOK.md").write_text("## 1. 取锁 + 切分支（P0，≤20s）\n\n```bash\ntrue\n```\n")
    assert crs._runbook_section_run_unbound(tmp_path) == []


def test_a_tree_without_a_runbook_is_not_judged(tmp_path):
    assert crs._runbook_section_run_unbound(tmp_path) == []


def test_every_section_is_read(tmp_path):
    for run in ("210007", "210008"):
        _run(tmp_path, run)
    _runbook(tmp_path, ("7.7", "210007"), ("7.8", "210008"))
    assert crs._runbook_section_run_unbound(tmp_path) == []


def test_one_bad_section_among_good_ones_is_reported(tmp_path):
    _run(tmp_path, "210009")
    _run(tmp_path, "210010", ledger=False)
    _runbook(tmp_path, ("7.9", "210009"), ("7.10", "210010"))
    assert len(crs._runbook_section_run_unbound(tmp_path)) == 1


def test_a_heading_with_a_different_shape_is_not_judged(tmp_path):
    docs = Path(tmp_path) / "docs"
    docs.mkdir(parents=True)
    (docs / "CYCLE_RUNBOOK.md").write_text("## 7.590 精度门的十二个用例\n\nprose\n")
    assert crs._runbook_section_run_unbound(tmp_path) == []


def test_two_different_rounds_are_not_duplicates(tmp_path):
    _run(tmp_path, "210011")
    _run(tmp_path, "210012")
    _runbook(tmp_path, ("7.11", "210011"), ("7.12", "210012"))
    assert crs._runbook_section_run_unbound(tmp_path) == []


def test_an_empty_runbook_is_green(tmp_path):
    docs = Path(tmp_path) / "docs"
    docs.mkdir(parents=True)
    (docs / "CYCLE_RUNBOOK.md").write_text("")
    assert crs._runbook_section_run_unbound(tmp_path) == []


def test_a_missing_ledger_directory_is_red_not_raised(tmp_path):
    """A narrated round with no ledger tree at all must be reported, not crash."""
    _runbook(tmp_path, ("7.13", "210013"))
    bad = crs._runbook_section_run_unbound(tmp_path)
    assert len(bad) == 1 and "210013" in bad[0]

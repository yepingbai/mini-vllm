"""The commit a runbook section credits must have touched that round's files.

Measured: 54 sections both name a round and credit a commit, and every one of
those commits touches at least one file its round declares.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _round(root, run, files):
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{run}.json").write_text(json.dumps({"run_id": run, "changed_files": files}))


def _runbook(root, num, run, sha):
    docs = Path(root) / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    (docs / "CYCLE_RUNBOOK.md").write_text(
        f"## {num} Cycle {run} (tooling): a title\n\nprose\n\n**计数。** 施工 `{sha}` 于 01:00:00。\n")


def _show(mapping):
    def show(sha):
        return mapping.get(sha)
    return show


def test_a_credited_commit_that_touched_a_declared_file_is_green(tmp_path):
    _round(tmp_path, "210000", ["scripts/check_release_state.py", "docs/CYCLE_RUNBOOK.md"])
    _runbook(tmp_path, "7.1", "210000", "aaaa1111")
    assert crs._runbook_commit_touch_unbound(tmp_path, show=_show({"aaaa1111": ["scripts/check_release_state.py"]})) == []


def test_a_credited_commit_that_touched_nothing_declared_is_red(tmp_path):
    _round(tmp_path, "210001", ["scripts/check_release_state.py"])
    _runbook(tmp_path, "7.2", "210001", "aaaa2222")
    bad = crs._runbook_commit_touch_unbound(tmp_path, show=_show({"aaaa2222": ["README.md"]}))
    assert len(bad) == 1 and "210001" in bad[0]


def test_an_unreadable_commit_is_red(tmp_path):
    _round(tmp_path, "210002", ["scripts/check_release_state.py"])
    _runbook(tmp_path, "7.3", "210002", "bbbb3333")
    bad = crs._runbook_commit_touch_unbound(tmp_path, show=_show({}))
    assert len(bad) == 1 and "cannot be read" in bad[0]


def test_the_text_names_the_commit(tmp_path):
    _round(tmp_path, "210003", ["a.py"])
    _runbook(tmp_path, "7.4", "210003", "cccc4444")
    bad = crs._runbook_commit_touch_unbound(tmp_path, show=_show({"cccc4444": ["b.py"]}))[0]
    assert "cccc4444" in bad


def test_a_section_without_a_commit_is_not_judged(tmp_path):
    docs = Path(tmp_path) / "docs"
    docs.mkdir(parents=True)
    (docs / "CYCLE_RUNBOOK.md").write_text("## 7.5 Cycle 210004 (tooling): title\n\nprose\n")
    assert crs._runbook_commit_touch_unbound(tmp_path, show=_show({})) == []


def test_a_section_without_a_run_is_not_judged(tmp_path):
    _round(tmp_path, "210005", ["a.py"])
    docs = Path(tmp_path) / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    (docs / "CYCLE_RUNBOOK.md").write_text("## 7.6 取锁 + 切分支\n\n施工 `dddd5555` 于 01:00:00。\n")
    assert crs._runbook_commit_touch_unbound(tmp_path, show=_show({})) == []


def test_a_round_without_a_row_is_not_judged(tmp_path):
    _runbook(tmp_path, "7.7", "210006", "eeee6666")
    assert crs._runbook_commit_touch_unbound(tmp_path, show=_show({})) == []


def test_a_row_declaring_no_files_is_not_judged(tmp_path):
    _round(tmp_path, "210007", [])
    _runbook(tmp_path, "7.8", "210007", "ffff7777")
    assert crs._runbook_commit_touch_unbound(tmp_path, show=_show({})) == []


def test_a_tree_without_a_runbook_is_green(tmp_path):
    _round(tmp_path, "210008", ["a.py"])
    assert crs._runbook_commit_touch_unbound(tmp_path, show=_show({})) == []


def test_every_section_is_read(tmp_path):
    _round(tmp_path, "210009", ["a.py"])
    _round(tmp_path, "210010", ["b.py"])
    docs = Path(tmp_path) / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    (docs / "CYCLE_RUNBOOK.md").write_text(
        "## 7.9 Cycle 210009 (tooling): one\n\n施工 `11110000` 于 01:00:00。\n\n"
        "## 7.10 Cycle 210010 (tooling): two\n\n施工 `22220000` 于 01:10:00。\n")
    assert crs._runbook_commit_touch_unbound(
        tmp_path, show=_show({"11110000": ["a.py"], "22220000": ["b.py"]})) == []


def test_one_bad_section_among_good_ones_is_reported(tmp_path):
    _round(tmp_path, "210011", ["a.py"])
    _round(tmp_path, "210012", ["b.py"])
    docs = Path(tmp_path) / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    (docs / "CYCLE_RUNBOOK.md").write_text(
        "## 7.11 Cycle 210011 (tooling): one\n\n施工 `33330000` 于 01:00:00。\n\n"
        "## 7.12 Cycle 210012 (tooling): two\n\n施工 `44440000` 于 01:10:00。\n")
    bad = crs._runbook_commit_touch_unbound(
        tmp_path, show=_show({"33330000": ["a.py"], "44440000": ["c.py"]}))
    assert len(bad) == 1 and "210012" in bad[0]


def test_a_retry_suffix_is_a_run_id_too(tmp_path):
    _round(tmp_path, "210013-r2", ["a.py"])
    _runbook(tmp_path, "7.13", "210013-r2", "55550000")
    assert len(crs._runbook_commit_touch_unbound(tmp_path, show=_show({"55550000": ["z.py"]}))) == 1


def test_one_touched_file_among_many_is_enough(tmp_path):
    _round(tmp_path, "210014", ["a.py", "b.py", "c.py"])
    _runbook(tmp_path, "7.14", "210014", "66660000")
    assert crs._runbook_commit_touch_unbound(
        tmp_path, show=_show({"66660000": ["c.py", "unrelated.md"]})) == []


def test_an_empty_runbook_is_green(tmp_path):
    docs = Path(tmp_path) / "docs"
    docs.mkdir(parents=True)
    (docs / "CYCLE_RUNBOOK.md").write_text("")
    assert crs._runbook_commit_touch_unbound(tmp_path, show=_show({})) == []


def test_a_credit_before_the_section_break_belongs_to_that_section(tmp_path):
    """A commit credited in an earlier section must not vouch for a later round."""
    _round(tmp_path, "210016", ["a.py"])
    docs = Path(tmp_path) / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    (docs / "CYCLE_RUNBOOK.md").write_text(
        "## 7.15 Cycle 210015 (tooling): one\n\n施工 `77770000` 于 01:00:00。\n\n"
        "## 7.16 Cycle 210016 (tooling): two\n\nprose only\n")
    assert crs._runbook_commit_touch_unbound(tmp_path, show=_show({"77770000": ["a.py"]})) == []

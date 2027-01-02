"""Tests for the runbook section prose arm."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _runbook_section_carries_prose_unbound as arm  # noqa: E402


def _doc(root: Path, text: str) -> None:
    folder = root / "docs"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "CYCLE_RUNBOOK.md").write_text(text, encoding="utf-8")


def test_a_tree_without_a_runbook_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_runbook_with_no_sections_is_silent(tmp_path: Path) -> None:
    _doc(tmp_path, "# 手册\n\n正文。\n")
    assert arm(tmp_path) == []


def test_a_section_with_one_line_is_silent(tmp_path: Path) -> None:
    _doc(tmp_path, "## 7.1 第一节\n\n一行正文。\n")
    assert arm(tmp_path) == []


def test_a_section_with_several_lines_is_silent(tmp_path: Path) -> None:
    _doc(tmp_path, "## 7.1 第一节\n\n一行。\n\n又一行。\n")
    assert arm(tmp_path) == []


def test_an_empty_section_is_one_finding(tmp_path: Path) -> None:
    _doc(tmp_path, "## 7.1 第一节\n\n## 7.2 第二节\n\n正文。\n")
    bad = arm(tmp_path)
    assert len(bad) == 1 and "7.1" in bad[0]


def test_a_trailing_empty_section_is_one_finding(tmp_path: Path) -> None:
    _doc(tmp_path, "## 7.1 第一节\n\n正文。\n\n## 7.2 第二节\n")
    bad = arm(tmp_path)
    assert len(bad) == 1 and "7.2" in bad[0]


def test_blank_lines_do_not_count_as_prose(tmp_path: Path) -> None:
    _doc(tmp_path, "## 7.1 第一节\n\n\n  \n")
    assert len(arm(tmp_path)) == 1


def test_prose_after_a_deeper_heading_counts_for_the_section(tmp_path: Path) -> None:
    _doc(tmp_path, "## 7.1 第一节\n\n### 小节\n\n正文。\n")
    assert arm(tmp_path) == []


def test_a_section_that_carries_no_number_is_ignored(tmp_path: Path) -> None:
    _doc(tmp_path, "## 附录\n\n## 7.1 第一节\n\n正文。\n")
    assert arm(tmp_path) == []


def test_two_empty_sections_are_two_findings(tmp_path: Path) -> None:
    _doc(tmp_path, "## 7.1 甲\n\n## 7.2 乙\n\n## 7.3 丙\n\n正文。\n")
    assert len(arm(tmp_path)) == 2


def test_the_heading_is_quoted_in_the_finding(tmp_path: Path) -> None:
    _doc(tmp_path, "## 7.9 空节\n")
    assert "7.9" in arm(tmp_path)[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_runbook_section_carries_prose_unbound(root)" in text
    assert "bad_runbook_section_carries_prose" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a runbook section is opened with no prose under it" in text


def test_the_archive_holds_more_than_a_hundred_sections() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "docs" / "CYCLE_RUNBOOK.md").read_text(encoding="utf-8")
    assert text.count("\n## 7.") > 100

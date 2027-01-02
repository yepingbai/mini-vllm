"""Tests for the runbook heading arm."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _runbook_headings_are_distinct_and_in_order_unbound as arm,
)


def _write(root: Path, body: str) -> None:
    d = root / "docs"
    d.mkdir(parents=True, exist_ok=True)
    (d / "CYCLE_RUNBOOK.md").write_text(body, encoding="utf-8")


def test_no_runbook_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_rising_headings_are_silent(tmp_path: Path) -> None:
    _write(tmp_path, "# runbook\n\n## 7.1 first\n\nbody\n\n## 7.2 second\n")
    assert arm(tmp_path) == []


def test_a_gap_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "## 7.1 a\n\n## 7.4 b\n")
    assert arm(tmp_path) == []


def test_a_duplicate_number_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "## 7.1 a\n\n## 7.2 b\n\n## 7.2 c\n")
    rows = arm(tmp_path)
    assert len(rows) == 2
    assert "two sections 7.2" in rows[0]


def test_a_heading_that_does_not_rise_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "## 7.5 a\n\n## 7.3 b\n")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "does not rise" in rows[0]


def test_a_repeated_number_below_is_out_of_order_too(tmp_path: Path) -> None:
    _write(tmp_path, "## 7.2 a\n\n## 7.1 b\n")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "7.1" in rows[0]


def test_deeper_headings_are_not_sections(tmp_path: Path) -> None:
    _write(tmp_path, "## 7.1 a\n\n### 7.9 detail\n\n## 7.2 b\n")
    assert arm(tmp_path) == []


def test_a_heading_in_the_middle_of_prose_is_still_a_heading(tmp_path: Path) -> None:
    _write(tmp_path, "prose\n## 7.7 a\nmore prose\n## 7.8 b\n")
    assert arm(tmp_path) == []


def test_a_heading_without_a_number_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, "## 7. a\n\n## 7.1 b\n")
    assert arm(tmp_path) == []


def test_a_quote_of_a_heading_is_not_a_heading(tmp_path: Path) -> None:
    _write(tmp_path, "## 7.1 a\n\n> ## 7.1 quoted\n\n## 7.2 b\n")
    assert arm(tmp_path) == []


def test_a_four_digit_number_is_read_whole(tmp_path: Path) -> None:
    _write(tmp_path, "## 7.741 a\n\n## 7.742 b\n")
    assert arm(tmp_path) == []


def test_crlf_line_endings_are_tolerated(tmp_path: Path) -> None:
    _write(tmp_path, "## 7.1 a\r\n\r\n## 7.2 b\r\n")
    assert arm(tmp_path) == []


def test_an_empty_file_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "")
    assert arm(tmp_path) == []


def test_the_ledger_and_gate_archives_are_not_confused_for_the_runbook(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    (tmp_path / "benchmarks" / "ledger" / "## 7.1.md").write_text("## 7.1 x\n", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_runbook_headings_are_distinct_and_in_order_unbound(root)" in text
    assert "bad_runbook_headings_are_distinct_and_in_order" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "the runbook numbers a section twice or out of order" in text

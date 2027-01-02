"""Tests for the runbook heading-sequence arm of check_release_state."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _runbook_heading_sequence_unbound as arm  # noqa: E402


def _runbook(tmp_path: Path, body: str) -> Path:
    docs = tmp_path / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    path = docs / "CYCLE_RUNBOOK.md"
    path.write_text(body, encoding="utf-8")
    return path


def test_missing_runbook_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_runbook_without_numbered_headings_is_silent(tmp_path: Path) -> None:
    _runbook(tmp_path, "# Runbook\n\n## Cycle one (tooling): prose\n")
    assert arm(tmp_path) == []


def test_single_heading_is_fine(tmp_path: Path) -> None:
    _runbook(tmp_path, "## 7.629 Cycle 101637 (tooling): one\n")
    assert arm(tmp_path) == []


def test_ascending_headings_are_fine(tmp_path: Path) -> None:
    _runbook(
        tmp_path,
        "## 7.627 Cycle 094114 (tooling): a\n\n## 7.628 Cycle 095842 (tooling): b\n",
    )
    assert arm(tmp_path) == []


def test_a_gap_in_the_numbering_is_not_a_contradiction(tmp_path: Path) -> None:
    _runbook(tmp_path, "## 7.524 a\n\n## 7.527 b\n")
    assert arm(tmp_path) == []


def test_repeated_number_is_reported(tmp_path: Path) -> None:
    _runbook(tmp_path, "## 7.600 a\n\n## 7.600 b\n")
    bad = arm(tmp_path)
    assert bad[0] == "7.600 heads more than one section"


def test_repeated_number_also_reports_the_step_back(tmp_path: Path) -> None:
    _runbook(tmp_path, "## 7.600 a\n\n## 7.600 b\n")
    bad = arm(tmp_path)
    assert len(bad) == 2
    assert bad[1] == "7.600 comes after 7.600, so the numbering goes backwards"


def test_backwards_number_is_reported(tmp_path: Path) -> None:
    _runbook(tmp_path, "## 7.610 a\n\n## 7.605 b\n")
    assert arm(tmp_path) == [
        "7.605 comes after 7.610, so the numbering goes backwards"
    ]


def test_three_sections_of_one_number_report_two_duplicates(tmp_path: Path) -> None:
    _runbook(tmp_path, "## 7.700 a\n\n## 7.701 b\n\n## 7.700 c\n\n## 7.700 d\n")
    bad = arm(tmp_path)
    assert bad.count("7.700 heads more than one section") == 2


def test_heading_that_is_not_a_third_level_heading_is_ignored(tmp_path: Path) -> None:
    _runbook(tmp_path, "### 7.610 a\n\n## 7.611 b\n")
    assert arm(tmp_path) == []


def test_heading_number_must_be_three_digits(tmp_path: Path) -> None:
    _runbook(tmp_path, "## 7.61 a\n\n## 7.62 b\n")
    assert arm(tmp_path) == []


def test_heading_must_start_the_line(tmp_path: Path) -> None:
    _runbook(tmp_path, "text ## 7.610 a\n\n## 7.611 b\n")
    assert arm(tmp_path) == []


def test_heading_without_space_is_not_a_heading(tmp_path: Path) -> None:
    _runbook(tmp_path, "##7.610 a\n\n## 7.611 b\n")
    assert arm(tmp_path) == []


def test_four_digit_heading_number_is_not_matched(tmp_path: Path) -> None:
    _runbook(tmp_path, "## 7.6100 a\n\n## 7.611 b\n")
    assert arm(tmp_path) == []


def test_the_real_runbook_numbers_its_sections_in_order() -> None:
    root = Path(__file__).resolve().parents[1]
    assert arm(root) == []

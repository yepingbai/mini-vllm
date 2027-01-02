"""Tests for the runbook-numbering-is-append-only arm."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _runbook_numbering_is_append_only_unbound as arm,
)


def _write(root: Path, body: str) -> None:
    docs = root / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    (docs / "CYCLE_RUNBOOK.md").write_text(body, encoding="utf-8")


def test_a_tree_without_a_runbook_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_empty_runbook_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "")
    assert arm(tmp_path) == []


def test_two_sections_in_order_are_silent(tmp_path: Path) -> None:
    _write(tmp_path, "## 7.1 one\n\n## 7.2 two\n")
    assert arm(tmp_path) == []


def test_a_skip_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "## 7.1 one\n\n## 7.4 four\n")
    assert arm(tmp_path) == []


def test_a_repeat_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "## 7.1 one\n\n## 7.1 again\n")
    bad = arm(tmp_path)
    assert any("numbers 2 sections 7.1" in line for line in bad)


def test_a_backwards_step_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "## 7.2 two\n\n## 7.1 one\n")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "runs 7.1 after 7.2" in bad[0]
    assert "not only appended to" in bad[0]


def test_an_equal_step_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "## 7.2 two\n\n## 7.2 two again\n")
    bad = arm(tmp_path)
    assert any("not only appended to" in line for line in bad)


def test_a_late_insertion_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "## 7.1 one\n\n## 7.3 three\n\n## 7.2 two\n\n## 7.4 four\n")
    bad = arm(tmp_path)
    assert any("runs 7.2 after 7.3" in line for line in bad)


def test_unnumbered_headings_are_not_judged(tmp_path: Path) -> None:
    _write(tmp_path, "# 第 7 章\n\n## 7.1 one\n\n## 附录\n\n## 7.2 two\n")
    assert arm(tmp_path) == []


def test_a_number_outside_the_chapter_is_not_judged(tmp_path: Path) -> None:
    _write(tmp_path, "## 7.1 one\n\n## 6.9 old\n\n## 7.2 two\n")
    assert arm(tmp_path) == []


def test_a_deep_heading_is_not_judged(tmp_path: Path) -> None:
    _write(tmp_path, "## 7.1 one\n\n### 7.0 nested\n\n## 7.2 two\n")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_runbook_numbering_is_append_only_unbound(root)" in text
    assert "bad_runbook_numbering_is_append_only" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "the runbook's numbering was rewritten rather than appended" in text

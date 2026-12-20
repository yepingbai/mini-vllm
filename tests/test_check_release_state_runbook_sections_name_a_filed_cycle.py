"""Tests for the runbook-section cycle arm."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _runbook_sections_name_a_filed_cycle_unbound as arm  # noqa: E402


def _write(root: Path, text: str, rows=("010101",)) -> None:
    doc = root / "docs"
    doc.mkdir(parents=True, exist_ok=True)
    (doc / "CYCLE_RUNBOOK.md").write_text(text, encoding="utf-8")
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    for run_id in rows:
        (ledger / f"{run_id}.json").write_text("{}\n", encoding="utf-8")


def test_no_runbook_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_section_with_its_row_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "## 7.001 第 010101 轮：一轮\n")
    assert arm(tmp_path) == []


def test_a_section_without_its_row_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "## 7.001 第 010102 轮：一轮\n")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010102" in rows[0]


def test_each_unfiled_section_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "## 7.001 第 010102 轮：a\n## 7.002 第 010103 轮：b\n", rows=())
    assert len(arm(tmp_path)) == 2


def test_a_repeated_cycle_is_read_once(tmp_path: Path) -> None:
    _write(tmp_path, "## 7.001 第 010102 轮：a\n## 7.002 第 010102 轮：b\n", rows=())
    assert len(arm(tmp_path)) == 1


def test_a_heading_without_a_cycle_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, "## 7.001 旧的一轮\n## 7.002 小结\n", rows=())
    assert arm(tmp_path) == []


def test_a_prose_mention_is_not_a_section(tmp_path: Path) -> None:
    _write(tmp_path, "正文里提到第 010102 轮，但这不是小节标题。\n", rows=())
    assert arm(tmp_path) == []


def test_a_nested_heading_is_not_a_section(tmp_path: Path) -> None:
    _write(tmp_path, "### 7.001.1 第 010102 轮：子节\n", rows=())
    assert arm(tmp_path) == []


def test_an_id_in_a_longer_number_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, "## 7.001 第 0101011 轮：一轮\n", rows=())
    assert arm(tmp_path) == []


def test_a_section_naming_a_dated_cycle_is_read(tmp_path: Path) -> None:
    _write(tmp_path, "## 7.003 第 202601 轮：跨年\n", rows=("202601",))
    assert arm(tmp_path) == []


def test_an_empty_runbook_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "", rows=())
    assert arm(tmp_path) == []


def test_a_missing_ledger_directory_is_silent(tmp_path: Path) -> None:
    doc = tmp_path / "docs"
    doc.mkdir(parents=True)
    (doc / "CYCLE_RUNBOOK.md").write_text("## 7.001 第 010101 轮：一轮\n", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_runbook_sections_name_a_filed_cycle_unbound(root)" in text
    assert "bad_runbook_sections_name_a_filed_cycle" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a runbook section names a cycle with no ledger row" in text

"""Tests for the runbook slice size arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _runbook_section_names_the_suite_it_measured_unbound as arm  # noqa: E402


def _runbook(root: Path, body: str) -> None:
    folder = root / "docs"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "CYCLE_RUNBOOK.md").write_text(body, encoding="utf-8")


def _record(root: Path, run: str, payload) -> None:
    folder = root / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "pytest.json").write_text(json.dumps(payload), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_runbook_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "111432", {"files": 275})
    assert arm(tmp_path) == []


def test_an_archive_without_a_gates_directory_is_silent(tmp_path: Path) -> None:
    _runbook(tmp_path, "## 7.960 第 111432 轮\n切片 275 个文件\n")
    assert arm(tmp_path) == []


def test_a_section_without_a_slice_size_is_ignored(tmp_path: Path) -> None:
    _runbook(tmp_path, "## 7.960 第 111432 轮\n全量切片实测通过\n")
    _record(tmp_path, "111432", {"files": 275})
    assert arm(tmp_path) == []


def test_a_section_without_a_round_is_ignored(tmp_path: Path) -> None:
    _runbook(tmp_path, "## 7.960 本轮\n切片 275 个文件\n")
    _record(tmp_path, "111432", {"files": 274})
    assert arm(tmp_path) == []


def test_a_round_without_a_record_is_ignored(tmp_path: Path) -> None:
    _runbook(tmp_path, "## 7.960 第 111432 轮\n切片 275 个文件\n")
    assert arm(tmp_path) == []


def test_a_matching_slice_size_is_silent(tmp_path: Path) -> None:
    _runbook(tmp_path, "## 7.960 第 111432 轮\n切片 275 个文件\n")
    _record(tmp_path, "111432", {"files": 275})
    assert arm(tmp_path) == []


def test_a_retry_section_reads_its_base_round(tmp_path: Path) -> None:
    _runbook(tmp_path, "## 7.960 第 012003-r2 轮\n切片 275 个文件\n")
    _record(tmp_path, "012003", {"files": 275})
    assert arm(tmp_path) == []


def test_a_disagreeing_slice_size_is_reported(tmp_path: Path) -> None:
    _runbook(tmp_path, "## 7.960 第 111432 轮\n切片 274 个文件\n")
    _record(tmp_path, "111432", {"files": 275})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "7.960" in bad[0] and "275" in bad[0]


def test_a_record_without_a_file_count_is_ignored(tmp_path: Path) -> None:
    _runbook(tmp_path, "## 7.960 第 111432 轮\n切片 275 个文件\n")
    _record(tmp_path, "111432", {"passed": 4323})
    assert arm(tmp_path) == []


def test_a_boolean_file_count_is_not_a_count(tmp_path: Path) -> None:
    _runbook(tmp_path, "## 7.960 第 111432 轮\n切片 275 个文件\n")
    _record(tmp_path, "111432", {"files": True})
    assert arm(tmp_path) == []


def test_a_record_that_will_not_parse_is_ignored(tmp_path: Path) -> None:
    _runbook(tmp_path, "## 7.960 第 111432 轮\n切片 275 个文件\n")
    folder = tmp_path / "benchmarks" / "results" / "gates" / "111432"
    folder.mkdir(parents=True)
    (folder / "pytest.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_one_disagreeing_section_among_good_ones_is_one_finding(tmp_path: Path) -> None:
    _runbook(tmp_path, "## 7.959 第 110048 轮\n切片 274 个文件\n\n"
                       "## 7.960 第 111432 轮\n切片 270 个文件\n")
    _record(tmp_path, "110048", {"files": 274})
    _record(tmp_path, "111432", {"files": 275})
    assert len(arm(tmp_path)) == 1


def test_a_slice_size_in_a_later_section_is_read_on_its_own(tmp_path: Path) -> None:
    _runbook(tmp_path, "## 7.959 第 110048 轮\n切片 273 个文件\n\n"
                       "## 7.960 第 111432 轮\n切片 275 个文件\n")
    _record(tmp_path, "110048", {"files": 274})
    _record(tmp_path, "111432", {"files": 275})
    assert len(arm(tmp_path)) == 1


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_runbook_section_names_the_suite_it_measured_unbound(root)" in text
    assert "bad_runbook_section_names_the_suite_it_measured" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a runbook section states a slice size its run did not measure" in text

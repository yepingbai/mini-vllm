"""Tests for the gate receipt changed_files uniqueness arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _artifact_changed_files_are_unique_unbound as arm  # noqa: E402


def _receipt(root: Path, run: str, payload, name: str = "no_gate.json") -> None:
    folder = root / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(json.dumps(payload), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_gates_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_receipt_without_changed_files_is_ignored(tmp_path: Path) -> None:
    _receipt(tmp_path, "131606", {"decision": "rejected"})
    assert arm(tmp_path) == []


def test_an_empty_list_is_ignored(tmp_path: Path) -> None:
    _receipt(tmp_path, "131606", {"changed_files": []})
    assert arm(tmp_path) == []


def test_a_distinct_pair_is_silent(tmp_path: Path) -> None:
    _receipt(tmp_path, "131606", {"changed_files": ["scripts/a.py", "tests/test_a.py"]})
    assert arm(tmp_path) == []


def test_a_repeated_file_in_the_tooling_receipt_is_one_finding(tmp_path: Path) -> None:
    _receipt(tmp_path, "131606", {"changed_files": ["scripts/a.py", "scripts/a.py"]})
    bad = arm(tmp_path)
    assert len(bad) == 1 and "no_gate.json" in bad[0]


def test_a_repeated_file_in_the_gate_receipt_is_one_finding(tmp_path: Path) -> None:
    _receipt(tmp_path, "131606", {"changed_files": ["mini_vllm/a.py", "mini_vllm/a.py"]},
             name="gate.json")
    bad = arm(tmp_path)
    assert len(bad) == 1 and "gate.json" in bad[0]


def test_both_receipts_are_read(tmp_path: Path) -> None:
    _receipt(tmp_path, "131606", {"changed_files": ["scripts/a.py", "scripts/a.py"]})
    _receipt(tmp_path, "131606", {"changed_files": ["mini_vllm/a.py", "mini_vllm/a.py"]},
             name="gate.json")
    assert len(arm(tmp_path)) == 2


def test_a_triple_repeat_names_the_path_once(tmp_path: Path) -> None:
    _receipt(tmp_path, "131606", {"changed_files": ["scripts/a.py"] * 3})
    bad = arm(tmp_path)
    assert len(bad) == 1 and bad[0].count("scripts/a.py") == 1


def test_entries_that_are_not_strings_are_not_counted(tmp_path: Path) -> None:
    _receipt(tmp_path, "131606", {"changed_files": ["scripts/a.py", 3, None]})
    assert arm(tmp_path) == []


def test_a_blank_entry_does_not_repeat_a_path(tmp_path: Path) -> None:
    _receipt(tmp_path, "131606", {"changed_files": ["  ", "scripts/a.py", "  "]})
    assert arm(tmp_path) == []


def test_one_contradiction_among_agreeing_receipts_is_one_finding(tmp_path: Path) -> None:
    _receipt(tmp_path, "131606", {"changed_files": ["scripts/a.py"]})
    _receipt(tmp_path, "131607", {"changed_files": ["scripts/b.py", "scripts/b.py"]})
    _receipt(tmp_path, "131608", {"changed_files": ["scripts/c.py"]})
    assert len(arm(tmp_path)) == 1


def test_a_list_shaped_document_is_refused_by_the_reader(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "131606"
    folder.mkdir(parents=True)
    (folder / "no_gate.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_another_receipt_kind_is_not_read(tmp_path: Path) -> None:
    _receipt(tmp_path, "131606", {"changed_files": ["scripts/a.py", "scripts/a.py"]},
             name="comparison.json")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_artifact_changed_files_are_unique_unbound(root)" in text
    assert "bad_artifact_changed_files_are_unique" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a gate receipt lists the same changed file more than once" in text

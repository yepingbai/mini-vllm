"""Tests for the receipt failure_reasons uniqueness arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _receipt_failure_reasons_are_unique_unbound as arm  # noqa: E402


def _receipt(root: Path, run: str, payload, name: str = "no_gate.json") -> None:
    folder = root / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(json.dumps(payload), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_gates_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_receipt_without_the_field_is_ignored(tmp_path: Path) -> None:
    _receipt(tmp_path, "133017", {"decision": "rejected"})
    assert arm(tmp_path) == []


def test_an_empty_list_is_ignored(tmp_path: Path) -> None:
    _receipt(tmp_path, "133017", {"failure_reasons": []})
    assert arm(tmp_path) == []


def test_one_reason_is_silent(tmp_path: Path) -> None:
    _receipt(tmp_path, "133017", {"failure_reasons": ["no_perf_claim"]})
    assert arm(tmp_path) == []


def test_two_distinct_reasons_are_silent(tmp_path: Path) -> None:
    _receipt(tmp_path, "133017", {"failure_reasons": ["accuracy_mismatch", "perf_index_below_bar"]})
    assert arm(tmp_path) == []


def test_a_repeated_reason_is_one_finding(tmp_path: Path) -> None:
    _receipt(tmp_path, "133017", {"failure_reasons": ["no_perf_claim", "no_perf_claim"]})
    bad = arm(tmp_path)
    assert len(bad) == 1 and "no_perf_claim" in bad[0]


def test_a_repeat_in_the_gate_receipt_is_one_finding(tmp_path: Path) -> None:
    _receipt(tmp_path, "133017", {"failure_reasons": ["accuracy_mismatch", "accuracy_mismatch"]},
             name="gate.json")
    bad = arm(tmp_path)
    assert len(bad) == 1 and "gate.json" in bad[0]


def test_both_receipts_are_read(tmp_path: Path) -> None:
    _receipt(tmp_path, "133017", {"failure_reasons": ["a", "a"]})
    _receipt(tmp_path, "133017", {"failure_reasons": ["b", "b"]}, name="gate.json")
    assert len(arm(tmp_path)) == 2


def test_a_triple_repeat_names_the_reason_once(tmp_path: Path) -> None:
    _receipt(tmp_path, "133017", {"failure_reasons": ["no_perf_claim"] * 3})
    bad = arm(tmp_path)
    assert len(bad) == 1 and bad[0].count("no_perf_claim") == 1


def test_entries_that_are_not_strings_are_not_counted(tmp_path: Path) -> None:
    _receipt(tmp_path, "133017", {"failure_reasons": ["a", 3, None]})
    assert arm(tmp_path) == []


def test_a_blank_entry_does_not_repeat_a_reason(tmp_path: Path) -> None:
    _receipt(tmp_path, "133017", {"failure_reasons": ["  ", "a", "  "]})
    assert arm(tmp_path) == []


def test_one_contradiction_among_agreeing_receipts_is_one_finding(tmp_path: Path) -> None:
    _receipt(tmp_path, "133017", {"failure_reasons": ["a"]})
    _receipt(tmp_path, "133018", {"failure_reasons": ["b", "b"]})
    _receipt(tmp_path, "133019", {"failure_reasons": ["c", "d"]})
    assert len(arm(tmp_path)) == 1


def test_a_list_shaped_document_is_refused_by_the_reader(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "133017"
    folder.mkdir(parents=True)
    (folder / "no_gate.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_receipt_failure_reasons_are_unique_unbound(root)" in text
    assert "bad_receipt_failure_reasons_are_unique" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a gate receipt states the same failure reason more than once" in text

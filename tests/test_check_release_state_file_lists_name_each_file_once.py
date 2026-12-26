"""Tests for the file-lists-name-each-file-once arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _file_lists_name_each_file_once_unbound as arm  # noqa: E402


def _gate(root: Path, run: str) -> Path:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    return gate


def _row(root: Path, run: str, files) -> None:
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{run}.json").write_text(
        json.dumps({"run_id": run, "changed_files": files}), encoding="utf-8"
    )


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_row_listing_each_file_once_is_silent(tmp_path: Path) -> None:
    _row(tmp_path, "202833", ["scripts/check_release_state.py", "docs/CYCLE_RUNBOOK.md"])
    assert arm(tmp_path) == []


def test_a_row_listing_one_file_twice_is_one_finding(tmp_path: Path) -> None:
    _row(tmp_path, "202833", ["scripts/check_release_state.py", "scripts/check_release_state.py"])
    found = arm(tmp_path)
    assert len(found) == 1
    assert "202833" in found[0]
    assert "scripts/check_release_state.py" in found[0]


def test_three_copies_are_still_one_finding(tmp_path: Path) -> None:
    _row(tmp_path, "202833", ["a.py", "a.py", "a.py"])
    assert len(arm(tmp_path)) == 1


def test_two_distinct_repeats_are_two_findings(tmp_path: Path) -> None:
    _row(tmp_path, "202833", ["a.py", "b.py", "a.py", "b.py"])
    assert len(arm(tmp_path)) == 2


def test_a_verdict_listing_one_file_twice_is_one_finding(tmp_path: Path) -> None:
    gate = _gate(tmp_path, "202833")
    (gate / "no_gate.json").write_text(
        json.dumps({"changed_files": ["a.py", "a.py"]}), encoding="utf-8"
    )
    found = arm(tmp_path)
    assert len(found) == 1
    assert "no_gate.json" in found[0]


def test_a_gate_verdict_is_read_too(tmp_path: Path) -> None:
    gate = _gate(tmp_path, "202833")
    (gate / "gate.json").write_text(
        json.dumps({"changed_files": ["a.py", "a.py"]}), encoding="utf-8"
    )
    assert len(arm(tmp_path)) == 1


def test_an_approval_listing_one_file_twice_is_one_finding(tmp_path: Path) -> None:
    gate = _gate(tmp_path, "202833")
    (gate / "proposals_decision.json").write_text(
        json.dumps({"approved": {"landed": {"files": ["a.py", "a.py"]}}}),
        encoding="utf-8",
    )
    found = arm(tmp_path)
    assert len(found) == 1
    assert "approved.landed.files" in found[0]


def test_a_proposal_listing_one_file_twice_is_one_finding(tmp_path: Path) -> None:
    gate = _gate(tmp_path, "202833")
    (gate / "proposals.json").write_text(
        json.dumps({"proposals": [{"id": "202833-p1", "files": ["a.py", "a.py"]}]}),
        encoding="utf-8",
    )
    found = arm(tmp_path)
    assert len(found) == 1
    assert "202833-p1" in found[0]


def test_a_grandfathered_approval_is_not_judged(tmp_path: Path) -> None:
    gate = _gate(tmp_path, "194332")
    (gate / "proposals_decision.json").write_text(
        json.dumps({"approved": {"landed": {"files": ["a.py", "a.py"]}}}),
        encoding="utf-8",
    )
    assert arm(tmp_path) == []


def test_a_missing_list_is_silence(tmp_path: Path) -> None:
    gate = _gate(tmp_path, "202833")
    (gate / "no_gate.json").write_text('{"run_id": "202833"}', encoding="utf-8")
    (gate / "proposals.json").write_text('{"proposals": [{"id": "x"}]}', encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_non_list_value_is_silence(tmp_path: Path) -> None:
    gate = _gate(tmp_path, "202833")
    (gate / "no_gate.json").write_text('{"changed_files": "a.py"}', encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_non_string_entry_is_not_a_path(tmp_path: Path) -> None:
    _row(tmp_path, "202833", [1, 1, {"a": 1}, {"a": 1}])
    assert arm(tmp_path) == []


def test_one_finding_beside_clean_records_is_one(tmp_path: Path) -> None:
    _row(tmp_path, "202833", ["a.py"])
    _row(tmp_path, "202900", ["b.py", "b.py"])
    gate = _gate(tmp_path, "202901")
    (gate / "no_gate.json").write_text(
        json.dumps({"changed_files": ["c.py"]}), encoding="utf-8"
    )
    assert len(arm(tmp_path)) == 1


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_file_lists_name_each_file_once_unbound(root)" in text
    assert "bad_file_lists_name_each_file_once" in text
    assert arm(root) == []


def test_the_armed_entry_and_grandfather_set_are_the_measured_shape() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a file list names the same file twice" in text
    assert 'DUPLICATE_FILE_LIST_GRANDFATHERED = frozenset({"194332"})' in text

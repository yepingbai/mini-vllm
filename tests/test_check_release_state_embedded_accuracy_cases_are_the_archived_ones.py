"""Tests for the embedded accuracy cases arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_embedded_accuracy_cases_are_the_archived_ones_unbound as arm,
)

CASES = [
    {"id": "acc-01", "prompt": "The capital", "expected_token_ids": [1, 2], "actual_token_ids": [1, 2]},
    {"id": "acc-02", "prompt": "2 + 2 =", "expected_token_ids": [3, 4], "actual_token_ids": [3, 4]},
]


def _write(
    root: Path,
    embedded: object = None,
    archived: object = None,
    name: str = "010101",
    comparison: bool = True,
    sibling: bool = True,
) -> None:
    gate = root / "benchmarks" / "results" / "gates" / name
    gate.mkdir(parents=True, exist_ok=True)
    if comparison:
        block = {"passed": True}
        if embedded is not None:
            block["cases"] = embedded
        (gate / "comparison.json").write_text(
            json.dumps({"run_id": name, "accuracy": block}), encoding="utf-8"
        )
    if sibling:
        doc = {"mode": "exact"}
        if archived is not None:
            doc["cases"] = archived
        (gate / "accuracy.json").write_text(json.dumps(doc), encoding="utf-8")


def test_no_gates_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_equal_case_lists_are_silent(tmp_path: Path) -> None:
    _write(tmp_path, embedded=CASES, archived=CASES)
    assert arm(tmp_path) == []


def test_a_rewritten_expected_list_is_reported(tmp_path: Path) -> None:
    archived = json.loads(json.dumps(CASES))
    archived[0]["expected_token_ids"] = [1, 9]
    _write(tmp_path, embedded=CASES, archived=archived)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010101" in rows[0]
    assert "expected_token_ids" in rows[0]


def test_a_rewritten_actual_list_is_reported(tmp_path: Path) -> None:
    archived = json.loads(json.dumps(CASES))
    archived[1]["actual_token_ids"] = [3, 9]
    _write(tmp_path, embedded=CASES, archived=archived)
    assert len(arm(tmp_path)) == 1


def test_a_dropped_case_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, embedded=CASES[:1], archived=CASES)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "embeds 1" in rows[0]


def test_an_extra_case_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, embedded=CASES + [{"id": "acc-03"}], archived=CASES)
    assert len(arm(tmp_path)) == 1


def test_a_different_prompt_is_reported(tmp_path: Path) -> None:
    archived = json.loads(json.dumps(CASES))
    archived[0]["prompt"] = "The capital of Italy is"
    _write(tmp_path, embedded=CASES, archived=archived)
    assert len(arm(tmp_path)) == 1


def test_a_gate_without_an_embedded_list_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, embedded=None, archived=CASES)
    assert arm(tmp_path) == []


def test_a_gate_without_a_comparison_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, embedded=CASES, archived=CASES, comparison=False, sibling=True)
    assert arm(tmp_path) == []


def test_a_run_without_an_archived_artifact_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, embedded=CASES, archived=CASES, sibling=False)
    assert arm(tmp_path) == []


def test_an_archived_artifact_without_cases_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, embedded=CASES, archived=[])
    assert arm(tmp_path) == []


def test_an_empty_embedded_list_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, embedded=[], archived=CASES)
    assert arm(tmp_path) == []


def test_a_comparison_that_is_not_json_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, embedded=CASES, archived=CASES)
    gate = tmp_path / "benchmarks" / "results" / "gates" / "010101"
    (gate / "comparison.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_archived_artifact_that_is_not_json_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, embedded=CASES, archived=CASES)
    gate = tmp_path / "benchmarks" / "results" / "gates" / "010101"
    (gate / "accuracy.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_gate_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path, embedded=CASES, archived=CASES, name="010101")
    bad = json.loads(json.dumps(CASES))
    bad[0]["prompt"] = "other"
    _write(tmp_path, embedded=CASES, archived=bad, name="010102")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010102" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_embedded_accuracy_cases_are_the_archived_ones_unbound(root)" in text
    assert "bad_gate_embedded_accuracy_cases_are_the_archived_ones" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a gate embeds accuracy cases its own run did not archive" in text

"""Tests for the accuracy cases vs golden set arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_accuracy_cases_are_the_golden_sets_own_unbound as arm,
)

GOLDEN = {
    "accuracy_cases": [
        {"id": "acc-01", "prompt": "The capital", "present": False, "expected_token_ids": [1, 2]},
        {"id": "acc-02", "prompt": "2 + 2 =", "expected_token_ids": [3, 4]},
    ]
}


def _case(cid: str, prompt: str, expected: list[int]) -> dict:
    return {"id": cid, "prompt": prompt, "expected_token_ids": expected}


def _clean() -> list[dict]:
    return [_case("acc-01", "The capital", [1, 2]), _case("acc-02", "2 + 2 =", [3, 4])]


def _write(
    root: Path,
    cases: object,
    name: str = "010101",
    golden: object = None,
    golden_file: bool = True,
) -> None:
    gate = root / "benchmarks" / "results" / "gates" / name
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "accuracy.json").write_text(
        json.dumps({"mode": "exact", "cases": cases}), encoding="utf-8"
    )
    if golden_file:
        g = root / "benchmarks" / "golden"
        g.mkdir(parents=True, exist_ok=True)
        (g / "golden.json").write_text(
            json.dumps(GOLDEN if golden is None else golden), encoding="utf-8"
        )


def test_no_artifacts_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_the_golden_sets_own_cases_are_silent(tmp_path: Path) -> None:
    _write(tmp_path, _clean())
    assert arm(tmp_path) == []


def test_an_expected_list_that_was_rewritten_is_reported(tmp_path: Path) -> None:
    cases = _clean()
    cases[0]["expected_token_ids"] = [1, 9]
    _write(tmp_path, cases)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "acc-01" in rows[0]
    assert "expected_token_ids" in rows[0]


def test_a_prompt_that_was_rewritten_is_reported(tmp_path: Path) -> None:
    cases = _clean()
    cases[1]["prompt"] = "2 + 3 ="
    _write(tmp_path, cases)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "prompt" in rows[0]


def test_a_case_the_golden_set_does_not_hold_is_out_of_scope(tmp_path: Path) -> None:
    cases = _clean() + [_case("acc-99", "extra", [7])]
    _write(tmp_path, cases)
    assert arm(tmp_path) == []


def test_a_case_without_an_id_is_out_of_scope(tmp_path: Path) -> None:
    cases = _clean() + [{"prompt": "orphan", "expected_token_ids": [7]}]
    _write(tmp_path, cases)
    assert arm(tmp_path) == []


def test_a_case_that_is_not_a_mapping_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [_case("acc-01", "The capital", [1, 2]), 7])
    assert arm(tmp_path) == []


def test_an_artifact_without_cases_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [])
    assert arm(tmp_path) == []


def test_a_field_the_golden_set_does_not_state_is_skipped(tmp_path: Path) -> None:
    cases = _clean()
    cases[0]["present"] = True
    _write(tmp_path, cases)
    assert arm(tmp_path) == []


def test_a_missing_expected_list_is_reported(tmp_path: Path) -> None:
    cases = _clean()
    del cases[1]["expected_token_ids"]
    _write(tmp_path, cases)
    assert len(arm(tmp_path)) == 1


def test_no_golden_file_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, _clean(), golden_file=False)
    assert arm(tmp_path) == []


def test_a_golden_file_without_cases_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, _clean(), golden={"accuracy_cases": []})
    assert arm(tmp_path) == []


def test_a_golden_file_that_is_not_json_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, _clean())
    (tmp_path / "benchmarks" / "golden" / "golden.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_artifact_that_is_not_json_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, _clean())
    gate = tmp_path / "benchmarks" / "results" / "gates" / "010101"
    (gate / "accuracy.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_artifact_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path, _clean(), name="010101")
    bad = _clean()
    bad[0]["expected_token_ids"] = [0, 0]
    _write(tmp_path, bad, name="010102")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010102" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_accuracy_cases_are_the_golden_sets_own_unbound(root)" in text
    assert "bad_gate_accuracy_cases_are_the_golden_sets_own" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "an accuracy artifact scores cases the golden set does not hold" in text

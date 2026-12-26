"""Tests for the gate verdict / failure reason agreement arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _gate_verdict_reason_unbound as arm  # noqa: E402


def _gate(root: Path, run: str, document) -> Path:
    gates = root / "benchmarks" / "results" / "gates" / run
    gates.mkdir(parents=True, exist_ok=True)
    (gates / "comparison.json").write_text(json.dumps(document), encoding="utf-8")
    return root


def _verdict(root: Path, run: str, passed, reasons=...) -> Path:
    document = {"run_id": run, "passed": passed}
    if reasons is ...:
        document["failure_reasons"] = [] if passed else ["perf_index 0.98"]
    else:
        document["failure_reasons"] = reasons
    return _gate(root, run, document)


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_passing_gate_with_no_reasons_is_silent(tmp_path: Path) -> None:
    _verdict(tmp_path, "033005", True)
    assert arm(tmp_path) == []


def test_a_failing_gate_with_a_reason_is_silent(tmp_path: Path) -> None:
    _verdict(tmp_path, "141346", False)
    assert arm(tmp_path) == []


def test_a_passing_gate_that_lists_a_reason_is_reported(tmp_path: Path) -> None:
    _verdict(tmp_path, "120804", True, ["perf_index is NaN"])
    problems = arm(tmp_path)
    assert len(problems) == 1
    assert "gates/120804/comparison.json" in problems[0]
    assert "states passed, but also records 1 failure reason(s)" in problems[0]
    assert "perf_index is NaN" in problems[0]


def test_a_failing_gate_with_no_reasons_is_reported(tmp_path: Path) -> None:
    _verdict(tmp_path, "141346", False, [])
    problems = arm(tmp_path)
    assert len(problems) == 1
    assert "records a failed verdict without naming a single failure reason" in problems[0]


def test_a_failing_gate_that_omits_the_key_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "141346", {"run_id": "141346", "passed": False})
    assert len(arm(tmp_path)) == 1


def test_a_passing_gate_that_omits_the_key_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "033005", {"run_id": "033005", "passed": True})
    assert arm(tmp_path) == []


def test_a_null_reason_list_counts_as_empty(tmp_path: Path) -> None:
    _verdict(tmp_path, "141346", False, None)
    assert len(arm(tmp_path)) == 1


def test_a_non_list_reason_field_is_not_judged(tmp_path: Path) -> None:
    _verdict(tmp_path, "141346", False, "perf_index 0.98")
    assert arm(tmp_path) == []


def test_a_file_without_a_verdict_is_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "141346", {"run_id": "141346", "failure_reasons": ["x"]})
    assert arm(tmp_path) == []


def test_a_string_verdict_is_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "141346", {"run_id": "141346", "passed": "yes", "failure_reasons": []})
    assert arm(tmp_path) == []


def test_a_non_mapping_document_is_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "141346", ["passed", False])
    assert arm(tmp_path) == []


def test_every_gate_is_judged_separately(tmp_path: Path) -> None:
    _verdict(tmp_path, "033005", True)
    _verdict(tmp_path, "141346", False)
    _verdict(tmp_path, "120804", True, ["perf_index is NaN"])
    problems = arm(tmp_path)
    assert len(problems) == 1
    assert "120804" in problems[0]


def test_the_problems_are_named_in_run_id_order(tmp_path: Path) -> None:
    _verdict(tmp_path, "141346", False, [])
    _verdict(tmp_path, "120804", True, ["a"])
    problems = arm(tmp_path)
    assert [p.split("/")[1] for p in problems] == ["120804", "141346"]


def test_a_second_reason_is_counted_not_hidden(tmp_path: Path) -> None:
    _verdict(tmp_path, "120804", True, ["perf_index is NaN", "accuracy 11/12"])
    problems = arm(tmp_path)
    assert "2 failure reason(s)" in problems[0]
    assert "perf_index is NaN" in problems[0]

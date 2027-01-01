"""A gate's word on itself must give the reasons its measurement gives."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import check_release_state as crs


def _write(root: Path, run: str, gate: dict, comparison: dict) -> None:
    directory = root / "benchmarks/results/gates" / run
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "gate.json").write_text(json.dumps(gate))
    (directory / "comparison.json").write_text(json.dumps(comparison))


def _gate(reasons: list[str] | None = None) -> dict:
    return {
        "run_id": "120812",
        "passed": False,
        "perf_index": 1.01,
        "failure_reasons": ["perf_index_below_bar", "accuracy_mismatch"] if reasons is None else reasons,
    }


def _comparison(reasons: list[str] | None = None) -> dict:
    return {
        "run_id": "120812",
        "passed": False,
        "perf_index": 1.01,
        "failure_reasons": ["perf_index_below_bar", "accuracy_mismatch"] if reasons is None else reasons,
    }


def test_matching_reasons_pass(tmp_path: Path) -> None:
    _write(tmp_path, "120812", _gate(), _comparison())
    assert crs._a_gate_verdict_reasons_are_the_measurements_unbound(tmp_path) == []


def test_missing_gates_tree_is_not_judged(tmp_path: Path) -> None:
    assert crs._a_gate_verdict_reasons_are_the_measurements_unbound(tmp_path) == []


def test_a_gate_without_a_reason_list_is_not_judged(tmp_path: Path) -> None:
    gate = _gate()
    gate.pop("failure_reasons")
    _write(tmp_path, "120812", gate, _comparison())
    assert crs._a_gate_verdict_reasons_are_the_measurements_unbound(tmp_path) == []


def test_a_comparison_without_a_reason_list_is_not_judged(tmp_path: Path) -> None:
    comparison = _comparison()
    comparison.pop("failure_reasons")
    _write(tmp_path, "120812", _gate(), comparison)
    assert crs._a_gate_verdict_reasons_are_the_measurements_unbound(tmp_path) == []


def test_a_gate_without_a_comparison_is_not_judged(tmp_path: Path) -> None:
    directory = tmp_path / "benchmarks/results/gates/120812"
    directory.mkdir(parents=True)
    (directory / "gate.json").write_text(json.dumps(_gate()))
    assert crs._a_gate_verdict_reasons_are_the_measurements_unbound(tmp_path) == []


def test_a_gate_that_is_not_a_mapping_is_skipped(tmp_path: Path) -> None:
    directory = tmp_path / "benchmarks/results/gates/120812"
    directory.mkdir(parents=True)
    (directory / "gate.json").write_text(json.dumps([1, 2]))
    (directory / "comparison.json").write_text(json.dumps(_comparison()))
    assert crs._a_gate_verdict_reasons_are_the_measurements_unbound(tmp_path) == []


def test_a_reason_list_that_is_not_a_list_is_not_judged(tmp_path: Path) -> None:
    gate = _gate()
    gate["failure_reasons"] = "perf_index_below_bar"
    _write(tmp_path, "120812", gate, _comparison())
    assert crs._a_gate_verdict_reasons_are_the_measurements_unbound(tmp_path) == []


def test_an_extra_reason_in_the_verdict_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "120812", _gate(), _comparison(["perf_index_below_bar"]))
    bad = crs._a_gate_verdict_reasons_are_the_measurements_unbound(tmp_path)
    assert len(bad) == 1
    assert "gates/120812/gate.json" in bad[0]


def test_another_reason_word_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "120812", _gate(["accuracy_mismatch"]), _comparison())
    bad = crs._a_gate_verdict_reasons_are_the_measurements_unbound(tmp_path)
    assert len(bad) == 1


def test_the_message_names_both_lists(tmp_path: Path) -> None:
    _write(tmp_path, "120812", _gate(["one"]), _comparison(["two"]))
    bad = crs._a_gate_verdict_reasons_are_the_measurements_unbound(tmp_path)
    assert "'one'" in bad[0]
    assert "'two'" in bad[0]


def test_the_order_of_the_reasons_matters(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "120812",
        _gate(["a", "b"]),
        _comparison(["b", "a"]),
    )
    bad = crs._a_gate_verdict_reasons_are_the_measurements_unbound(tmp_path)
    assert len(bad) == 1


def test_both_lists_empty_pass(tmp_path: Path) -> None:
    _write(tmp_path, "120812", _gate([]), _comparison([]))
    assert crs._a_gate_verdict_reasons_are_the_measurements_unbound(tmp_path) == []


def test_each_gate_directory_is_read_apart(tmp_path: Path) -> None:
    _write(tmp_path, "120812", _gate(), _comparison())
    _write(tmp_path, "120813", _gate(["x"]), _comparison(["y"]))
    bad = crs._a_gate_verdict_reasons_are_the_measurements_unbound(tmp_path)
    assert len(bad) == 1
    assert "120813" in bad[0]


def test_one_run_reports_once_even_with_two_differences(tmp_path: Path) -> None:
    _write(tmp_path, "120812", _gate(["a", "b"]), _comparison(["c", "d"]))
    bad = crs._a_gate_verdict_reasons_are_the_measurements_unbound(tmp_path)
    assert len(bad) == 1


def test_the_arm_is_wired_into_the_report() -> None:
    names = {
        node.name
        for node in __import__("ast").parse(Path(crs.__file__).read_text()).body
        if hasattr(node, "name")
    }
    assert "_a_gate_verdict_reasons_are_the_measurements_unbound" in names


def test_the_arm_is_named_in_the_source_report() -> None:
    text = Path(crs.__file__).read_text()
    assert "bad_a_gate_verdict_reasons_are_the_measurements" in text
    assert "a gate verdict gives the failure reasons its measurement gives" in text


def test_the_archive_agrees(tmp_path: Path) -> None:
    repo = Path(crs.__file__).resolve().parent.parent
    gates = repo / "benchmarks/results/gates"
    if not gates.is_dir():
        pytest.skip("no archive in this checkout")
    assert crs._a_gate_verdict_reasons_are_the_measurements_unbound(repo) == []


def test_a_passing_gate_beside_a_failing_comparison_is_reported(tmp_path: Path) -> None:
    gate = _gate([])
    gate["passed"] = True
    gate["perf_index"] = 1.05
    _write(tmp_path, "120812", gate, _comparison(["perf_index_below_bar"]))
    bad = crs._a_gate_verdict_reasons_are_the_measurements_unbound(tmp_path)
    assert len(bad) == 1


def test_a_duplicated_reason_is_still_compared_as_written(tmp_path: Path) -> None:
    _write(tmp_path, "120812", _gate(["a", "a"]), _comparison(["a", "a"]))
    assert crs._a_gate_verdict_reasons_are_the_measurements_unbound(tmp_path) == []

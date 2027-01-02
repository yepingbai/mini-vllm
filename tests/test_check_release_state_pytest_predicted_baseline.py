"""Tests for the pytest prediction-versus-baseline arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _pytest_predicted_baseline_unbound as arm  # noqa: E402


def _artifact(root: Path, run: str, baseline=None, predicted=None) -> Path:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    document = {"run_id": run}
    if baseline is not None:
        document["baseline"] = baseline
    if predicted is not None:
        document["predicted"] = predicted
    (gate / "pytest.json").write_text(json.dumps(document), encoding="utf-8")
    return root


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_prediction_above_the_baseline_is_silent(tmp_path: Path) -> None:
    _artifact(tmp_path, "161037", {"passed": 1799, "failed": 0}, {"passed": 1813, "failed": 1})
    assert arm(tmp_path) == []


def test_a_prediction_equal_to_the_baseline_is_silent(tmp_path: Path) -> None:
    _artifact(tmp_path, "161037", {"passed": 1606, "failed": 0}, {"passed": 1606, "failed": 4})
    assert arm(tmp_path) == []


def test_a_prediction_below_the_baseline_is_reported(tmp_path: Path) -> None:
    _artifact(tmp_path, "161037", {"passed": 1800, "failed": 0}, {"passed": 1790, "failed": 0})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "gates/161037/pytest.json" in rows[0]
    assert "1790" in rows[0] and "1800" in rows[0]


def test_a_missing_prediction_is_silent(tmp_path: Path) -> None:
    _artifact(tmp_path, "161037", {"passed": 1800, "failed": 0}, None)
    assert arm(tmp_path) == []


def test_a_missing_baseline_is_silent(tmp_path: Path) -> None:
    _artifact(tmp_path, "161037", None, {"passed": 1790, "failed": 0})
    assert arm(tmp_path) == []


def test_a_non_mapping_prediction_is_silent(tmp_path: Path) -> None:
    _artifact(tmp_path, "161037", {"passed": 1800, "failed": 0}, [1790])
    assert arm(tmp_path) == []


def test_a_non_mapping_baseline_is_silent(tmp_path: Path) -> None:
    _artifact(tmp_path, "161037", "1799 passed", {"passed": 1790, "failed": 0})
    assert arm(tmp_path) == []


def test_a_non_integer_prediction_is_silent(tmp_path: Path) -> None:
    _artifact(tmp_path, "161037", {"passed": 1800, "failed": 0}, {"passed": "1790", "failed": 0})
    assert arm(tmp_path) == []


def test_a_boolean_count_is_silent(tmp_path: Path) -> None:
    _artifact(tmp_path, "161037", {"passed": True, "failed": 0}, {"passed": 1790, "failed": 0})
    assert arm(tmp_path) == []


def test_a_missing_count_is_silent(tmp_path: Path) -> None:
    _artifact(tmp_path, "161037", {"failed": 0}, {"passed": 1790, "failed": 0})
    assert arm(tmp_path) == []


def test_a_non_mapping_document_is_silent(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "161037"
    gate.mkdir(parents=True)
    (gate / "pytest.json").write_text(json.dumps([1, 2]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_artifact_is_silent(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "161037"
    gate.mkdir(parents=True)
    (gate / "pytest.json").write_text("{nope", encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_offending_artifact_gets_its_own_row(tmp_path: Path) -> None:
    _artifact(tmp_path, "111111", {"passed": 100, "failed": 0}, {"passed": 101, "failed": 0})
    _artifact(tmp_path, "222222", {"passed": 200, "failed": 0}, {"passed": 190, "failed": 0})
    _artifact(tmp_path, "333333", {"passed": 300, "failed": 0}, {"passed": 299, "failed": 0})
    rows = arm(tmp_path)
    assert len(rows) == 2
    assert rows[0].startswith("gates/222222/pytest.json")
    assert rows[1].startswith("gates/333333/pytest.json")


def test_the_row_states_both_counts(tmp_path: Path) -> None:
    _artifact(tmp_path, "161037", {"passed": 1814, "failed": 0}, {"passed": 1800, "failed": 0})
    row = arm(tmp_path)[0]
    assert "1800 passing" in row
    assert "1814" in row

"""Tests for the baseline-per-file arm: a stated baseline passes one test per file."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state as crs  # noqa: E402

arm = crs._a_baseline_passes_one_test_per_file_unbound


def write_round(root: Path, run_id: str, baseline: object) -> None:
    gates = root / "benchmarks" / "results" / "gates" / run_id
    gates.mkdir(parents=True, exist_ok=True)
    doc: dict = {"cycle": run_id}
    if baseline is not None:
        doc["baseline"] = baseline
    (gates / "pytest.json").write_text(json.dumps(doc), encoding="utf-8")


def test_a_baseline_with_one_pass_per_file_is_silent(tmp_path: Path) -> None:
    write_round(tmp_path, "113259", {"files": 595, "passed": 9184})
    assert arm(tmp_path) == []


def test_a_baseline_with_exactly_one_pass_per_file_is_silent(tmp_path: Path) -> None:
    write_round(tmp_path, "113259", {"files": 595, "passed": 595})
    assert arm(tmp_path) == []


def test_a_baseline_with_fewer_passes_than_files_is_reported(tmp_path: Path) -> None:
    write_round(tmp_path, "113259", {"files": 594, "passed": 12})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "113259" in bad[0]
    assert "594" in bad[0]
    assert "12" in bad[0]


def test_a_baseline_one_pass_short_is_reported(tmp_path: Path) -> None:
    write_round(tmp_path, "113259", {"files": 595, "passed": 594})
    assert len(arm(tmp_path)) == 1


def test_a_missing_baseline_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "113259", None)
    assert arm(tmp_path) == []


def test_a_baseline_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "113259", [595, 9184])
    assert arm(tmp_path) == []


def test_a_baseline_without_a_file_count_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "113259", {"passed": 12})
    assert arm(tmp_path) == []


def test_a_baseline_without_a_passing_count_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "113259", {"files": 595})
    assert arm(tmp_path) == []


def test_a_boolean_file_count_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "113259", {"files": True, "passed": 12})
    assert arm(tmp_path) == []


def test_a_boolean_passing_count_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "113259", {"files": 595, "passed": False})
    assert arm(tmp_path) == []


def test_a_text_count_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "113259", {"files": "595", "passed": "12"})
    assert arm(tmp_path) == []


def test_a_null_count_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "113259", {"files": None, "passed": None})
    assert arm(tmp_path) == []


def test_a_record_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "113259"
    gates.mkdir(parents=True)
    (gates / "pytest.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_every_round_is_read(tmp_path: Path) -> None:
    write_round(tmp_path, "113259", {"files": 595, "passed": 9184})
    write_round(tmp_path, "121207", {"files": 596, "passed": 10})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "121207" in bad[0]
    assert "113259" not in bad[0]


def test_a_zero_file_baseline_is_silent(tmp_path: Path) -> None:
    write_round(tmp_path, "000001", {"files": 0, "passed": 0})
    assert arm(tmp_path) == []


def test_a_missing_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_the_message_names_both_counts(tmp_path: Path) -> None:
    write_round(tmp_path, "113259", {"files": 700, "passed": 1})
    bad = arm(tmp_path)
    assert "files=700" in bad[0]
    assert "passed=1" in bad[0]


def test_the_baseline_is_read_not_the_round_counts(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "113259"
    gates.mkdir(parents=True)
    (gates / "pytest.json").write_text(
        json.dumps({"files": 595, "passed": 9184, "baseline": {"files": 595, "passed": 3}}),
        encoding="utf-8",
    )
    assert len(arm(tmp_path)) == 1

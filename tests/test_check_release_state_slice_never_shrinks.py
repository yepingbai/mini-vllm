"""Tests for the slice-shrink arm: a round runs at least the baseline it subtracts."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state as crs  # noqa: E402

arm = crs._a_round_runs_at_least_the_slice_it_starts_from_unbound


def write_round(root: Path, run_id: str, files: object, baseline: object) -> None:
    gates = root / "benchmarks" / "results" / "gates" / run_id
    gates.mkdir(parents=True, exist_ok=True)
    doc: dict = {"cycle": run_id}
    if files is not None:
        doc["files"] = files
    if baseline is not None:
        doc["baseline"] = baseline
    (gates / "pytest.json").write_text(json.dumps(doc), encoding="utf-8")


def test_a_slice_that_grows_by_one_is_silent(tmp_path: Path) -> None:
    write_round(tmp_path, "124410", 597, {"files": 596})
    assert arm(tmp_path) == []


def test_a_slice_that_stays_the_same_size_is_silent(tmp_path: Path) -> None:
    write_round(tmp_path, "124410", 596, {"files": 596})
    assert arm(tmp_path) == []


def test_a_slice_that_shrinks_by_one_is_reported(tmp_path: Path) -> None:
    write_round(tmp_path, "124410", 596, {"files": 597})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "124410" in bad[0]
    assert "597" in bad[0]
    assert "596" in bad[0]


def test_a_slice_that_shrinks_a_lot_is_reported(tmp_path: Path) -> None:
    write_round(tmp_path, "124410", 12, {"files": 596})
    assert len(arm(tmp_path)) == 1


def test_a_missing_baseline_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "124410", 596, None)
    assert arm(tmp_path) == []


def test_a_baseline_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "124410", 596, 597)
    assert arm(tmp_path) == []


def test_a_baseline_without_a_file_count_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "124410", 596, {"passed": 9202})
    assert arm(tmp_path) == []


def test_a_missing_run_count_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "124410", None, {"files": 597})
    assert arm(tmp_path) == []


def test_a_boolean_run_count_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "124410", True, {"files": 597})
    assert arm(tmp_path) == []


def test_a_boolean_baseline_count_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "124410", 596, {"files": False})
    assert arm(tmp_path) == []


def test_a_text_count_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "124410", "596", {"files": "597"})
    assert arm(tmp_path) == []


def test_a_null_count_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "124410", None, {"files": None})
    assert arm(tmp_path) == []


def test_a_record_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "124410"
    gates.mkdir(parents=True)
    (gates / "pytest.json").write_text("{}[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_grandfathered_round_is_silent(tmp_path: Path) -> None:
    write_round(tmp_path, "000755", 576, {"files": 577})
    assert arm(tmp_path) == []


def test_every_round_is_read(tmp_path: Path) -> None:
    write_round(tmp_path, "124410", 597, {"files": 596})
    write_round(tmp_path, "121207", 596, {"files": 600})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "121207" in bad[0]
    assert "124410" not in bad[0]


def test_a_zero_baseline_is_silent(tmp_path: Path) -> None:
    write_round(tmp_path, "000001", 0, {"files": 0})
    assert arm(tmp_path) == []


def test_the_message_names_both_sizes(tmp_path: Path) -> None:
    write_round(tmp_path, "124410", 500, {"files": 597})
    bad = arm(tmp_path)
    assert "597" in bad[0]
    assert "files=500" in bad[0]


def test_a_missing_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []

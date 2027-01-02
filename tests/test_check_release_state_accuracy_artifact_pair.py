"""A gate that reports accuracy carries the artifact beside it."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_gate_that_reports_accuracy_carries_its_own_artifact_unbound as arm,
)


_MISSING: object = object()


def build(
    tmp_path: Path,
    accuracy: object = _MISSING,
    sidecar: object = _MISSING,
    name: str = "182428",
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    payload: dict[str, object] = {"run_id": name, "schema_version": 2}
    if accuracy is not _MISSING:
        payload["accuracy"] = accuracy
    (base / "comparison.json").write_text(json.dumps(payload), encoding="utf-8")
    if sidecar is not _MISSING:
        (base / "accuracy.json").write_text(json.dumps(sidecar), encoding="utf-8")
    return tmp_path


BLOCK = {"exact": 12, "total": 12, "passed": True}


def test_a_gate_with_both_halves_is_clean(tmp_path: Path) -> None:
    assert arm(build(tmp_path, BLOCK, BLOCK)) == []


def test_a_gate_with_neither_half_is_not_judged(tmp_path: Path) -> None:
    assert arm(build(tmp_path)) == []


def test_a_block_without_a_sidecar_is_flagged(tmp_path: Path) -> None:
    report = arm(build(tmp_path, BLOCK))
    assert len(report) == 1
    assert "182428" in report[0]
    assert "accuracy.json" in report[0]


def test_a_sidecar_without_a_block_is_flagged(tmp_path: Path) -> None:
    report = arm(build(tmp_path, _MISSING, BLOCK))
    assert len(report) == 1
    assert "does not report" in report[0]


def test_an_accuracy_that_is_not_an_object_is_not_a_report(tmp_path: Path) -> None:
    report = arm(build(tmp_path, None, BLOCK))
    assert len(report) == 1
    assert "does not report" in report[0]


def test_an_accuracy_null_with_no_sidecar_is_not_judged(tmp_path: Path) -> None:
    assert arm(build(tmp_path, None)) == []


def test_two_gates_missing_sidecars_both_report(tmp_path: Path) -> None:
    root = build(tmp_path, BLOCK, name="182429")
    build(root, BLOCK, name="182430")
    assert len(arm(root)) == 2


def test_a_paired_gate_beside_a_lonely_block_is_not_flagged(tmp_path: Path) -> None:
    root = build(tmp_path, BLOCK, BLOCK, name="182431")
    build(root, BLOCK, name="182432")
    report = arm(root)
    assert len(report) == 1 and "182432" in report[0]


def test_a_sidecar_that_is_not_json_is_still_a_file(tmp_path: Path) -> None:
    root = build(tmp_path, BLOCK)
    (root / "benchmarks" / "results" / "gates" / "182428" / "accuracy.json").write_text(
        "not json", encoding="utf-8"
    )
    assert arm(root) == []


def test_a_comparison_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / "182428"
    base.mkdir(parents=True, exist_ok=True)
    (base / "comparison.json").write_text("[1, 2]", encoding="utf-8")
    (base / "accuracy.json").write_text("{}", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_repo_with_no_gate_archive_reports_nothing(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_directory_with_no_comparison_is_not_judged(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / "182428"
    base.mkdir(parents=True, exist_ok=True)
    (base / "accuracy.json").write_text("{}", encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_empty_accuracy_mapping_counts_as_a_report(tmp_path: Path) -> None:
    assert arm(build(tmp_path, {}, {})) == []


def test_an_empty_mapping_without_a_sidecar_is_flagged(tmp_path: Path) -> None:
    report = arm(build(tmp_path, {}))
    assert len(report) == 1


def test_the_flag_reads_the_archive_not_the_run_id(tmp_path: Path) -> None:
    assert arm(build(tmp_path, BLOCK, BLOCK, name="000000")) == []

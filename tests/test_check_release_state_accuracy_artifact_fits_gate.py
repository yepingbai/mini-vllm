"""An accuracy artifact's own pass fits inside the gate that owns it."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _an_accuracy_artifact_fits_the_gate_it_timed_unbound as arm,
)


_MISSING: object = object()


def build(
    tmp_path: Path,
    total: object = _MISSING,
    certified: object = _MISSING,
    name: str = "192906",
    sidecar: bool = True,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    comparison: dict[str, object] = {"run_id": name}
    if total is not _MISSING:
        comparison["duration_s"] = total
    (base / "comparison.json").write_text(json.dumps(comparison), encoding="utf-8")
    if sidecar:
        artifact: dict[str, object] = {"run_id": name, "mode": "exact"}
        if certified is not _MISSING:
            artifact["duration_s"] = certified
        (base / "accuracy.json").write_text(json.dumps(artifact), encoding="utf-8")
    return tmp_path


def test_a_short_pass_inside_a_long_gate_is_clean(tmp_path: Path) -> None:
    assert arm(build(tmp_path, total=200.0, certified=12.0)) == []


def test_a_pass_equal_to_the_gate_is_clean(tmp_path: Path) -> None:
    assert arm(build(tmp_path, total=12.0, certified=12.0)) == []


def test_a_pass_longer_than_the_gate_is_flagged(tmp_path: Path) -> None:
    report = arm(build(tmp_path, total=193.0, certified=240.0))
    assert len(report) == 1
    assert "192906" in report[0]
    assert "193.0" in report[0] and "240.0" in report[0]


def test_a_pass_marginaly_longer_is_flagged(tmp_path: Path) -> None:
    report = arm(build(tmp_path, total=10.0, certified=10.001))
    assert len(report) == 1 and "longer than the gate" in report[0]


def test_two_directories_are_read_separately(tmp_path: Path) -> None:
    build(tmp_path, total=200.0, certified=12.0, name="100000")
    build(tmp_path, total=100.0, certified=150.0, name="100001")
    report = arm(tmp_path)
    assert len(report) == 1 and "100001" in report[0]


def test_a_gate_without_a_duration_is_not_judged(tmp_path: Path) -> None:
    assert arm(build(tmp_path, certified=240.0)) == []


def test_an_artifact_without_a_duration_is_not_judged(tmp_path: Path) -> None:
    assert arm(build(tmp_path, total=200.0)) == []


def test_a_missing_sidecar_is_not_judged(tmp_path: Path) -> None:
    assert arm(build(tmp_path, total=10.0, certified=240.0, sidecar=False)) == []


def test_a_boolean_duration_is_not_a_number(tmp_path: Path) -> None:
    assert arm(build(tmp_path, total=True, certified=240.0)) == []


def test_a_text_duration_is_not_a_number(tmp_path: Path) -> None:
    assert arm(build(tmp_path, total="200", certified=240.0)) == []


def test_a_comparison_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / "192907"
    base.mkdir(parents=True, exist_ok=True)
    (base / "comparison.json").write_text(json.dumps([1, 2]), encoding="utf-8")
    (base / "accuracy.json").write_text(json.dumps({"duration_s": 240.0}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_artifact_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / "192908"
    base.mkdir(parents=True, exist_ok=True)
    (base / "comparison.json").write_text(json.dumps({"duration_s": 10.0}), encoding="utf-8")
    (base / "accuracy.json").write_text(json.dumps([1, 2]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_artifact_is_skipped(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / "192909"
    base.mkdir(parents=True, exist_ok=True)
    (base / "comparison.json").write_text(json.dumps({"duration_s": 10.0}), encoding="utf-8")
    (base / "accuracy.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_tree_without_a_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_the_flag_names_its_own_directory(tmp_path: Path) -> None:
    report = arm(build(tmp_path, total=50.0, certified=60.0, name="233000"))
    assert len(report) == 1 and "gates/233000" in report[0]

"""A gate scores against a golden set the tree still holds."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _the_golden_set_a_gate_names_is_a_file_in_the_tree_unbound as arm,
)


_MISSING: object = object()


def build(
    tmp_path: Path,
    golden: object = _MISSING,
    name: str = "172026",
    config: object = _MISSING,
    with_file: bool = True,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    if with_file:
        golden_dir = tmp_path / "benchmarks" / "golden"
        golden_dir.mkdir(parents=True, exist_ok=True)
        (golden_dir / "golden.json").write_text("{}", encoding="utf-8")
    payload: dict[str, object] = {"run_id": name, "schema_version": 2}
    if config is not _MISSING:
        payload["config"] = config
    elif golden is not _MISSING:
        payload["config"] = {"golden": golden, "rounds": 4}
    (base / "comparison.json").write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def one(tmp_path: Path, golden: object, with_file: bool = True) -> list[str]:
    return arm(build(tmp_path, golden=golden, with_file=with_file))


def test_the_archived_golden_path_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, "benchmarks/golden/golden.json") == []


def test_a_path_into_a_missing_directory_is_flagged(tmp_path: Path) -> None:
    report = one(tmp_path, "benchmarks/golden/missing.json")
    assert len(report) == 1
    assert "missing.json" in report[0]
    assert "172026" in report[0]


def test_a_path_that_is_a_directory_is_flagged(tmp_path: Path) -> None:
    report = one(tmp_path, "benchmarks")
    assert len(report) == 1
    assert "not a file" in report[0]


def test_an_absolute_path_to_the_golden_file_is_clean(tmp_path: Path) -> None:
    target = tmp_path / "benchmarks" / "golden" / "golden.json"
    assert one(tmp_path, str(target)) == []


def test_an_absolute_path_to_a_missing_file_is_flagged(tmp_path: Path) -> None:
    report = one(tmp_path, str(tmp_path / "gone" / "golden.json"))
    assert len(report) == 1
    assert "not a file" in report[0]


def test_a_relative_path_escaping_the_tree_is_flagged(tmp_path: Path) -> None:
    report = one(tmp_path, "../golden.json")
    assert len(report) == 1
    assert "outside the tree" in report[0]


def test_a_path_with_a_trailing_slash_inside_the_tree_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, "./benchmarks/golden/golden.json") == []


def test_a_missing_golden_key_is_not_a_citation(tmp_path: Path) -> None:
    assert arm(build(tmp_path, config={"rounds": 4})) == []


def test_a_config_without_the_key_is_not_judged(tmp_path: Path) -> None:
    assert arm(build(tmp_path, config={})) == []


def test_a_comparison_without_config_is_not_judged(tmp_path: Path) -> None:
    assert arm(build(tmp_path)) == []


def test_a_golden_value_that_is_not_a_string_is_not_judged(tmp_path: Path) -> None:
    assert arm(build(tmp_path, config={"golden": 7})) == []


def test_a_blank_golden_value_is_not_a_citation(tmp_path: Path) -> None:
    assert arm(build(tmp_path, config={"golden": "   "})) == []


def test_an_absent_golden_file_reports_every_citing_record(tmp_path: Path) -> None:
    root = build(tmp_path, golden="benchmarks/golden/golden.json", with_file=False)
    for name in ("172027", "172028"):
        base = root / "benchmarks" / "results" / "gates" / name
        base.mkdir(parents=True, exist_ok=True)
        (base / "comparison.json").write_text(
            json.dumps({"config": {"golden": "benchmarks/golden/golden.json"}}), encoding="utf-8"
        )
    report = arm(root)
    assert len(report) == 3
    assert all("golden.json" in line for line in report)


def test_a_repo_with_no_gate_archive_reports_nothing(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / "172026"
    base.mkdir(parents=True, exist_ok=True)
    (base / "comparison.json").write_text("[1, 2, 3]", encoding="utf-8")
    assert arm(tmp_path) == []

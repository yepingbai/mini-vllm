"""A lane file names the single variable it would move."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_lane_file_states_the_single_variable_it_would_move_unbound as arm,
)


def lane(variable: object = "decode 微批 8x1 -> 8xk", name: str = "lane_p1.json") -> dict[str, object]:
    doc: dict[str, object] = {"role": "probe", "hypothesis": "a claim"}
    if variable is not None:
        doc["single_variable"] = variable
    return {name: doc}


def build(tmp_path: Path, files: dict[str, object], run_id: str = "152756", raw: str | None = None) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (base / "lane_p1.json").write_text(raw, encoding="utf-8")
        return tmp_path
    for name, doc in files.items():
        (base / name).write_text(
            doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8"
        )
    return tmp_path


def test_a_stated_variable_is_clean(tmp_path: Path) -> None:
    build(tmp_path, lane())
    assert arm(tmp_path) == []


def test_an_empty_variable_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, lane(""))
    report = arm(tmp_path)
    assert len(report) == 1
    assert "lane_p1.json" in report[0]
    assert "empty single_variable" in report[0]


def test_a_whitespace_variable_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, lane(" \t\n "))
    assert len(arm(tmp_path)) == 1


def test_a_padded_variable_is_clean(tmp_path: Path) -> None:
    build(tmp_path, lane("  8x1 -> 8xk  "))
    assert arm(tmp_path) == []


def test_only_the_empty_lanes_are_flagged(tmp_path: Path) -> None:
    files = {**lane("ok", "lane_p1.json"), **lane("", "lane_p2.json"), **lane("ok", "lane_p3.json")}
    build(tmp_path, files)
    report = arm(tmp_path)
    assert len(report) == 1
    assert "lane_p2.json" in report[0]


def test_a_lane_without_the_field_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, lane(None))
    assert arm(tmp_path) == []


def test_a_variable_that_is_not_a_string_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, lane(["8xk"]))
    assert arm(tmp_path) == []


def test_a_null_variable_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"single_variable": None}})
    assert arm(tmp_path) == []


def test_a_lane_document_that_is_a_list_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": ["single_variable"]})
    assert arm(tmp_path) == []


def test_other_gate_files_are_not_lane_files(tmp_path: Path) -> None:
    build(tmp_path, {"proposals.json": {"single_variable": ""}, "pytest.json": {"single_variable": ""}})
    assert arm(tmp_path) == []


def test_a_run_id_directory_holding_no_lane_files_is_clean(tmp_path: Path) -> None:
    build(tmp_path, {"no_gate.json": {"single_variable": ""}})
    assert arm(tmp_path) == []


def test_an_unreadable_lane_file_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, {}, raw="{not json")
    assert arm(tmp_path) == []


def test_two_runs_are_both_walked(tmp_path: Path) -> None:
    build(tmp_path, lane(""), run_id="152756")
    build(tmp_path, lane("", "lane_p2.json"), run_id="160000")
    assert len(arm(tmp_path)) == 2


def test_a_missing_archive_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_empty_archive_is_clean(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results" / "gates").mkdir(parents=True)
    assert arm(tmp_path) == []

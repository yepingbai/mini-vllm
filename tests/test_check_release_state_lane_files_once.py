"""A lane that names the files it would touch names each of them once."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_lane_names_each_of_its_files_once_unbound as arm,
)

FILES = ["mini_vllm/scheduler.py", "mini_vllm/engine/model_runner.py"]


def build(
    tmp_path: Path,
    lane: dict[str, object] | None = None,
    run_id: str = "055158",
    raw: str | None = None,
    name: str = "lane_p1.json",
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (base / name).write_text(raw, encoding="utf-8")
        return tmp_path
    if lane is None:
        lane = {"files": list(FILES)}
    (base / name).write_text(json.dumps(lane), encoding="utf-8")
    return tmp_path


def test_each_file_named_once_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_a_filing_with_no_files_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, lane={"note": "read-only probe"})
    assert arm(tmp_path) == []


def test_a_files_field_that_is_not_a_list_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, lane={"files": "mini_vllm/scheduler.py"})
    assert arm(tmp_path) == []


def test_a_list_that_holds_a_mapping_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, lane={"files": [{"path": "mini_vllm/scheduler.py"}]})
    assert arm(tmp_path) == []


def test_an_empty_list_is_clean(tmp_path: Path) -> None:
    build(tmp_path, lane={"files": []})
    assert arm(tmp_path) == []


def test_one_file_named_twice_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, lane={"files": [FILES[0], FILES[1], FILES[0]]})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "lane_p1.json" in report[0]
    assert FILES[0] in report[0]


def test_a_repeat_after_trimming_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, lane={"files": [FILES[0], "  " + FILES[0] + "  "]})
    assert len(arm(tmp_path)) == 1


def test_a_blank_entry_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, lane={"files": [FILES[0], ""]})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "empty entry" in report[0]


def test_a_whitespace_entry_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, lane={"files": ["   ", FILES[1]]})
    assert len(arm(tmp_path)) == 1


def test_each_of_three_files_named_once_is_clean(tmp_path: Path) -> None:
    build(tmp_path, lane={"files": FILES + ["tests/test_scheduler.py"]})
    assert arm(tmp_path) == []


def test_two_blank_entries_are_two_findings(tmp_path: Path) -> None:
    build(tmp_path, lane={"files": ["", "  "]})
    assert len(arm(tmp_path)) == 2


def test_one_bad_lane_beside_a_good_one_is_one_finding(tmp_path: Path) -> None:
    build(tmp_path)
    build(
        tmp_path,
        lane={"files": [FILES[0], FILES[0]]},
        name="lane_p2.json",
    )
    report = arm(tmp_path)
    assert len(report) == 1
    assert "lane_p2.json" in report[0]


def test_the_same_path_in_two_lanes_is_not_a_duplicate(tmp_path: Path) -> None:
    build(tmp_path, lane={"files": [FILES[0]]})
    build(tmp_path, lane={"files": [FILES[0]]}, name="lane_p2.json")
    assert arm(tmp_path) == []


def test_a_missing_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_corrupt_lane_file_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json", name="lane_p1.json")
    build(tmp_path, lane={"files": [FILES[0], FILES[0]]}, name="lane_p2.json")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "lane_p2.json" in report[0]

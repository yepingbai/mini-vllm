"""A comparison cell files one first-token timing per sample it counts."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_cell_files_as_many_first_token_timings_as_it_counts_samples_unbound as arm,
)


def cell(samples: object = 3, values: object = None) -> dict[str, object]:
    return {"samples": samples, "ttft_values": [1.0, 2.0, 3.0] if values is None else values}


def metrics() -> dict[str, object]:
    return {
        "decode_b8": {
            "baseline": cell(),
            "candidate": cell(),
        }
    }


def build(tmp_path: Path, block: object, name: str = "003505") -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    (base / "comparison.json").write_text(
        json.dumps({"metrics": block}), encoding="utf-8"
    )
    return tmp_path


def test_every_cell_counting_its_readings_is_clean(tmp_path: Path) -> None:
    build(tmp_path, metrics(), name="100000")
    build(tmp_path, metrics(), name="100001")
    assert arm(tmp_path) == []


def test_a_cell_with_too_few_readings_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, metrics(), name="100000")
    build(tmp_path, {"decode_b8": {"baseline": cell(3, [1.0]), "candidate": cell()}}, name="100001")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "counts 3 samples beside 1 first-token readings" in report[0]


def test_a_cell_with_too_many_readings_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, metrics(), name="100000")
    build(tmp_path, {"decode_b8": {"baseline": cell(2), "candidate": cell()}}, name="100001")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "counts 2 samples beside 3 first-token readings" in report[0]


def test_the_run_that_disagrees_is_named(tmp_path: Path) -> None:
    build(tmp_path, metrics(), name="100000")
    build(tmp_path, {"decode_b8": {"baseline": cell(3, [1.0]), "candidate": cell()}}, name="100002")
    assert "100002" in arm(tmp_path)[0]


def test_the_case_and_side_are_named(tmp_path: Path) -> None:
    build(tmp_path, metrics(), name="100000")
    build(tmp_path, {"decode_b8": {"candidate": cell(3, [1.0])}}, name="100001")
    assert "decode_b8.candidate" in arm(tmp_path)[0]


def test_two_cells_that_disagree_are_two_findings(tmp_path: Path) -> None:
    build(tmp_path, metrics(), name="100000")
    build(tmp_path, {"decode_b8": {"baseline": cell(3, [1.0]), "candidate": cell(3, [1.0])}}, name="100001")
    assert len(arm(tmp_path)) == 2


def test_a_sample_count_that_is_a_string_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, metrics(), name="100000")
    build(tmp_path, {"decode_b8": {"baseline": cell("3", [1.0]), "candidate": cell()}}, name="100001")
    assert arm(tmp_path) == []


def test_a_sample_count_that_is_a_bool_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, metrics(), name="100000")
    build(tmp_path, {"decode_b8": {"baseline": cell(True, [1.0]), "candidate": cell()}}, name="100001")
    assert arm(tmp_path) == []


def test_a_sample_count_that_is_absent_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, metrics(), name="100000")
    build(tmp_path, {"decode_b8": {"baseline": {"ttft_values": [1.0]}, "candidate": cell()}}, name="100001")
    assert arm(tmp_path) == []


def test_a_series_that_is_not_a_list_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, metrics(), name="100000")
    build(tmp_path, {"decode_b8": {"baseline": cell(3, 42.0), "candidate": cell()}}, name="100001")
    assert arm(tmp_path) == []


def test_an_empty_series_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, metrics(), name="100000")
    build(tmp_path, {"decode_b8": {"baseline": cell(3, []), "candidate": cell()}}, name="100001")
    assert arm(tmp_path) == []


def test_a_metrics_block_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, [], name="100000")
    build(tmp_path, metrics(), name="100001")
    assert arm(tmp_path) == []


def test_a_case_block_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, metrics(), name="100000")
    build(tmp_path, {"decode_b8": [1, 2]}, name="100001")
    assert arm(tmp_path) == []


def test_a_side_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, metrics(), name="100000")
    build(tmp_path, {"decode_b8": {"baseline": 42.0, "candidate": cell()}}, name="100001")
    assert arm(tmp_path) == []


def test_a_tree_without_a_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []

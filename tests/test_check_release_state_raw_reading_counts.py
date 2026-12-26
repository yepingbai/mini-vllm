"""A raw case is read as often in every record as in the others."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_raw_case_is_read_as_often_in_every_record_unbound as arm,
)


def sample() -> dict[str, object]:
    return {"out_tokens": 128, "wall_s": 4.0}


def build(tmp_path: Path, sides: dict[str, object], name: str = "225531") -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    (base / "raw.json").write_text(json.dumps(sides), encoding="utf-8")
    return tmp_path


def cells(readings: int = 8) -> dict[str, object]:
    return {
        "baseline": {"decode_b8": [sample() for _ in range(readings)]},
        "candidate": {"decode_b8": [sample() for _ in range(readings)]},
    }


def test_equal_counts_everywhere_are_clean(tmp_path: Path) -> None:
    build(tmp_path, cells(8), name="100000")
    build(tmp_path, cells(8), name="100001")
    assert arm(tmp_path) == []


def test_a_shorter_run_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, cells(8), name="100000")
    build(tmp_path, cells(3), name="100001")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "decode_b8" in report[0]
    assert "3 readings" in report[0] and "8 readings" in report[0]


def test_the_run_that_read_less_is_named(tmp_path: Path) -> None:
    build(tmp_path, cells(8), name="100000")
    build(tmp_path, cells(3), name="100001")
    assert "100001/baseline" in arm(tmp_path)[0]


def test_a_case_carried_by_one_record_is_not_judged(tmp_path: Path) -> None:
    sides = cells(8)
    sides["baseline"]["prefill_512"] = [sample() for _ in range(2)]
    build(tmp_path, sides, name="100000")
    build(tmp_path, cells(8), name="100001")
    assert arm(tmp_path) == []


def test_two_cases_read_differently_are_two_findings(tmp_path: Path) -> None:
    build(tmp_path, cells(8), name="100000")
    sides = cells(3)
    sides["baseline"]["prefill_512"] = [sample() for _ in range(4)]
    build(tmp_path, sides, name="100001")
    other = cells(8)
    other["baseline"]["prefill_512"] = [sample() for _ in range(2)]
    build(tmp_path, other, name="100002")
    assert len(arm(tmp_path)) == 2


def test_the_two_sides_of_one_record_agree_with_each_other(tmp_path: Path) -> None:
    sides = {"baseline": {"decode_b8": [sample() for _ in range(8)]},
             "candidate": {"decode_b8": [sample() for _ in range(8)]}}
    build(tmp_path, sides, name="100000")
    build(tmp_path, cells(8), name="100001")
    assert arm(tmp_path) == []


def test_a_single_record_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, cells(3), name="100000")
    assert arm(tmp_path) == []


def test_an_empty_cell_is_not_judged(tmp_path: Path) -> None:
    sides = cells(8)
    sides["baseline"]["decode_b8"] = []
    sides["candidate"]["decode_b8"] = []
    build(tmp_path, sides, name="100000")
    build(tmp_path, cells(3), name="100001")
    assert arm(tmp_path) == []


def test_a_case_that_is_not_a_list_is_not_judged(tmp_path: Path) -> None:
    sides = cells(8)
    sides["baseline"]["decode_b8"] = {"out_tokens": 128}
    sides["candidate"]["decode_b8"] = {"out_tokens": 128}
    build(tmp_path, sides, name="100000")
    build(tmp_path, cells(3), name="100001")
    assert arm(tmp_path) == []


def test_a_side_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"baseline": [sample()]}, name="100000")
    build(tmp_path, cells(3), name="100001")
    assert arm(tmp_path) == []


def test_a_file_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, [], name="100000")
    build(tmp_path, cells(3), name="100001")
    assert arm(tmp_path) == []


def test_an_unreadable_file_is_skipped(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / "100000"
    base.mkdir(parents=True)
    (base / "raw.json").write_text("{not json", encoding="utf-8")
    build(tmp_path, cells(3), name="100001")
    assert arm(tmp_path) == []


def test_a_tree_without_a_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_more_readings_than_the_others_is_flagged_too(tmp_path: Path) -> None:
    build(tmp_path, cells(8), name="100000")
    build(tmp_path, cells(9), name="100001")
    report = arm(tmp_path)
    assert len(report) == 1 and "9 readings" in report[0]


def test_the_cell_count_is_named(tmp_path: Path) -> None:
    build(tmp_path, cells(8), name="100000")
    build(tmp_path, cells(3), name="100001")
    assert "2 cells" in arm(tmp_path)[0]

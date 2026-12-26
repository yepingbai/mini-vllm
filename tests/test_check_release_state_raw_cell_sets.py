"""A raw record reads the same cells as every other record."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_raw_record_reads_the_cells_every_other_record_reads_unbound as arm,
)


def sample() -> dict[str, object]:
    return {"out_tokens": 128}


def full() -> dict[str, object]:
    return {
        "baseline": {"decode_b8": [sample()], "prefill_512": [sample()]},
        "candidate": {"decode_b8": [sample()], "prefill_512": [sample()]},
    }


def build(tmp_path: Path, sides: dict[str, object], name: str = "233127") -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    (base / "raw.json").write_text(json.dumps(sides), encoding="utf-8")
    return tmp_path


def test_the_same_cells_everywhere_are_clean(tmp_path: Path) -> None:
    build(tmp_path, full(), name="100000")
    build(tmp_path, full(), name="100001")
    assert arm(tmp_path) == []


def test_a_record_missing_a_cell_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, full(), name="100000")
    sides = full()
    del sides["candidate"]["prefill_512"]
    build(tmp_path, sides, name="100001")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "without candidate.prefill_512" in report[0]


def test_the_run_that_read_less_is_named(tmp_path: Path) -> None:
    build(tmp_path, full(), name="100000")
    sides = full()
    del sides["baseline"]["decode_b8"]
    build(tmp_path, sides, name="100001")
    assert "100001" in arm(tmp_path)[0]


def test_an_extra_cell_is_named(tmp_path: Path) -> None:
    build(tmp_path, full(), name="100000")
    sides = full()
    sides["baseline"]["decode_b1"] = [sample()]
    build(tmp_path, sides, name="100001")
    report = arm(tmp_path)
    assert len(report) == 1 and "with baseline.decode_b1" in report[0]


def test_an_empty_cell_is_not_a_cell(tmp_path: Path) -> None:
    build(tmp_path, full(), name="100000")
    sides = full()
    sides["baseline"]["decode_b8"] = []
    build(tmp_path, sides, name="100001")
    report = arm(tmp_path)
    assert len(report) == 1 and "without baseline.decode_b8" in report[0]


def test_the_shape_most_records_read_is_the_one_judged(
    tmp_path: Path,
) -> None:
    build(tmp_path, full(), name="100000")
    sides = full()
    del sides["baseline"]["decode_b8"]
    build(tmp_path, sides, name="100001")
    build(tmp_path, sides, name="100002")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "with baseline.decode_b8" in report[0]
    assert "where 2 records read 3" in report[0]


def test_a_single_record_is_not_judged(tmp_path: Path) -> None:
    sides = full()
    del sides["baseline"]["decode_b8"]
    build(tmp_path, sides, name="100000")
    assert arm(tmp_path) == []


def test_two_sides_with_different_cells_are_one_reading(tmp_path: Path) -> None:
    sides = {
        "baseline": {"decode_b8": [sample()], "prefill_512": [sample()]},
        "candidate": {"decode_b8": [sample()]},
    }
    build(tmp_path, sides, name="100000")
    build(tmp_path, sides, name="100001")
    assert arm(tmp_path) == []


def test_a_case_that_is_not_a_list_is_not_judged(tmp_path: Path) -> None:
    sides = full()
    sides["baseline"]["decode_b8"] = {"out_tokens": 128}
    build(tmp_path, sides, name="100000")
    build(tmp_path, sides, name="100001")
    assert arm(tmp_path) == []


def test_a_side_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"baseline": [sample()]}, name="100000")
    build(tmp_path, full(), name="100001")
    assert arm(tmp_path) == []


def test_a_file_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, [], name="100000")
    build(tmp_path, full(), name="100001")
    assert arm(tmp_path) == []


def test_an_unreadable_file_is_skipped(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / "100000"
    base.mkdir(parents=True)
    (base / "raw.json").write_text("{not json", encoding="utf-8")
    build(tmp_path, full(), name="100001")
    assert arm(tmp_path) == []


def test_a_tree_without_a_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_the_common_cell_count_is_named(tmp_path: Path) -> None:
    build(tmp_path, full(), name="100000")
    sides = full()
    del sides["baseline"]["decode_b8"]
    build(tmp_path, sides, name="100001")
    assert "read 3 cells" in arm(tmp_path)[0]


def test_the_records_that_agree_are_counted(tmp_path: Path) -> None:
    build(tmp_path, full(), name="100000")
    build(tmp_path, full(), name="100002")
    sides = full()
    del sides["candidate"]["decode_b8"]
    build(tmp_path, sides, name="100001")
    assert "2 records read 4" in arm(tmp_path)[0]

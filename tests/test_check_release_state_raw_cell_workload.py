"""Every repetition in a raw cell emits the same number of tokens."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_raw_cell_measures_one_workload_in_every_repetition_unbound as arm,
)


def sample(tokens: object = 128, wall: float = 4.0) -> dict[str, object]:
    return {"out_tokens": tokens, "wall_s": wall, "out_tok_s": 32.0}


def build(tmp_path: Path, sides: dict[str, object], name: str = "203850") -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    (base / "raw.json").write_text(json.dumps(sides), encoding="utf-8")
    return tmp_path


def cells() -> dict[str, object]:
    return {
        "baseline": {"decode_b8": [sample(128), sample(128)],
                     "decode_b1": [sample(1), sample(1)]},
        "candidate": {"decode_b8": [sample(128), sample(128)],
                      "decode_b1": [sample(1), sample(1)]},
    }


def test_constant_cells_are_clean(tmp_path: Path) -> None:
    assert arm(build(tmp_path, cells())) == []


def test_one_short_repetition_is_flagged(tmp_path: Path) -> None:
    sides = cells()
    sides["candidate"]["decode_b8"] = [sample(128), sample(127)]
    report = arm(build(tmp_path, sides))
    assert len(report) == 1
    assert "203850" in report[0]
    assert "candidate.decode_b8" in report[0]
    assert "127, 128" in report[0]


def test_three_lengths_are_all_named(tmp_path: Path) -> None:
    sides = cells()
    sides["baseline"]["decode_b1"] = [sample(1), sample(2), sample(16)]
    report = arm(build(tmp_path, sides))
    assert len(report) == 1 and "1, 2, 16" in report[0]


def test_two_files_are_judged_separately(tmp_path: Path) -> None:
    build(tmp_path, cells(), name="100000")
    sides = cells()
    sides["baseline"]["decode_b8"] = [sample(128), sample(64)]
    build(tmp_path, sides, name="100001")
    report = arm(tmp_path)
    assert len(report) == 1 and "100001" in report[0]


def test_a_single_repetition_is_constant_with_itself(tmp_path: Path) -> None:
    sides = {"candidate": {"decode_b8": [sample(128)]}}
    assert arm(build(tmp_path, sides)) == []


def test_an_empty_cell_is_not_judged(tmp_path: Path) -> None:
    sides = cells()
    sides["candidate"]["decode_b1"] = []
    assert arm(build(tmp_path, sides)) == []


def test_a_case_that_is_not_a_list_is_not_judged(tmp_path: Path) -> None:
    sides = cells()
    sides["candidate"]["decode_b1"] = "one repetition"
    assert arm(build(tmp_path, sides)) == []


def test_a_side_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    sides = cells()
    sides["summary"] = ["not a side"]
    assert arm(build(tmp_path, sides)) == []


def test_a_missing_token_count_is_not_judged(tmp_path: Path) -> None:
    sides = {"candidate": {"decode_b8": [{"wall_s": 4.0}, {"wall_s": 4.1}]}}
    assert arm(build(tmp_path, sides)) == []


def test_a_boolean_token_count_is_not_a_count(tmp_path: Path) -> None:
    sides = cells()
    sides["baseline"]["decode_b8"] = [sample(True), sample(128)]
    assert arm(build(tmp_path, sides)) == []


def test_a_file_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / "203851"
    base.mkdir(parents=True, exist_ok=True)
    (base / "raw.json").write_text(json.dumps([128, 128]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_file_is_skipped(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / "203852"
    base.mkdir(parents=True, exist_ok=True)
    (base / "raw.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_record_with_no_cells_is_not_judged(tmp_path: Path) -> None:
    assert arm(build(tmp_path, {"baseline": {}, "candidate": {}})) == []


def test_a_tree_without_a_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_the_flag_names_its_own_directory(tmp_path: Path) -> None:
    sides = {"candidate": {"prefill_512": [sample(16), sample(32)]}}
    report = arm(build(tmp_path, sides, name="235500"))
    assert len(report) == 1 and "gates/235500" in report[0]

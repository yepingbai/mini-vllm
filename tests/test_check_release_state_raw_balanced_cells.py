"""A raw record reads every case-side cell the same number of times."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_raw_record_reads_every_case_the_same_number_of_times_unbound as arm,
)


def sample(index: int = 0) -> dict[str, object]:
    return {"out_tokens": 128, "wall_s": 4.0 + index, "out_tok_s": 32.0, "e2e_p50_ms": 4000.0}


def build(tmp_path: Path, sides: dict[str, object], name: str = "200457") -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    (base / "raw.json").write_text(json.dumps(sides), encoding="utf-8")
    return tmp_path


def balanced() -> dict[str, object]:
    return {
        "baseline": {"decode_b8": [sample(0), sample(1), sample(2)],
                     "decode_b1": [sample(0), sample(1), sample(2)]},
        "candidate": {"decode_b8": [sample(0), sample(1), sample(2)],
                      "decode_b1": [sample(0), sample(1), sample(2)]},
    }


def test_four_balanced_cells_are_clean(tmp_path: Path) -> None:
    assert arm(build(tmp_path, balanced())) == []


def test_one_short_cell_is_flagged(tmp_path: Path) -> None:
    sides = balanced()
    sides["candidate"]["decode_b1"] = [sample(0), sample(1)]
    report = arm(build(tmp_path, sides))
    assert len(report) == 1
    assert "200457" in report[0]
    assert "candidate.decode_b1=2" in report[0]
    assert "baseline.decode_b8=3" in report[0]


def test_one_long_cell_is_flagged(tmp_path: Path) -> None:
    sides = balanced()
    sides["baseline"]["decode_b8"] = [sample(0), sample(1), sample(2), sample(3)]
    report = arm(build(tmp_path, sides))
    assert len(report) == 1 and "baseline.decode_b8=4" in report[0]


def test_the_extremes_are_named_in_the_message(tmp_path: Path) -> None:
    sides = balanced()
    sides["baseline"]["decode_b8"] = [sample(0)]
    report = arm(build(tmp_path, sides))
    assert "measured 1 times and another 3 times" in report[0]


def test_two_files_are_judged_separately(tmp_path: Path) -> None:
    build(tmp_path, balanced(), name="100000")
    sides = balanced()
    sides["candidate"]["decode_b8"] = [sample(0)]
    build(tmp_path, sides, name="100001")
    report = arm(tmp_path)
    assert len(report) == 1 and "100001" in report[0]


def test_a_single_cell_is_balanced_with_itself(tmp_path: Path) -> None:
    sides = {"baseline": {"decode_b8": [sample(0), sample(1)]}}
    assert arm(build(tmp_path, sides)) == []


def test_an_empty_sample_list_is_not_judged(tmp_path: Path) -> None:
    sides = balanced()
    sides["candidate"]["decode_b1"] = []
    assert arm(build(tmp_path, sides)) == []


def test_a_case_that_is_not_a_list_is_not_judged(tmp_path: Path) -> None:
    sides = balanced()
    sides["candidate"]["decode_b1"] = "eight readings"
    assert arm(build(tmp_path, sides)) == []


def test_a_side_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    sides = balanced()
    sides["notes"] = ["a list, not a side"]
    assert arm(build(tmp_path, sides)) == []


def test_a_file_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / "200458"
    base.mkdir(parents=True, exist_ok=True)
    (base / "raw.json").write_text(json.dumps([1, 2]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_file_is_skipped(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / "200459"
    base.mkdir(parents=True, exist_ok=True)
    (base / "raw.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_record_with_no_cells_is_not_judged(tmp_path: Path) -> None:
    assert arm(build(tmp_path, {"baseline": {}, "candidate": {}})) == []


def test_a_tree_without_a_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_the_flag_names_its_own_directory(tmp_path: Path) -> None:
    sides = {"baseline": {"decode_b8": [sample(0), sample(1)],
                          "decode_b1": [sample(0)]}}
    report = arm(build(tmp_path, sides, name="234500"))
    assert len(report) == 1 and "gates/234500" in report[0]


def test_an_extra_cell_with_the_same_count_is_clean(tmp_path: Path) -> None:
    sides = balanced()
    sides["candidate"]["decode_b4"] = [sample(0), sample(1), sample(2)]
    assert arm(build(tmp_path, sides)) == []

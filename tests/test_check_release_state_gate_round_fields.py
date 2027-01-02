"""A gate round states the fields the other rounds state."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_gate_round_states_the_fields_its_siblings_state_unbound as arm,
)


def entry(round_: int = 1) -> dict[str, object]:
    return {
        "round": round_,
        "order": "ABBA",
        "start_order": "baseline-first",
        "decode_b1": 1.0,
        "decode_b8": 1.0,
        "prefill_512": 1.0,
        "perf_index": 1.0,
    }


def rounds() -> list[object]:
    return [entry(index + 1) for index in range(4)]


def build(tmp_path: Path, block: object, name: str = "014222") -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    (base / "comparison.json").write_text(
        json.dumps({"rounds": block}), encoding="utf-8"
    )
    return tmp_path


def test_the_same_fields_everywhere_are_clean(tmp_path: Path) -> None:
    build(tmp_path, rounds(), name="100000")
    build(tmp_path, rounds(), name="100001")
    assert arm(tmp_path) == []


def test_a_round_missing_a_field_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, rounds(), name="100000")
    broken = rounds()
    del broken[2]["perf_index"]
    build(tmp_path, broken, name="100001")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "without perf_index" in report[0]


def test_a_round_with_an_extra_field_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, rounds(), name="100000")
    broken = rounds()
    broken[0]["note"] = "x"
    build(tmp_path, broken, name="100001")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "with note" in report[0]


def test_the_round_that_disagrees_is_named(tmp_path: Path) -> None:
    build(tmp_path, rounds(), name="100000")
    broken = rounds()
    del broken[1]["start_order"]
    build(tmp_path, broken, name="100001")
    assert "100001#2" in arm(tmp_path)[0]


def test_the_majority_shape_is_the_one_judged(tmp_path: Path) -> None:
    build(tmp_path, rounds(), name="100000")
    build(tmp_path, rounds(), name="100002")
    broken = rounds()
    del broken[0]["round"]
    build(tmp_path, broken, name="100001")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "1 round(s)" in report[0]
    assert "where 11 rounds state 7" in report[0]


def test_a_lone_file_with_one_odd_round_is_flagged(tmp_path: Path) -> None:
    broken = rounds()
    del broken[3]["order"]
    build(tmp_path, broken, name="100001")
    assert len(arm(tmp_path)) == 1


def test_a_round_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, rounds(), name="100000")
    broken = rounds()
    broken[2] = 42.0
    build(tmp_path, broken, name="100001")
    assert arm(tmp_path) == []


def test_an_empty_round_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, rounds(), name="100000")
    broken = rounds()
    broken[1] = {}
    build(tmp_path, broken, name="100001")
    assert arm(tmp_path) == []


def test_rounds_that_are_not_a_list_are_not_judged(tmp_path: Path) -> None:
    build(tmp_path, rounds(), name="100000")
    build(tmp_path, {"round": 1}, name="100001")
    assert arm(tmp_path) == []


def test_a_file_without_rounds_is_not_judged(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / "100001"
    base.mkdir(parents=True, exist_ok=True)
    (base / "comparison.json").write_text(json.dumps({"perf_index": 1.0}), encoding="utf-8")
    build(tmp_path, rounds(), name="100000")
    assert arm(tmp_path) == []


def test_a_file_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / "100001"
    base.mkdir(parents=True, exist_ok=True)
    (base / "comparison.json").write_text(json.dumps([1, 2]), encoding="utf-8")
    build(tmp_path, rounds(), name="100000")
    assert arm(tmp_path) == []


def test_an_unreadable_file_is_skipped(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / "100002"
    base.mkdir(parents=True, exist_ok=True)
    (base / "comparison.json").write_text("{not json", encoding="utf-8")
    build(tmp_path, rounds(), name="100000")
    build(tmp_path, rounds(), name="100001")
    assert arm(tmp_path) == []


def test_a_tree_without_a_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_two_rounds_with_the_same_gap_are_one_finding(tmp_path: Path) -> None:
    build(tmp_path, rounds(), name="100000")
    build(tmp_path, rounds(), name="100002")
    broken = rounds()
    del broken[0]["round"]
    del broken[3]["round"]
    build(tmp_path, broken, name="100001")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "2 round(s)" in report[0]


def test_the_sibling_count_is_named(tmp_path: Path) -> None:
    build(tmp_path, rounds(), name="100000")
    broken = rounds()
    del broken[0]["round"]
    build(tmp_path, broken, name="100001")
    assert "state 6 fields" in arm(tmp_path)[0]

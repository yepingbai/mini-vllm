"""A gate round reports every case the gate measured."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_gate_round_reports_every_case_the_gate_measured_unbound as arm,
)


def entry(round_: int = 1, cases: tuple[str, ...] = ("decode_b1", "decode_b8", "prefill_512")) -> dict[str, object]:
    doc: dict[str, object] = {
        "round": round_,
        "order": "ABBA",
        "start_order": "baseline-first",
        "perf_index": 1.0,
    }
    for case in cases:
        doc[case] = 1.0
    return doc


def rounds(cases: tuple[str, ...] = ("decode_b1", "decode_b8", "prefill_512")) -> list[object]:
    return [entry(index + 1, cases) for index in range(4)]


def metrics() -> dict[str, object]:
    return {
        "decode_b1": {"baseline": {}},
        "decode_b8": {"baseline": {}},
        "prefill_512": {"baseline": {}},
    }


def build(tmp_path: Path, block: object, cases: object = None, name: str = "021221") -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    doc = {"rounds": block, "metrics": metrics() if cases is None else cases}
    (base / "comparison.json").write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def test_rounds_reporting_every_case_are_clean(tmp_path: Path) -> None:
    build(tmp_path, rounds(), name="100000")
    build(tmp_path, rounds(), name="100001")
    assert arm(tmp_path) == []


def test_a_round_missing_a_case_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, rounds(), name="100000")
    broken = rounds()
    del broken[2]["prefill_512"]
    build(tmp_path, broken, name="100001")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "without prefill_512" in report[0]


def test_a_round_with_an_unknown_case_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, rounds(), name="100000")
    broken = rounds()
    broken[0]["decode_b4"] = 1.0
    build(tmp_path, broken, name="100001")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "with decode_b4" in report[0]


def test_the_gate_and_round_are_named(tmp_path: Path) -> None:
    build(tmp_path, rounds(), name="100000")
    broken = rounds()
    del broken[1]["decode_b8"]
    build(tmp_path, broken, name="100002")
    assert "100002 round 2" in arm(tmp_path)[0]


def test_the_measured_case_count_is_named(tmp_path: Path) -> None:
    build(tmp_path, rounds(), name="100000")
    broken = rounds()
    del broken[0]["decode_b1"]
    build(tmp_path, broken, name="100001")
    assert "where the gate measured 3" in arm(tmp_path)[0]


def test_every_bad_round_is_a_finding(tmp_path: Path) -> None:
    build(tmp_path, rounds(), name="100000")
    broken = rounds()
    del broken[0]["decode_b1"]
    del broken[3]["prefill_512"]
    build(tmp_path, broken, name="100001")
    assert len(arm(tmp_path)) == 2


def test_a_round_stating_no_case_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, rounds(), name="100000")
    broken = rounds()
    broken[1] = {"round": 2, "order": "ABBA"}
    build(tmp_path, broken, name="100001")
    assert arm(tmp_path) == []


def test_a_round_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, rounds(), name="100000")
    broken = rounds()
    broken[2] = 42.0
    build(tmp_path, broken, name="100001")
    assert arm(tmp_path) == []


def test_rounds_that_are_not_a_list_are_not_judged(tmp_path: Path) -> None:
    build(tmp_path, rounds(), name="100000")
    build(tmp_path, {"round": 1}, name="100001")
    assert arm(tmp_path) == []


def test_a_metrics_block_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, rounds(), name="100000")
    build(tmp_path, rounds(), cases=[1, 2], name="100001")
    assert arm(tmp_path) == []


def test_an_empty_metrics_block_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, rounds(), name="100000")
    build(tmp_path, rounds(), cases={}, name="100001")
    assert arm(tmp_path) == []


def test_a_file_without_metrics_is_not_judged(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / "100001"
    base.mkdir(parents=True, exist_ok=True)
    (base / "comparison.json").write_text(json.dumps({"rounds": rounds()}), encoding="utf-8")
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

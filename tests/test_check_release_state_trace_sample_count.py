"""A gate's raw trace files as many repetitions as its comparison counts."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_gates_trace_files_the_repetitions_its_comparison_counts_unbound as arm,
)


def metrics(samples: object = 3) -> dict[str, object]:
    return {"decode_b8": {"baseline": {"samples": samples}, "candidate": {"samples": 3}}}


def trace(count: int = 3, case: str = "decode_b8") -> dict[str, object]:
    record = {"out_tokens": 128}
    return {
        "baseline": {case: [dict(record) for _ in range(count)]},
        "candidate": {case: [dict(record) for _ in range(count)]},
    }


def build(
    tmp_path: Path,
    block: object = None,
    raw: object = None,
    name: str = "024511",
    drop: str | None = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    if drop != "comparison":
        (base / "comparison.json").write_text(
            json.dumps({"metrics": metrics() if block is None else block}), encoding="utf-8"
        )
    if drop != "raw":
        (base / "raw.json").write_text(
            json.dumps(trace() if raw is None else raw), encoding="utf-8"
        )
    return tmp_path


def test_matching_counts_are_clean(tmp_path: Path) -> None:
    build(tmp_path, name="100000")
    build(tmp_path, name="100001")
    assert arm(tmp_path) == []


def test_a_trace_with_too_few_records_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, name="100000")
    raw = trace(3)
    raw["baseline"]["decode_b8"] = [{"out_tokens": 128}]
    build(tmp_path, raw=raw, name="100001")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "counts 3 sample(s) for decode_b8.baseline" in report[0]
    assert "files 1 record(s)" in report[0]


def test_a_trace_with_too_many_records_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, name="100000")
    build(tmp_path, block=metrics(5), name="100001")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "counts 5 sample(s)" in report[0]
    assert "files 3 record(s)" in report[0]


def test_the_gate_is_named(tmp_path: Path) -> None:
    build(tmp_path, name="100000")
    build(tmp_path, raw=trace(1), name="100002")
    assert "100002" in arm(tmp_path)[0]


def test_both_sides_are_read(tmp_path: Path) -> None:
    build(tmp_path, name="100000")
    raw = trace(3)
    raw["candidate"]["decode_b8"] = [{"out_tokens": 128}]
    build(tmp_path, raw=raw, name="100001")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "decode_b8.candidate" in report[0]


def test_a_sample_count_that_is_a_string_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, name="100000")
    build(tmp_path, block=metrics("3"), raw=trace(3), name="100001")
    assert arm(tmp_path) == []


def test_a_sample_count_that_is_a_bool_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, name="100000")
    build(tmp_path, block=metrics(True), raw=trace(3), name="100001")
    assert arm(tmp_path) == []


def test_a_side_the_trace_does_not_carry_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, name="100000")
    raw = trace(3)
    del raw["baseline"]
    build(tmp_path, raw=raw, name="100001")
    assert arm(tmp_path) == []


def test_a_case_the_trace_does_not_carry_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, name="100000")
    build(tmp_path, raw=trace(1, case="prefill_512"), name="100001")
    assert arm(tmp_path) == []


def test_an_empty_trace_cell_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, name="100000")
    raw = trace(3)
    raw["baseline"]["decode_b8"] = []
    build(tmp_path, raw=raw, name="100001")
    assert arm(tmp_path) == []


def test_a_trace_cell_that_is_not_a_list_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, name="100000")
    raw = trace(3)
    raw["baseline"]["decode_b8"] = 42.0
    build(tmp_path, raw=raw, name="100001")
    assert arm(tmp_path) == []


def test_a_gate_without_a_trace_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, drop="raw", name="100001")
    build(tmp_path, name="100000")
    assert arm(tmp_path) == []


def test_a_gate_without_a_comparison_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, drop="comparison", name="100001")
    build(tmp_path, name="100000")
    assert arm(tmp_path) == []


def test_a_file_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / "100001"
    base.mkdir(parents=True, exist_ok=True)
    (base / "comparison.json").write_text(json.dumps([1, 2]), encoding="utf-8")
    (base / "raw.json").write_text(json.dumps(trace(1)), encoding="utf-8")
    build(tmp_path, name="100000")
    assert arm(tmp_path) == []


def test_a_tree_without_a_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []

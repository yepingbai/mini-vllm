"""A raw trace's repetitions all measured a positive clock."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_raw_sample_measures_a_positive_clock_unbound as arm,
)

CASES = ("decode_b1", "decode_b8", "prefill_512")


def sample(clock: object = 1.25) -> dict[str, object]:
    return {"wall_s": clock, "out_tokens": 128}


def build(tmp_path: Path, samples: object = None, name: str = "074321", raw: object = None) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    payload = {"baseline": {case: [sample()] for case in CASES}}
    if samples is not None:
        payload = samples
    if raw is None:
        (base / "raw.json").write_text(json.dumps(payload), encoding="utf-8")
    else:
        (base / "raw.json").write_text(raw, encoding="utf-8")
    return tmp_path


def test_a_positive_clock_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_a_zero_clock_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, samples={"baseline": {"decode_b1": [sample(0.0)]}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "wall_s=0.0" in report[0]


def test_a_negative_clock_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, samples={"candidate": {"decode_b8": [sample(-0.5)]}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "wall_s=-0.5" in report[0]


def test_a_whole_second_clock_is_clean(tmp_path: Path) -> None:
    build(tmp_path, samples={"baseline": {"prefill_512": [sample(1)]}})
    assert arm(tmp_path) == []


def test_the_finding_names_the_sample_it_read(tmp_path: Path) -> None:
    build(tmp_path, samples={"baseline": {"decode_b8": [sample(1.0), sample(0.0)]}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "gates/074321/raw.json baseline.decode_b8[1]" in report[0]


def test_a_sample_without_a_clock_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, samples={"baseline": {"decode_b1": [{"out_tokens": 4}]}})
    assert arm(tmp_path) == []


def test_a_text_clock_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, samples={"baseline": {"decode_b1": [sample("1.25")]}})
    assert arm(tmp_path) == []


def test_a_boolean_clock_is_not_a_clock(tmp_path: Path) -> None:
    build(tmp_path, samples={"baseline": {"decode_b1": [sample(False)]}})
    assert arm(tmp_path) == []


def test_a_null_clock_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, samples={"baseline": {"decode_b1": [sample(None)]}})
    assert arm(tmp_path) == []


def test_a_side_that_is_not_a_mapping_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, samples={"baseline": [sample(0.0)]})
    assert arm(tmp_path) == []


def test_a_case_whose_samples_are_not_a_list_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, samples={"baseline": {"decode_b1": {"wall_s": 0.0}}})
    assert arm(tmp_path) == []


def test_a_sample_that_is_not_a_mapping_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, samples={"baseline": {"decode_b1": [sample(1.0), 3, None]}})
    assert arm(tmp_path) == []


def test_an_archive_without_a_gates_tree_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_unparseable_trace_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    assert arm(tmp_path) == []


def test_every_clockless_sample_of_every_run_is_reported(tmp_path: Path) -> None:
    build(tmp_path, samples={"baseline": {"decode_b1": [sample(0.0)]}}, name="074321")
    build(
        tmp_path,
        samples={
            "baseline": {"decode_b8": [sample(0.0), sample(1.0)]},
            "candidate": {"prefill_512": [sample(-2.0)]},
        },
        name="074322",
    )
    report = arm(tmp_path)
    assert len(report) == 3
    assert sum("gates/074321/" in line for line in report) == 1
    assert sum("gates/074322/" in line for line in report) == 2

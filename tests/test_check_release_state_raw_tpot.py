"""A per-token latency in a raw trace fits inside its own request."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_raw_sample_per_token_latency_fits_inside_its_request_unbound as arm,
)

CASES = ("decode_b1", "decode_b8", "prefill_512")


def sample(token: object = 4.0, whole: object = 120.0) -> dict[str, object]:
    return {"tpot_p50_ms": token, "e2e_p50_ms": whole}


def build(tmp_path: Path, samples: object = None, name: str = "070620", raw: object = None) -> Path:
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


def test_a_token_inside_its_request_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_equality_is_clean(tmp_path: Path) -> None:
    build(tmp_path, samples={"baseline": {"decode_b1": [sample(9.0, 9.0)]}})
    assert arm(tmp_path) == []


def test_a_token_longer_than_the_request_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, samples={"baseline": {"decode_b1": [sample(20.0, 12.0)]}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "20.0 ms per token" in report[0]
    assert "finishes in 12.0 ms" in report[0]


def test_the_finding_names_the_sample_it_read(tmp_path: Path) -> None:
    build(tmp_path, samples={"candidate": {"decode_b8": [sample(5.0, 5.0), sample(9.0, 3.0)]}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "gates/070620/raw.json candidate.decode_b8[1]" in report[0]


def test_a_sample_without_the_token_timing_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, samples={"baseline": {"decode_b1": [{"e2e_p50_ms": 12.0}]}})
    assert arm(tmp_path) == []


def test_a_sample_without_the_request_timing_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, samples={"baseline": {"decode_b1": [{"tpot_p50_ms": 9.0}]}})
    assert arm(tmp_path) == []


def test_a_boolean_token_timing_is_not_a_number(tmp_path: Path) -> None:
    build(tmp_path, samples={"baseline": {"decode_b1": [sample(True, 5.0)]}})
    assert arm(tmp_path) == []


def test_a_boolean_request_timing_is_not_a_number(tmp_path: Path) -> None:
    build(tmp_path, samples={"baseline": {"decode_b1": [sample(2.0, False)]}})
    assert arm(tmp_path) == []


def test_a_text_timing_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, samples={"baseline": {"decode_b1": [sample("4.0", 12.0)]}})
    assert arm(tmp_path) == []


def test_a_side_that_is_not_a_mapping_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, samples={"baseline": [sample(9.0, 1.0)]})
    assert arm(tmp_path) == []


def test_a_case_whose_samples_are_not_a_list_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, samples={"baseline": {"decode_b1": {"tpot_p50_ms": 9.0, "e2e_p50_ms": 1.0}}})
    assert arm(tmp_path) == []


def test_a_sample_that_is_not_a_mapping_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, samples={"baseline": {"decode_b1": [sample(1.0, 9.0), 3, None]}})
    assert arm(tmp_path) == []


def test_an_archive_without_a_gates_tree_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_unparseable_trace_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    assert arm(tmp_path) == []


def test_every_violating_sample_of_every_run_is_reported(tmp_path: Path) -> None:
    build(tmp_path, samples={"baseline": {"decode_b1": [sample(9.0, 1.0)]}}, name="070620")
    build(
        tmp_path,
        samples={
            "baseline": {"decode_b8": [sample(9.0, 2.0), sample(1.0, 2.0)]},
            "candidate": {"prefill_512": [sample(4.0, 3.0)]},
        },
        name="070621",
    )
    report = arm(tmp_path)
    assert len(report) == 3
    assert sum("gates/070620/" in line for line in report) == 1
    assert sum("gates/070621/" in line for line in report) == 2

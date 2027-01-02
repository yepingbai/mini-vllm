"""Tests for the baseline-passed arm: the baseline counts the suite the round before ran."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state as crs  # noqa: E402

arm = crs._a_baseline_passed_is_the_previous_round_suite_unbound


def write_suite(
    root: Path,
    run_id: str,
    files: object,
    passed: object,
    baseline: object = None,
    created_at: object = None,
) -> None:
    gates = root / "benchmarks" / "results" / "gates" / run_id
    gates.mkdir(parents=True, exist_ok=True)
    doc: dict = {"cycle": run_id}
    if files is not None:
        doc["files"] = files
    if passed is not None:
        doc["passed"] = passed
    if baseline is not None:
        doc["baseline"] = baseline
    (gates / "pytest.json").write_text(json.dumps(doc), encoding="utf-8")
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    row: dict = {"run_id": run_id}
    if created_at is not None:
        row["created_at"] = created_at
    (ledger / f"{run_id}.json").write_text(json.dumps(row), encoding="utf-8")


def test_a_baseline_of_the_previous_counts_is_silent(tmp_path: Path) -> None:
    write_suite(tmp_path, "104922", 594, 9166, created_at="2026-12-29T11:05:00+08:00")
    write_suite(
        tmp_path,
        "111048",
        595,
        9184,
        {"files": 594, "passed": 9166},
        created_at="2026-12-29T11:20:00+08:00",
    )
    assert arm(tmp_path) == []


def test_a_baseline_of_another_passing_count_is_reported(tmp_path: Path) -> None:
    write_suite(tmp_path, "104922", 594, 9166, created_at="2026-12-29T11:05:00+08:00")
    write_suite(
        tmp_path,
        "111048",
        595,
        9184,
        {"files": 594, "passed": 9160},
        created_at="2026-12-29T11:20:00+08:00",
    )
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "111048" in bad[0]
    assert "9160" in bad[0]
    assert "9166" in bad[0]


def test_the_earlier_passing_count_is_read_not_assumed(tmp_path: Path) -> None:
    write_suite(tmp_path, "104922", 594, 9170, created_at="2026-12-29T11:05:00+08:00")
    write_suite(
        tmp_path,
        "111048",
        595,
        9184,
        {"files": 594, "passed": 9166},
        created_at="2026-12-29T11:20:00+08:00",
    )
    assert len(arm(tmp_path)) == 1


def test_a_baseline_of_another_file_count_is_not_judged(tmp_path: Path) -> None:
    write_suite(tmp_path, "104922", 594, 9166, created_at="2026-12-29T11:05:00+08:00")
    write_suite(
        tmp_path,
        "111048",
        595,
        9184,
        {"files": 500, "passed": 1},
        created_at="2026-12-29T11:20:00+08:00",
    )
    assert arm(tmp_path) == []


def test_a_missing_baseline_is_skipped(tmp_path: Path) -> None:
    write_suite(tmp_path, "104922", 594, 9166, created_at="2026-12-29T11:05:00+08:00")
    write_suite(tmp_path, "111048", 595, 9184, created_at="2026-12-29T11:20:00+08:00")
    assert arm(tmp_path) == []


def test_a_baseline_without_a_passing_count_is_skipped(tmp_path: Path) -> None:
    write_suite(tmp_path, "104922", 594, 9166, created_at="2026-12-29T11:05:00+08:00")
    write_suite(
        tmp_path,
        "111048",
        595,
        9184,
        {"files": 594},
        created_at="2026-12-29T11:20:00+08:00",
    )
    assert arm(tmp_path) == []


def test_a_baseline_without_a_file_count_is_skipped(tmp_path: Path) -> None:
    write_suite(tmp_path, "104922", 594, 9166, created_at="2026-12-29T11:05:00+08:00")
    write_suite(
        tmp_path,
        "111048",
        595,
        9184,
        {"passed": 9160},
        created_at="2026-12-29T11:20:00+08:00",
    )
    assert arm(tmp_path) == []


def test_a_baseline_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    write_suite(tmp_path, "104922", 594, 9166, created_at="2026-12-29T11:05:00+08:00")
    write_suite(tmp_path, "111048", 595, 9184, 9166, created_at="2026-12-29T11:20:00+08:00")
    assert arm(tmp_path) == []


def test_a_boolean_baseline_count_is_skipped(tmp_path: Path) -> None:
    write_suite(tmp_path, "104922", 594, 9166, created_at="2026-12-29T11:05:00+08:00")
    write_suite(
        tmp_path,
        "111048",
        595,
        9184,
        {"files": 594, "passed": True},
        created_at="2026-12-29T11:20:00+08:00",
    )
    assert arm(tmp_path) == []


def test_an_earlier_round_without_a_passing_count_is_skipped(tmp_path: Path) -> None:
    write_suite(tmp_path, "104922", 594, None, created_at="2026-12-29T11:05:00+08:00")
    write_suite(
        tmp_path,
        "111048",
        595,
        9184,
        {"files": 594, "passed": 1},
        created_at="2026-12-29T11:20:00+08:00",
    )
    assert arm(tmp_path) == []


def test_the_first_round_in_clock_order_is_skipped(tmp_path: Path) -> None:
    write_suite(
        tmp_path,
        "104922",
        594,
        9166,
        {"files": 500, "passed": 1},
        created_at="2026-12-29T11:05:00+08:00",
    )
    assert arm(tmp_path) == []


def test_a_record_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "111048"
    gates.mkdir(parents=True)
    (gates / "pytest.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_clock_order_is_read_from_the_ledger_row(tmp_path: Path) -> None:
    write_suite(
        tmp_path,
        "200000",
        600,
        9200,
        {"files": 594, "passed": 9160},
        created_at="2026-12-29T11:30:00+08:00",
    )
    write_suite(tmp_path, "104922", 594, 9166, created_at="2026-12-29T11:05:00+08:00")
    assert len(arm(tmp_path)) == 1


def test_a_round_without_a_clock_stamp_is_read_last(tmp_path: Path) -> None:
    write_suite(tmp_path, "104922", 594, 9166)
    write_suite(
        tmp_path,
        "111048",
        595,
        9184,
        {"files": 594, "passed": 9160},
        created_at="2026-12-29T11:20:00+08:00",
    )
    # the unstamped round sorts last, so it is never read as an earlier suite
    assert arm(tmp_path) == []


def test_the_grandfathered_rounds_are_silent(tmp_path: Path) -> None:
    for run_id in ("000755", "082527", "130534", "215600"):
        write_suite(
            tmp_path,
            run_id,
            577,
            8850,
            {"files": 577, "passed": 1},
            created_at=f"2026-12-29T11:0{run_id[3]}5:00+08:00",
        )
        assert arm(tmp_path) == []
        for path in (tmp_path / "benchmarks").rglob("*.json"):
            path.unlink()
        for directory in sorted(
            (tmp_path / "benchmarks").rglob("*"), reverse=True
        ):
            if directory.is_dir():
                directory.rmdir()


def test_a_grandfathered_round_still_sets_the_next_expectation(tmp_path: Path) -> None:
    write_suite(tmp_path, "000755", 577, 8851, created_at="2026-12-29T11:05:00+08:00")
    write_suite(
        tmp_path,
        "111048",
        578,
        8870,
        {"files": 577, "passed": 8851},
        created_at="2026-12-29T11:20:00+08:00",
    )
    assert arm(tmp_path) == []


def test_the_growth_over_the_baseline_is_still_reported_once(tmp_path: Path) -> None:
    write_suite(tmp_path, "104922", 594, 9166, created_at="2026-12-29T11:05:00+08:00")
    write_suite(
        tmp_path,
        "111048",
        595,
        9184,
        {"files": 594, "passed": 9166},
        created_at="2026-12-29T11:20:00+08:00",
    )
    write_suite(
        tmp_path,
        "113259",
        596,
        9202,
        {"files": 595, "passed": 9184},
        created_at="2026-12-29T11:35:00+08:00",
    )
    assert arm(tmp_path) == []


def test_a_missing_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []

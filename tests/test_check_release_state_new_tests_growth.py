"""A record's integer new_tests must be the growth over its baseline."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _new_tests_counts_the_growth_over_its_own_baseline_unbound,
)


def build(tmp_path: Path, rows: dict[str, object]) -> Path:
    gates = tmp_path / "benchmarks" / "results" / "gates"
    for rel, doc in rows.items():
        path = gates / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def one(tmp_path: Path, doc: object) -> list[str]:
    return _new_tests_counts_the_growth_over_its_own_baseline_unbound(
        build(tmp_path, {"190209/pytest.json": doc})
    )


def test_a_matching_count_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"new_tests": 11, "passed": 7096, "baseline": {"passed": 7085}}) == []


def test_a_stale_count_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"new_tests": 0, "passed": 7096, "baseline": {"passed": 7085}})
    assert "states new_tests=0" in finding
    assert "grows by 11" in finding


def test_a_count_overstating_the_growth_is_flagged(tmp_path: Path) -> None:
    assert len(one(tmp_path, {"new_tests": 12, "passed": 7096, "baseline": {"passed": 7085}})) == 1


def test_no_growth_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"new_tests": 0, "passed": 7085, "baseline": {"passed": 7085}}) == []


def test_a_list_of_new_test_ids_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"new_tests": ["tests/test_x.py"], "passed": 1, "baseline": {"passed": 0}}) == []


def test_a_record_without_a_baseline_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"new_tests": 3, "passed": 9}) == []


def test_a_null_baseline_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"new_tests": 3, "passed": 9, "baseline": None}) == []


def test_a_non_integer_passed_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"new_tests": 3, "passed": "9", "baseline": {"passed": 6}}) == []


def test_a_boolean_count_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"new_tests": True, "passed": 9, "baseline": {"passed": 8}}) == []


def test_every_offending_record_is_reported(tmp_path: Path) -> None:
    root = build(
        tmp_path,
        {
            "190209/pytest.json": {"new_tests": 0, "passed": 10, "baseline": {"passed": 8}},
            "182836/pytest.json": {"new_tests": 11, "passed": 7096, "baseline": {"passed": 7085}},
            "175256/pytest.json": {"new_tests": 5, "passed": 20, "baseline": {"passed": 18}},
        },
    )
    assert len(_new_tests_counts_the_growth_over_its_own_baseline_unbound(root)) == 2


def test_the_finding_names_the_record(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"new_tests": 0, "passed": 10, "baseline": {"passed": 9}})
    assert finding.startswith("gates/190209/pytest.json")


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _new_tests_counts_the_growth_over_its_own_baseline_unbound(root) == []

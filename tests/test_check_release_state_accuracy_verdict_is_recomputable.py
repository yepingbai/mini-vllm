"""Tests for the accuracy verdict recomputation arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_accuracy_verdict_is_recomputable_from_its_own_tokens_unbound as arm,
)

GOOD = [1, 2, 3]
OTHER = [1, 2, 4]


def _case(cid: str, expected: list[int], actual: list[int], **extra: object) -> dict:
    equal = expected == actual
    first: int | None = None
    for index in range(min(len(expected), len(actual))):
        if expected[index] != actual[index]:
            first = index
            break
    if first is None and len(expected) != len(actual):
        first = min(len(expected), len(actual))
    case = {
        "id": cid,
        "expected_token_ids": expected,
        "actual_token_ids": actual,
        "exact": equal,
        "first_mismatch": first,
    }
    case.update(extra)
    return case


def _artifact(cases: list[dict], **extra: object) -> dict:
    total = len(cases)
    exact = sum(1 for c in cases if c.get("exact"))
    expected_total = sum(len(c["expected_token_ids"]) for c in cases)
    agreed = sum(
        sum(1 for a, b in zip(c["expected_token_ids"], c["actual_token_ids"]) if a == b)
        for c in cases
    )
    doc = {
        "mode": "exact",
        "cases": cases,
        "total": total,
        "exact": exact,
        "token_agreement": (agreed / expected_total) if expected_total else 1.0,
        "passed": exact == total,
    }
    doc.update(extra)
    return doc


def _write(root: Path, doc: object, name: str = "010101") -> None:
    gates = root / "benchmarks" / "results" / "gates" / name
    gates.mkdir(parents=True, exist_ok=True)
    (gates / "accuracy.json").write_text(json.dumps(doc), encoding="utf-8")


def _clean() -> dict:
    return _artifact([_case("acc-01", GOOD, GOOD), _case("acc-02", GOOD, GOOD)])


def test_no_artifacts_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_consistent_artifact_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, _clean())
    assert arm(tmp_path) == []


def test_a_mismatching_case_that_is_reported_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, _artifact([_case("acc-01", GOOD, GOOD), _case("acc-02", GOOD, OTHER)]))
    assert arm(tmp_path) == []


def test_a_case_marked_exact_over_differing_tokens_is_reported(tmp_path: Path) -> None:
    doc = _artifact([_case("acc-01", GOOD, GOOD)])
    doc["cases"][0]["actual_token_ids"] = OTHER
    doc["cases"][0]["first_mismatch"] = 2
    _write(tmp_path, doc)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "exact" in rows[0]


def test_a_first_mismatch_that_is_null_over_differing_tokens_is_reported(
    tmp_path: Path,
) -> None:
    doc = _artifact([_case("acc-01", GOOD, OTHER)])
    doc["cases"][0]["first_mismatch"] = None
    _write(tmp_path, doc)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "first_mismatch" in rows[0]


def test_a_first_mismatch_at_the_wrong_index_is_reported(tmp_path: Path) -> None:
    doc = _artifact([_case("acc-01", GOOD, OTHER)])
    doc["cases"][0]["first_mismatch"] = 0
    _write(tmp_path, doc)
    assert len(arm(tmp_path)) == 1


def test_a_total_that_is_not_the_case_count_is_reported(tmp_path: Path) -> None:
    doc = _clean()
    doc["total"] = 12
    _write(tmp_path, doc)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "total" in rows[0]


def test_an_exact_count_that_is_not_the_matching_cases_is_reported(tmp_path: Path) -> None:
    doc = _artifact([_case("acc-01", GOOD, GOOD), _case("acc-02", GOOD, OTHER)])
    doc["exact"] = 2
    doc["passed"] = True
    _write(tmp_path, doc)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "exact is 2" in rows[0]


def test_a_token_agreement_over_inflated_is_reported(tmp_path: Path) -> None:
    doc = _artifact([_case("acc-01", GOOD, OTHER)])
    doc["token_agreement"] = 1.0
    _write(tmp_path, doc)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "token_agreement" in rows[0]


def test_a_passed_verdict_over_a_mismatch_is_reported(tmp_path: Path) -> None:
    doc = _artifact([_case("acc-01", GOOD, GOOD), _case("acc-02", GOOD, OTHER)])
    doc["exact"] = 1
    doc["passed"] = True
    _write(tmp_path, doc)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "passed is True" in rows[0]


def test_a_passed_false_over_full_agreement_is_reported(tmp_path: Path) -> None:
    doc = _clean()
    doc["passed"] = False
    _write(tmp_path, doc)
    assert len(arm(tmp_path)) == 1


def test_the_length_mismatch_index_is_the_shorter_length(tmp_path: Path) -> None:
    doc = _artifact([_case("acc-01", GOOD, GOOD + [9])])
    doc["cases"][0]["first_mismatch"] = 3
    _write(tmp_path, doc)
    assert arm(tmp_path) == []
    doc["cases"][0]["first_mismatch"] = None
    _write(tmp_path, doc)
    assert len(arm(tmp_path)) == 1


def test_a_non_exact_mode_is_out_of_scope(tmp_path: Path) -> None:
    doc = _clean()
    doc["mode"] = "prefix"
    doc["total"] = 99
    _write(tmp_path, doc)
    assert arm(tmp_path) == []


def test_an_artifact_without_cases_is_out_of_scope(tmp_path: Path) -> None:
    doc = _clean()
    doc["cases"] = []
    doc["total"] = 99
    _write(tmp_path, doc)
    assert arm(tmp_path) == []


def test_a_case_without_token_lists_is_out_of_scope(tmp_path: Path) -> None:
    doc = _clean()
    doc["cases"].append({"id": "acc-03"})
    _write(tmp_path, doc)
    assert arm(tmp_path) == []


def test_tokens_that_are_not_integers_are_out_of_scope(tmp_path: Path) -> None:
    doc = _clean()
    doc["cases"][0]["actual_token_ids"] = ["1", "2", "3"]
    _write(tmp_path, doc)
    assert arm(tmp_path) == []


def test_absent_aggregates_are_not_judged(tmp_path: Path) -> None:
    _write(tmp_path, {"mode": "exact", "cases": [_case("acc-01", GOOD, OTHER)]})
    assert arm(tmp_path) == []


def test_an_artifact_that_is_not_json_is_out_of_scope(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "010101"
    gates.mkdir(parents=True)
    (gates / "accuracy.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_artifact_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path, _clean(), name="010101")
    doc = _clean()
    doc["total"] = 5
    _write(tmp_path, doc, name="010102")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010102" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_accuracy_verdict_is_recomputable_from_its_own_tokens_unbound(root)" in text
    assert "bad_gate_accuracy_verdict_is_recomputable_from_its_own_tokens" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "an accuracy artifact's verdict is not what its own tokens produce" in text

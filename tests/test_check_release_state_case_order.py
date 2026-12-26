"""A gate files its case blocks in the order it configured them."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_gate_files_its_cases_in_the_order_it_configured_them_unbound as arm,
)


def build(
    tmp_path: Path,
    cases: object = None,
    metrics: object = None,
    name: str = "043838",
    drop: str | None = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    if drop != "comparison":
        payload = {
            "config": {"cases": ["decode_b1", "decode_b8", "prefill_512"] if cases is None else cases},
            "metrics": {
                "decode_b1": {"baseline": {}},
                "decode_b8": {"baseline": {}},
                "prefill_512": {"baseline": {}},
            } if metrics is None else metrics,
        }
        (base / "comparison.json").write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def test_matching_order_is_clean(tmp_path: Path) -> None:
    build(tmp_path, name="100000")
    build(tmp_path, name="100001")
    assert arm(tmp_path) == []


def test_two_swapped_cases_are_flagged(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b8": {}, "decode_b1": {}, "prefill_512": {}}, name="100000")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "files its cases in ['decode_b8', 'decode_b1', 'prefill_512']" in report[0]
    assert "configured ['decode_b1', 'decode_b8', 'prefill_512']" in report[0]


def test_a_rotation_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b8": {}, "prefill_512": {}, "decode_b1": {}}, name="100000")
    assert len(arm(tmp_path)) == 1


def test_two_gates_are_two_findings(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b8": {}, "decode_b1": {}, "prefill_512": {}}, name="100000")
    build(tmp_path, cases=["decode_b8", "decode_b1"], metrics={"decode_b1": {}, "decode_b8": {}}, name="100001")
    assert len(arm(tmp_path)) == 2


def test_a_single_configured_case_is_clean(tmp_path: Path) -> None:
    build(tmp_path, cases=["decode_b8"], metrics={"decode_b8": {}}, name="100000")
    assert arm(tmp_path) == []


def test_a_set_mismatch_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b1": {}, "decode_b8": {}}, name="100000")
    assert arm(tmp_path) == []


def test_an_extra_filed_case_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b1": {}, "decode_b8": {}, "prefill_512": {}, "x": {}}, name="100000")
    assert arm(tmp_path) == []


def test_a_missing_config_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, cases=None, name="100000", drop="comparison")
    base = tmp_path / "benchmarks" / "results" / "gates" / "100001"
    base.mkdir(parents=True)
    (base / "comparison.json").write_text(json.dumps({"metrics": {"decode_b1": {}}}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_empty_case_list_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, cases=[], metrics={}, name="100000")
    assert arm(tmp_path) == []


def test_a_case_list_that_is_not_a_list_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, cases="decode_b1", name="100000")
    assert arm(tmp_path) == []


def test_a_non_string_case_name_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, cases=[1, 2, 3], name="100000")
    assert arm(tmp_path) == []


def test_metrics_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, metrics=["decode_b1"], name="100000")
    assert arm(tmp_path) == []


def test_a_gate_without_a_comparison_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, name="100000", drop="comparison")
    assert arm(tmp_path) == []


def test_a_missing_gates_tree_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_the_report_names_both_orders(tmp_path: Path) -> None:
    build(tmp_path, cases=["decode_b8", "decode_b1"], metrics={"decode_b1": {}, "decode_b8": {}}, name="100000")
    text = arm(tmp_path)[0]
    assert text.startswith("gates/100000/comparison.json files its cases in")
    assert "but configured" in text

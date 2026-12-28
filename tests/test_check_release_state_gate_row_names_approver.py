"""A gate row that records an approval names who gave it."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_gate_row_names_the_approver_it_ran_under_unbound as arm,
)

RUN = "122541"


def build(
    tmp_path: Path,
    doc: object = None,
    run_id: str = RUN,
    raw: str | None = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (base / "no_gate.json").write_text(raw, encoding="utf-8")
        return tmp_path
    if doc is None:
        doc = {"approval": {"approval": "APPROVED", "approved_by": "tl"}, "run_id": run_id}
    (base / "no_gate.json").write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def test_a_row_that_names_its_approver_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_a_blank_approver_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, doc={"approval": {"approved_by": ""}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert RUN in report[0]


def test_whitespace_is_not_a_name(tmp_path: Path) -> None:
    build(tmp_path, doc={"approval": {"approved_by": "   "}})
    assert len(arm(tmp_path)) == 1


def test_a_null_approver_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, doc={"approval": {"approved_by": None}})
    assert len(arm(tmp_path)) == 1


def test_a_numeric_approver_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, doc={"approval": {"approved_by": 3}})
    assert len(arm(tmp_path)) == 1


def test_a_list_approver_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, doc={"approval": {"approved_by": ["tl"]}})
    assert len(arm(tmp_path)) == 1


def test_a_mapping_approver_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, doc={"approval": {"approved_by": {"name": "tl"}}})
    assert len(arm(tmp_path)) == 1


def test_a_row_without_an_approval_block_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, doc={"run_id": RUN, "decision": "rejected"})
    assert arm(tmp_path) == []


def test_an_approval_that_is_not_a_mapping_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, doc={"approval": "APPROVED"})
    assert arm(tmp_path) == []


def test_an_approval_without_the_key_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, doc={"approval": {"approval": "APPROVED", "one_variable": True}})
    assert arm(tmp_path) == []


def test_a_row_that_is_not_json_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, raw="{oops")
    assert arm(tmp_path) == []


def test_a_row_that_is_not_a_mapping_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, raw="[]")
    assert arm(tmp_path) == []


def test_only_the_row_that_breaks_is_named(tmp_path: Path) -> None:
    build(tmp_path)
    build(tmp_path, run_id="122542", doc={"approval": {"approved_by": ""}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert report[0].startswith("122542")


def test_the_message_carries_the_value_it_found(tmp_path: Path) -> None:
    build(tmp_path, doc={"approval": {"approved_by": ""}})
    assert "''" in arm(tmp_path)[0]


def test_a_tree_with_no_gates_is_clean(tmp_path: Path) -> None:
    (tmp_path / "benchmarks").mkdir(parents=True, exist_ok=True)
    assert arm(tmp_path) == []

"""Tests for the decision schema-version arm: version 1 is the only one."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state as crs  # noqa: E402

arm = crs._a_decision_declares_the_schema_its_readers_implement_unbound


def write_decision(root: Path, run_id: str, doc: object) -> Path:
    gates = root / "benchmarks" / "results" / "gates" / run_id
    gates.mkdir(parents=True, exist_ok=True)
    path = gates / "proposals_decision.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def test_version_one_is_silent(tmp_path: Path) -> None:
    write_decision(tmp_path, "060945", {"schema_version": 1, "filed": []})
    assert arm(tmp_path) == []


def test_version_two_is_reported(tmp_path: Path) -> None:
    write_decision(tmp_path, "060945", {"schema_version": 2})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "060945" in bad[0]
    assert "2" in bad[0]


def test_version_zero_is_reported(tmp_path: Path) -> None:
    write_decision(tmp_path, "060945", {"schema_version": 0})
    assert len(arm(tmp_path)) == 1


def test_a_large_version_is_reported(tmp_path: Path) -> None:
    write_decision(tmp_path, "060945", {"schema_version": 41})
    assert len(arm(tmp_path)) == 1


def test_a_missing_version_is_silent(tmp_path: Path) -> None:
    write_decision(tmp_path, "060945", {"filed": []})
    assert arm(tmp_path) == []


def test_a_text_version_is_skipped(tmp_path: Path) -> None:
    write_decision(tmp_path, "060945", {"schema_version": "1"})
    assert arm(tmp_path) == []


def test_a_text_version_two_is_skipped(tmp_path: Path) -> None:
    write_decision(tmp_path, "060945", {"schema_version": "2"})
    assert arm(tmp_path) == []


def test_a_boolean_version_is_skipped(tmp_path: Path) -> None:
    write_decision(tmp_path, "060945", {"schema_version": True})
    assert arm(tmp_path) == []


def test_a_null_version_is_skipped(tmp_path: Path) -> None:
    write_decision(tmp_path, "060945", {"schema_version": None})
    assert arm(tmp_path) == []


def test_a_non_object_decision_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "060945"
    gates.mkdir(parents=True)
    (gates / "proposals_decision.json").write_text("[1]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_missing_gates_tree_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_every_decision_is_read(tmp_path: Path) -> None:
    write_decision(tmp_path, "060945", {"schema_version": 1})
    write_decision(tmp_path, "054317", {"schema_version": 1})
    assert arm(tmp_path) == []


def test_a_bad_decision_beside_a_good_one_is_reported_once(tmp_path: Path) -> None:
    write_decision(tmp_path, "060945", {"schema_version": 1})
    write_decision(tmp_path, "054317", {"schema_version": 3})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "054317" in bad[0]


def test_two_bad_decisions_are_reported_separately(tmp_path: Path) -> None:
    write_decision(tmp_path, "060945", {"schema_version": 2})
    write_decision(tmp_path, "054317", {"schema_version": 9})
    bad = arm(tmp_path)
    assert len(bad) == 2
    assert any("060945" in b for b in bad)
    assert any("054317" in b for b in bad)


def test_the_report_names_the_decision_file(tmp_path: Path) -> None:
    write_decision(tmp_path, "060945", {"schema_version": 7})
    assert "proposals_decision.json" in arm(tmp_path)[0]


def test_a_proposals_record_is_not_judged(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "060945"
    gates.mkdir(parents=True)
    (gates / "proposals.json").write_text(json.dumps({"schema_version": 5}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_float_version_is_skipped(tmp_path: Path) -> None:
    write_decision(tmp_path, "060945", {"schema_version": 1.0})
    assert arm(tmp_path) == []


def test_the_arm_is_wired_into_the_report(tmp_path: Path) -> None:
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    wire = "    bad_a_decision_declares_the_schema_its_readers_implement = _a_decision_declares_the_schema_its_readers_implement_unbound(root)\n"
    assert source.count(wire) == 1
    assert (
        "not bad_a_decision_declares_the_schema_its_readers_implement, "
        '"a decision declares a schema version no reader implements'
    ) in source

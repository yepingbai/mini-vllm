"""A decision's landed file list must name files the tree still holds."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_landed_files_are_files_the_tree_holds_unbound"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_release_state"] = module
    spec.loader.exec_module(module)
    return module


def _round(root: Path, run: str, files) -> Path:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    doc = {"approved": {"id": f"{run}-p1", "landed": {"files": files}}}
    (gate / "proposals_decision.json").write_text(json.dumps(doc), encoding="utf-8")
    return root


def _file(root: Path, name: str = "scripts/check_release_state.py") -> None:
    target = root / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("# landed\n", encoding="utf-8")


def test_a_landed_file_the_tree_holds_is_green(checked, tmp_path):
    _file(tmp_path)
    _round(tmp_path, "194950", ["scripts/check_release_state.py"])
    assert checked._landed_files_are_files_the_tree_holds_unbound(tmp_path) == []


def test_every_held_file_in_a_long_list_is_green(checked, tmp_path):
    _file(tmp_path, "scripts/check_release_state.py")
    _file(tmp_path, "docs/CYCLE_RUNBOOK.md")
    _file(tmp_path, "tests/test_one.py")
    _round(
        tmp_path,
        "194950",
        ["scripts/check_release_state.py", "docs/CYCLE_RUNBOOK.md", "tests/test_one.py"],
    )
    assert checked._landed_files_are_files_the_tree_holds_unbound(tmp_path) == []


def test_a_missing_landed_file_is_reported(checked, tmp_path):
    _round(tmp_path, "194950", ["tests/test_gone.py"])
    findings = checked._landed_files_are_files_the_tree_holds_unbound(tmp_path)
    assert len(findings) == 1
    assert "194950" in findings[0]
    assert "tests/test_gone.py" in findings[0]


def test_each_missing_file_is_reported_once(checked, tmp_path):
    _file(tmp_path)
    _round(
        tmp_path,
        "194950",
        ["tests/test_gone.py", "scripts/check_release_state.py", "tests/test_also_gone.py"],
    )
    findings = checked._landed_files_are_files_the_tree_holds_unbound(tmp_path)
    assert len(findings) == 2
    assert "test_gone.py" in findings[0]
    assert "test_also_gone.py" in findings[1]


def test_a_landed_directory_is_not_a_file(checked, tmp_path):
    (tmp_path / "tests").mkdir(parents=True, exist_ok=True)
    _round(tmp_path, "194950", ["tests"])
    findings = checked._landed_files_are_files_the_tree_holds_unbound(tmp_path)
    assert len(findings) == 1


def test_a_grandfathered_round_is_not_judged(checked, tmp_path):
    _round(tmp_path, "213804", ["tests/test_gone.py"])
    assert checked._landed_files_are_files_the_tree_holds_unbound(tmp_path) == []


def test_an_empty_landed_list_is_not_judged(checked, tmp_path):
    _round(tmp_path, "194950", [])
    assert checked._landed_files_are_files_the_tree_holds_unbound(tmp_path) == []


def test_an_absolute_landed_path_is_reported(checked, tmp_path):
    _round(tmp_path, "194950", ["/etc/hostname"])
    findings = checked._landed_files_are_files_the_tree_holds_unbound(tmp_path)
    assert len(findings) == 1
    assert "outside the tree" in findings[0]


def test_a_blank_entry_is_skipped(checked, tmp_path):
    _round(tmp_path, "194950", ["   ", "tests/test_gone.py"])
    findings = checked._landed_files_are_files_the_tree_holds_unbound(tmp_path)
    assert len(findings) == 1
    assert "test_gone.py" in findings[0]


def test_a_decision_without_an_approval_is_not_judged(checked, tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "194950"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals_decision.json").write_text(
        json.dumps({"run_id": "194950", "tl_signoff": "APPROVED"}), encoding="utf-8"
    )
    assert checked._landed_files_are_files_the_tree_holds_unbound(tmp_path) == []


def test_a_decision_without_a_landed_block_is_not_judged(checked, tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "194950"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals_decision.json").write_text(
        json.dumps({"approved": {"id": "194950-p1"}}), encoding="utf-8"
    )
    assert checked._landed_files_are_files_the_tree_holds_unbound(tmp_path) == []


def test_a_decision_that_is_not_an_object_is_not_judged(checked, tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "194950"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals_decision.json").write_text(json.dumps(["194950"]), encoding="utf-8")
    assert checked._landed_files_are_files_the_tree_holds_unbound(tmp_path) == []


def test_the_real_archive_still_passes(checked):
    assert checked._landed_files_are_files_the_tree_holds_unbound(ROOT) == []

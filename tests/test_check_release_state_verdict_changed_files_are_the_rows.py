"""Tests for the arm that keeps a verdict's changed files on its ledger row."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_verdict_changed_files_are_the_rows_unbound"


def _module():
    spec = importlib.util.spec_from_file_location(
        "release_state_under_test", ROOT / "scripts" / "check_release_state.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def arm():
    return getattr(_module(), ARM)


def _row(**kw):
    base = {
        "run_id": "111111",
        "gate_artifact": "benchmarks/results/gates/111111/no_gate.json",
        "changed_files": ["scripts/check_release_state.py", "tests/test_x.py"],
    }
    base.update(kw)
    return base


def _verdict(**kw):
    base = {"changed_files": ["scripts/check_release_state.py"]}
    base.update(kw)
    return base


def _tree(tmp_path: Path, run: str = "111111", row=None, verdict=None) -> Path:
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    if row is not None:
        (ledger / f"{run}.json").write_text(json.dumps(row), encoding="utf-8")
    if verdict is not None:
        (gate / "no_gate.json").write_text(json.dumps(verdict), encoding="utf-8")
    return tmp_path


def test_a_declared_file_is_silent(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row(), verdict=_verdict())) == []


def test_a_row_may_declare_more_than_the_verdict(arm, tmp_path):
    # the row also names the derived artifacts publish rewrote
    root = _tree(tmp_path, row=_row(changed_files=["a.py", "b.py", "registry.json"]),
                 verdict=_verdict(changed_files=["a.py"]))
    assert arm(root) == []


def test_an_undeclared_file_breaks(arm, tmp_path):
    root = _tree(tmp_path, row=_row(changed_files=["a.py"]),
                 verdict=_verdict(changed_files=["a.py", "b.py"]))
    bad = arm(root)
    assert len(bad) == 1 and "111111" in bad[0]


def test_the_break_names_the_round_and_the_missing_path(arm, tmp_path):
    root = _tree(tmp_path, row=_row(changed_files=["a.py"]),
                 verdict=_verdict(changed_files=["a.py", "b.py"]))
    bad = arm(root)[0]
    assert "111111" in bad and "b.py" in bad and "1 changed file(s)" in bad


def test_every_undeclared_file_is_counted(arm, tmp_path):
    root = _tree(tmp_path, row=_row(changed_files=["a.py"]),
                 verdict=_verdict(changed_files=["a.py", "b.py", "c.py"]))
    assert "2 changed file(s)" in arm(root)[0]


def test_a_path_named_twice_on_the_row_is_still_declared(arm, tmp_path):
    root = _tree(tmp_path, row=_row(changed_files=["a.py", "a.py", "b.py"]),
                 verdict=_verdict(changed_files=["a.py", "b.py"]))
    assert arm(root) == []


def test_a_directory_without_a_ledger_is_silent(arm, tmp_path):
    (tmp_path / "benchmarks").mkdir()
    assert arm(tmp_path) == []


def test_a_row_without_a_pointer_is_skipped(arm, tmp_path):
    row = _row()
    del row["gate_artifact"]
    assert arm(_tree(tmp_path, row=row, verdict=_verdict(changed_files=["b.py"]))) == []


def test_a_row_without_a_list_is_skipped(arm, tmp_path):
    row = _row()
    del row["changed_files"]
    assert arm(_tree(tmp_path, row=row, verdict=_verdict(changed_files=["b.py"]))) == []


def test_an_empty_row_list_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row(changed_files=[]),
                     verdict=_verdict(changed_files=["b.py"]))) == []


def test_a_verdict_that_is_absent_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row())) == []


def test_a_verdict_without_a_list_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row(), verdict={"kind": "no_gate"})) == []


def test_an_empty_verdict_list_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row(changed_files=["a.py"]),
                     verdict=_verdict(changed_files=[]))) == []


def test_a_list_that_is_not_a_list_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row(changed_files="a.py"),
                     verdict=_verdict(changed_files=["b.py"]))) == []


def test_non_string_entries_are_not_paths(arm, tmp_path):
    root = _tree(tmp_path, row=_row(changed_files=["a.py"]),
                 verdict=_verdict(changed_files=["a.py", 7, None]))
    assert arm(root) == []


def test_a_foreign_receipt_round_is_grandfathered(arm, tmp_path):
    root = _tree(tmp_path, run="160133",
                 row=_row(run_id="160133",
                          gate_artifact="benchmarks/results/gates/160133/no_gate.json",
                          changed_files=["a.py"]),
                 verdict=_verdict(changed_files=["a.py", "elsewhere.py"]))
    assert arm(root) == []


def test_the_arm_is_wired_both_ways_and_carries_its_message(arm, tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "    bad_verdict_changed_files_are_the_rows = _verdict_changed_files_are_the_rows_unbound(root)\n" in source
    assert "a verdict declares changed files its row does not: " in source
    assert _module().VERDICT_CHANGED_GRANDFATHERED >= {"160133", "162206", "163340", "231113"}
    assert arm(_tree(tmp_path, row=_row(), verdict=_verdict())) == []

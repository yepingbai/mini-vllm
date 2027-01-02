"""A ledger row's ``cycle`` names the run its file is filed under."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_ledger_row_cycle_names_its_own_run_unbound"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _root(tmp_path: Path) -> Path:
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    return tmp_path


def _row(root: Path, stem: str, payload: dict) -> None:
    (root / "benchmarks" / "ledger" / f"{stem}.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )


def test_a_row_naming_its_own_run_is_not_reported(checked, tmp_path):
    root = _root(tmp_path)
    _row(root, "111111", {"run_id": "111111", "cycle": "111111"})
    assert checked._ledger_row_cycle_names_its_own_run_unbound(root) == []


def test_a_row_naming_another_run_is_reported(checked, tmp_path):
    root = _root(tmp_path)
    _row(root, "111111", {"run_id": "111111", "cycle": "222222"})
    findings = checked._ledger_row_cycle_names_its_own_run_unbound(root)
    assert len(findings) == 1
    assert "111111" in findings[0] and "222222" in findings[0]


def test_an_integer_cycle_that_denotes_the_run_agrees(checked, tmp_path):
    root = _root(tmp_path)
    _row(root, "111111", {"cycle": 111111})
    assert checked._ledger_row_cycle_names_its_own_run_unbound(root) == []


def test_a_row_without_a_cycle_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _row(root, "111111", {"run_id": "111111"})
    assert checked._ledger_row_cycle_names_its_own_run_unbound(root) == []


def test_a_null_cycle_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _row(root, "111111", {"cycle": None})
    assert checked._ledger_row_cycle_names_its_own_run_unbound(root) == []


def test_a_blank_cycle_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _row(root, "111111", {"cycle": "   "})
    assert checked._ledger_row_cycle_names_its_own_run_unbound(root) == []


def test_a_boolean_cycle_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _row(root, "111111", {"cycle": True})
    assert checked._ledger_row_cycle_names_its_own_run_unbound(root) == []


def test_a_container_cycle_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _row(root, "111111", {"cycle": ["111111"]})
    assert checked._ledger_row_cycle_names_its_own_run_unbound(root) == []


def test_an_unreadable_row_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    (root / "benchmarks" / "ledger" / "111111.json").write_text("{not json", encoding="utf-8")
    assert checked._ledger_row_cycle_names_its_own_run_unbound(root) == []


def test_a_missing_ledger_tree_is_not_judged(checked, tmp_path):
    assert checked._ledger_row_cycle_names_its_own_run_unbound(tmp_path) == []


def test_the_archive_itself_reports_nothing(checked):
    assert checked._ledger_row_cycle_names_its_own_run_unbound(ROOT) == []


def test_it_is_wired_into_the_run():
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "= " + ARM + "(root)" in source
    assert "a ledger row names a cycle its file is not filed under: " in source


def test_the_docstring_states_what_it_measured():
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    start = source.index(f"def {ARM}")
    body = source[start : start + 2200]
    assert "Read one relation per row" in body
    assert "Measured: 251 of the 1750 rows" in body
    assert "Not judged" in body

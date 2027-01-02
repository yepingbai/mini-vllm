"""Tests for the arm that files every run-shaped gate directory under a ledger row."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_gate_dirs_are_rows_the_ledger_files_unbound"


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


def _tree(tmp_path: Path, dirs=(), rows=()) -> Path:
    for name in dirs:
        (tmp_path / "benchmarks" / "results" / "gates" / name).mkdir(parents=True, exist_ok=True)
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    for name in rows:
        (ledger / f"{name}.json").write_text("{}", encoding="utf-8")
    (tmp_path / "benchmarks" / "results" / "gates").mkdir(parents=True, exist_ok=True)
    return tmp_path


def test_a_filed_run_is_silent(arm, tmp_path):
    assert arm(_tree(tmp_path, dirs=["111111"], rows=["111111"])) == []


def test_a_run_without_a_row_is_named(arm, tmp_path):
    found = arm(_tree(tmp_path, dirs=["111111"]))
    assert len(found) == 1
    assert "benchmarks/results/gates/111111/" in found[0]


def test_a_retry_directory_is_judged_like_its_run(arm, tmp_path):
    found = arm(_tree(tmp_path, dirs=["111111-r1"]))
    assert len(found) == 1
    assert "111111-r1" in found[0]


def test_a_multi_digit_retry_suffix_is_judged(arm, tmp_path):
    found = arm(_tree(tmp_path, dirs=["111111-r12"]))
    assert len(found) == 1


def test_a_calibration_directory_is_not_a_run(arm, tmp_path):
    assert arm(_tree(tmp_path, dirs=["aa_calibration"])) == []


def test_a_directory_that_is_not_six_digits_is_not_a_run(arm, tmp_path):
    assert arm(_tree(tmp_path, dirs=["11111", "1111111", ".tmp"])) == []


def test_no_gate_directory_is_silent(arm, tmp_path):
    assert arm(tmp_path) == []


def test_no_ledger_directory_is_silent(arm, tmp_path):
    (tmp_path / "benchmarks" / "results" / "gates" / "111111").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_row_file_of_any_content_files_the_run(arm, tmp_path):
    root = _tree(tmp_path, dirs=["111111"])
    (root / "benchmarks" / "ledger" / "111111.json").write_text("not json", encoding="utf-8")
    assert arm(root) == []


def test_every_unfiled_run_is_reported_in_order(arm, tmp_path):
    found = arm(_tree(tmp_path, dirs=["222222", "111111", "333333"], rows=["333333"]))
    assert len(found) == 2
    assert "111111" in found[0]
    assert "222222" in found[1]


def test_the_message_says_the_ledger_does_not_file_it(arm, tmp_path):
    assert "the ledger does not file" in arm(_tree(tmp_path, dirs=["111111"]))[0]


def test_a_run_directory_beside_a_fixture_is_still_judged(arm, tmp_path):
    found = arm(_tree(tmp_path, dirs=["aa_calibration", "111111"]))
    assert len(found) == 1
    assert "111111" in found[0]


def test_children_inside_a_run_directory_are_not_runs(arm, tmp_path):
    root = _tree(tmp_path, dirs=["111111"], rows=["111111"])
    (root / "benchmarks" / "results" / "gates" / "111111" / "figs").mkdir(parents=True)
    assert arm(root) == []


def test_a_run_row_must_be_a_file_not_a_directory(arm, tmp_path):
    root = _tree(tmp_path, dirs=["111111"])
    (root / "benchmarks" / "ledger" / "111111.json").mkdir(parents=True)
    assert len(arm(root)) == 1


def test_the_arm_is_wired_into_the_gate_list(arm):
    text = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    name = "bad_gate_dirs_are_rows_the_ledger_files"
    assert text.count(f"{name} = {ARM}(root)") == 1
    assert text.count(f'"; ".join({name})') == 1


def test_the_archive_is_green_under_this_arm(arm):
    assert arm(ROOT) == []


def test_the_duplicate_reader_is_gone(arm):
    text = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "pytest_suite_names_files_the_archive_holds" not in text

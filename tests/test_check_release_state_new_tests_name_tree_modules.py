"""Arm 586: a pytest record's added-tests list names modules the tree holds."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

CHECKER = Path(__file__).resolve().parents[1] / "scripts/check_release_state.py"


@pytest.fixture(scope="module")
def arm():
    spec = importlib.util.spec_from_file_location("checker_under_test", CHECKER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module._a_new_tests_list_names_modules_the_tree_holds_unbound


def _tree(tmp_path: Path, modules=("tests/test_one.py",), record=None, raw=None) -> Path:
    for name in modules:
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("def test_x():\n    assert True\n", encoding="utf-8")
    if raw is not None or record is not None:
        gate = tmp_path / "benchmarks/results/gates/000001"
        gate.mkdir(parents=True, exist_ok=True)
        (gate / "pytest.json").write_text(
            raw if raw is not None else json.dumps(record), encoding="utf-8"
        )
    return tmp_path


def test_a_named_module_the_tree_holds_passes(arm, tmp_path):
    root = _tree(tmp_path, record={"new_tests_this_cycle": ["tests/test_one.py::test_x"]})
    assert arm(root) == []


def test_a_named_module_the_tree_lacks_breaks(arm, tmp_path):
    root = _tree(tmp_path, record={"new_tests_this_cycle": ["tests/test_gone.py::test_x"]})
    bad = arm(root)
    assert len(bad) == 1
    assert "tests/test_gone.py" in bad[0]
    assert "gates/000001/pytest.json" in bad[0]


def test_the_break_names_the_run_it_was_read_from(arm, tmp_path):
    root = _tree(tmp_path, record={"new_tests_this_cycle": ["tests/test_gone.py"]})
    assert "gates/000001/pytest.json:" in arm(root)[0]


def test_a_case_count_after_the_path_is_read_through(arm, tmp_path):
    root = _tree(tmp_path, record={"new_tests_this_cycle": ["tests/test_one.py (20)"]})
    assert arm(root) == []


def test_a_case_count_after_a_path_the_tree_lacks_still_breaks(arm, tmp_path):
    root = _tree(tmp_path, record={"new_tests_this_cycle": ["tests/test_gone.py (20)"]})
    assert "tests/test_gone.py" in arm(root)[0]


def test_an_entry_naming_no_module_breaks(arm, tmp_path):
    root = _tree(tmp_path, record={"new_tests_this_cycle": ["test_x"]})
    assert len(arm(root)) == 1


def test_every_bad_entry_is_reported(arm, tmp_path):
    root = _tree(
        tmp_path,
        record={"new_tests_this_cycle": ["tests/a.py", "tests/b.py", "tests/test_one.py"]},
    )
    assert len(arm(root)) == 2


def test_a_record_without_the_list_is_not_judged(arm, tmp_path):
    root = _tree(tmp_path, record={"new_tests": 18})
    assert arm(root) == []


def test_a_list_that_is_not_a_list_is_not_judged(arm, tmp_path):
    root = _tree(tmp_path, record={"new_tests_this_cycle": 18})
    assert arm(root) == []


def test_an_entry_that_is_not_a_string_is_not_judged(arm, tmp_path):
    root = _tree(tmp_path, record={"new_tests_this_cycle": [["tests/test_gone.py"]]})
    assert arm(root) == []


def test_an_empty_list_is_not_judged(arm, tmp_path):
    root = _tree(tmp_path, record={"new_tests_this_cycle": []})
    assert arm(root) == []


def test_a_body_that_is_not_an_object_is_not_judged(arm, tmp_path):
    root = _tree(tmp_path, raw="[]")
    assert arm(root) == []


def test_a_body_that_is_not_json_is_not_judged(arm, tmp_path):
    root = _tree(tmp_path, raw="{not json")
    assert arm(root) == []


def test_a_tree_without_gates_reports_nothing(arm, tmp_path):
    assert arm(tmp_path) == []


def test_reading_twice_gives_the_same_answer(arm, tmp_path):
    root = _tree(tmp_path, record={"new_tests_this_cycle": ["tests/test_gone.py"]})
    assert arm(root) == arm(root)


def test_the_arm_is_pinned_to_the_pytest_family(arm, tmp_path):
    root = _tree(tmp_path, record={"new_tests_this_cycle": ["tests/test_gone.py"]})
    gate = root / "benchmarks/results/gates/000002"
    gate.mkdir(parents=True)
    (gate / "pytest.json").write_text(
        json.dumps({"new_tests_this_cycle": ["tests/other_gone.py"]}), encoding="utf-8"
    )
    bad = arm(root)
    assert len(bad) == 2
    assert "gates/000002/pytest.json" in bad[1]


def test_the_path_the_arm_reports_is_the_one_it_read(arm, tmp_path):
    root = _tree(tmp_path, modules=("tests/test_held.py",),
                 record={"new_tests_this_cycle": ["tests/test_held.py", "tests/test_gone.py"]})
    assert "tests/test_gone.py" in arm(root)[0]


def test_the_arm_reads_the_real_tree_clean(arm):
    root = Path(__file__).resolve().parents[1]
    assert arm(root) == []

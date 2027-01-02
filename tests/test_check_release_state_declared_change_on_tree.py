"""Arm 592: a declared change outside the timed path is a path the tree holds."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

CHECKER = Path(__file__).resolve().parents[1] / "scripts/check_release_state.py"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location("checker_under_test", CHECKER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def arm(checked):
    return checked._a_declared_change_is_a_path_the_tree_holds_unbound


def _tree(tmp_path: Path, listed, run="000001", held=("scripts/index_page.py",)):
    for name in held:
        target = tmp_path / name
        if "." in name.rsplit("/", 1)[-1]:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("x = 1\n", encoding="utf-8")
        else:
            target.mkdir(parents=True, exist_ok=True)
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "timed_path_proof.json").write_text(
        json.dumps({"changed_outside_timed_path": listed}), encoding="utf-8"
    )
    return tmp_path


def test_a_changed_module_on_the_tree_passes(arm, tmp_path):
    assert arm(_tree(tmp_path, ["scripts/index_page.py"])) == []


def test_a_changed_directory_on_the_tree_passes(arm, tmp_path):
    assert arm(_tree(tmp_path, ["benchmarks/results/gates/000001"])) == []


def test_an_empty_list_passes(arm, tmp_path):
    assert arm(_tree(tmp_path, [])) == []


def test_a_path_the_tree_lacks_breaks(arm, tmp_path):
    bad = arm(_tree(tmp_path, ["tests/test_gone.py"]))
    assert len(bad) == 1
    assert "tests/test_gone.py" in bad[0]
    assert "nothing can open" in bad[0]


def test_the_break_names_the_run_and_file_it_was_read_from(arm, tmp_path):
    root = _tree(tmp_path, ["tests/test_gone.py"])
    assert "gates/000001/timed_path_proof.json" in arm(root)[0]


def test_every_missing_path_is_reported(arm, tmp_path):
    root = _tree(tmp_path, ["tests/a.py", "tests/b.py", "scripts/index_page.py"])
    assert len(arm(root)) == 2


def test_a_proof_without_the_list_is_not_judged(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates/000001"
    gate.mkdir(parents=True)
    (gate / "timed_path_proof.json").write_text(json.dumps({"timed_path_untouched": True}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_value_that_is_not_a_list_is_not_judged(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates/000001"
    gate.mkdir(parents=True)
    (gate / "timed_path_proof.json").write_text(
        json.dumps({"changed_outside_timed_path": "tests/test_gone.py"}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_an_entry_that_is_not_a_string_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, [["tests/test_gone.py"]])) == []


def test_a_body_that_is_not_an_object_is_not_judged(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates/000001"
    gate.mkdir(parents=True)
    (gate / "timed_path_proof.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_body_that_is_not_json_is_not_judged(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates/000001"
    gate.mkdir(parents=True)
    (gate / "timed_path_proof.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_tree_without_gates_reports_nothing(arm, tmp_path):
    assert arm(tmp_path) == []


def test_reading_twice_gives_the_same_answer(arm, tmp_path):
    root = _tree(tmp_path, ["tests/test_gone.py"])
    assert arm(root) == arm(root)


def test_a_clean_proof_beside_a_breaking_one_is_not_reported(arm, tmp_path):
    clean = tmp_path / "benchmarks/results/gates/000002"
    clean.mkdir(parents=True)
    (clean / "timed_path_proof.json").write_text(
        json.dumps({"changed_outside_timed_path": ["scripts/index_page.py"]}), encoding="utf-8"
    )
    root = _tree(tmp_path, ["tests/test_gone.py"])
    bad = arm(root)
    assert len(bad) == 1 and "gates/000001/" in bad[0]


def test_the_grandfathered_run_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, ["tests/test_gone.py"], run="123951")
    assert arm(root) == []


def test_the_grandfather_set_holds_the_known_record(checked):
    assert "123951" in checked.CHANGED_OUTSIDE_TIMED_PATH_GRANDFATHERED


def test_a_grandfathered_run_does_not_excuse_another(arm, tmp_path):
    root = _tree(tmp_path, ["tests/test_gone.py"], run="123952")
    assert len(arm(root)) == 1


def test_the_arm_reads_the_real_tree_clean(arm):
    assert arm(Path(__file__).resolve().parents[1]) == []

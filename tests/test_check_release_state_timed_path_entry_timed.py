"""Arm 595: a file a proof puts on the timed path is one the gate times."""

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
    return checked._a_timed_path_entry_is_a_file_the_gate_times_unbound


def _tree(tmp_path: Path, listed, run="000001", held=("mini_vllm/layers/layernorm.py", "benchmarks/bench_gate.py")):
    for name in held:
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("x = 1\n", encoding="utf-8")
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "timed_path_proof.json").write_text(
        json.dumps({"timed_path_files": listed}), encoding="utf-8"
    )
    return tmp_path


def test_a_module_under_mini_vllm_passes(arm, tmp_path):
    assert arm(_tree(tmp_path, ["mini_vllm/layers/layernorm.py"])) == []


def test_the_gate_driver_passes(arm, tmp_path):
    assert arm(_tree(tmp_path, ["benchmarks/bench_gate.py"])) == []


def test_an_empty_list_passes(arm, tmp_path):
    assert arm(_tree(tmp_path, [])) == []


def test_a_file_the_tree_lacks_breaks(arm, tmp_path):
    bad = arm(_tree(tmp_path, ["mini_vllm/layers/gone.py"]))
    assert len(bad) == 1 and "the tree holds no such file" in bad[0]


def test_a_file_off_the_timed_path_breaks(arm, tmp_path):
    root = _tree(tmp_path, ["docs/CYCLE_RUNBOOK.md"], held=("docs/CYCLE_RUNBOOK.md",))
    bad = arm(root)
    assert len(bad) == 1 and "does not time that path" in bad[0]


def test_the_break_names_the_run_and_file(arm, tmp_path):
    root = _tree(tmp_path, ["docs/CYCLE_RUNBOOK.md"], held=("docs/CYCLE_RUNBOOK.md",))
    assert "gates/000001/timed_path_proof.json" in arm(root)[0]


def test_the_break_names_the_entry(arm, tmp_path):
    root = _tree(tmp_path, ["docs/CYCLE_RUNBOOK.md"], held=("docs/CYCLE_RUNBOOK.md",))
    assert "docs/CYCLE_RUNBOOK.md" in arm(root)[0]


def test_every_off_path_entry_is_reported(arm, tmp_path):
    root = _tree(
        tmp_path,
        ["docs/a.md", "tests/test_b.py", "mini_vllm/layers/layernorm.py"],
        held=("docs/a.md", "tests/test_b.py", "mini_vllm/layers/layernorm.py", "benchmarks/bench_gate.py"),
    )
    assert len(arm(root)) == 2


def test_a_missing_entry_is_not_also_reported_as_off_path(arm, tmp_path):
    bad = arm(_tree(tmp_path, ["mini_vllm/layers/gone.py"]))
    assert len(bad) == 1 and "does not time that path" not in bad[0]


def test_a_root_name_is_not_matched_by_prefix(arm, tmp_path):
    root = _tree(tmp_path, ["mini_vllm_notes/x.md"], held=("mini_vllm_notes/x.md",))
    assert len(arm(root)) == 1


def test_a_proof_without_the_list_is_not_judged(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates/000001"
    gate.mkdir(parents=True)
    (gate / "timed_path_proof.json").write_text(json.dumps({"timed_path_untouched": True}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_value_that_is_not_a_list_is_not_judged(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates/000001"
    gate.mkdir(parents=True)
    (gate / "timed_path_proof.json").write_text(json.dumps({"timed_path_files": "mini_vllm/x.py"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_entry_that_is_not_a_string_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, [["mini_vllm/x.py"]])) == []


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


def test_a_clean_proof_beside_a_breaking_one_is_not_reported(arm, tmp_path):
    clean = tmp_path / "benchmarks/results/gates/000002"
    clean.mkdir(parents=True)
    (clean / "timed_path_proof.json").write_text(json.dumps({"timed_path_files": ["benchmarks/bench_gate.py"]}), encoding="utf-8")
    root = _tree(
        tmp_path,
        ["docs/CYCLE_RUNBOOK.md"],
        held=("docs/CYCLE_RUNBOOK.md", "benchmarks/bench_gate.py"),
    )
    bad = arm(root)
    assert len(bad) == 1 and "gates/000001/" in bad[0]


def test_the_arm_reads_the_real_tree_clean(arm):
    assert arm(Path(__file__).resolve().parents[1]) == []

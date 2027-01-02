"""A verdict's probe dir is filed under the verdict's own round."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_verdict_probe_dir_is_filed_under_its_own_round_unbound"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_release_state"] = module
    spec.loader.exec_module(module)
    return module


def _verdict(root: Path, run: str, probe, *, name: str = "no_gate.json") -> None:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    record = {} if probe is None else {"probe_dir": probe}
    (gate / name).write_text(json.dumps(record), encoding="utf-8")


def test_a_probe_dir_under_its_own_round_is_green(checked, tmp_path):
    _verdict(tmp_path, "120000", "/data/home/x/dsh_output/120000")
    assert checked._verdict_probe_dir_is_filed_under_its_own_round_unbound(tmp_path) == []


def test_a_subdirectory_of_the_rounds_probe_dir_is_green(checked, tmp_path):
    _verdict(tmp_path, "004142", "/data/home/x/dsh_output/004142/outputs")
    assert checked._verdict_probe_dir_is_filed_under_its_own_round_unbound(tmp_path) == []


def test_a_relative_probe_dir_is_read_the_same_way(checked, tmp_path):
    _verdict(tmp_path, "120000", "dsh_output/120000/probe")
    assert checked._verdict_probe_dir_is_filed_under_its_own_round_unbound(tmp_path) == []


def test_another_rounds_probe_dir_is_reported(checked, tmp_path):
    _verdict(tmp_path, "120000", "/data/home/x/dsh_output/130000")
    findings = checked._verdict_probe_dir_is_filed_under_its_own_round_unbound(tmp_path)
    assert len(findings) == 1
    assert "130000" in findings[0] and "120000" in findings[0]


def test_a_gate_artifact_is_judged_like_a_verdict(checked, tmp_path):
    _verdict(tmp_path, "120000", "/data/home/x/dsh_output/130000", name="gate.json")
    assert len(checked._verdict_probe_dir_is_filed_under_its_own_round_unbound(tmp_path)) == 1


def test_the_last_run_component_is_the_anchor(checked, tmp_path):
    _verdict(tmp_path, "120000", "/data/home/x/dsh_output/120000/run/130000")
    assert len(checked._verdict_probe_dir_is_filed_under_its_own_round_unbound(tmp_path)) == 1


def test_a_missing_probe_dir_is_not_judged(checked, tmp_path):
    _verdict(tmp_path, "120000", None)
    assert checked._verdict_probe_dir_is_filed_under_its_own_round_unbound(tmp_path) == []


def test_a_blank_probe_dir_is_not_judged(checked, tmp_path):
    _verdict(tmp_path, "120000", "   ")
    assert checked._verdict_probe_dir_is_filed_under_its_own_round_unbound(tmp_path) == []


def test_a_non_string_probe_dir_is_not_judged(checked, tmp_path):
    _verdict(tmp_path, "120000", 12)
    assert checked._verdict_probe_dir_is_filed_under_its_own_round_unbound(tmp_path) == []


def test_a_path_without_a_run_component_is_not_judged(checked, tmp_path):
    _verdict(tmp_path, "120000", "/data/home/x/dsh_output/probe")
    assert checked._verdict_probe_dir_is_filed_under_its_own_round_unbound(tmp_path) == []


def test_a_five_digit_component_is_not_a_run_id(checked, tmp_path):
    _verdict(tmp_path, "120000", "/data/home/x/dsh_output/13000")
    assert checked._verdict_probe_dir_is_filed_under_its_own_round_unbound(tmp_path) == []


def test_an_unreadable_verdict_is_not_judged(checked, tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "120000"
    gate.mkdir(parents=True)
    (gate / "no_gate.json").write_text("{not json", encoding="utf-8")
    assert checked._verdict_probe_dir_is_filed_under_its_own_round_unbound(tmp_path) == []


def test_a_tree_without_gates_is_not_reported(checked, tmp_path):
    assert checked._verdict_probe_dir_is_filed_under_its_own_round_unbound(tmp_path) == []

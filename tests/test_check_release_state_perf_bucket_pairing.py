"""Arm 598: a perf bucket that reports one end of its ratio reports both."""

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
    return checked._a_perf_bucket_reports_both_ends_of_its_ratio_unbound


def _record(tmp_path: Path, perf, run="000001", name="gate.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps({"perf": perf}), encoding="utf-8")
    return tmp_path


def test_a_paired_bucket_passes(arm, tmp_path):
    root = _record(tmp_path, {"decode_b8": {"baseline_tok_s": 78.76, "candidate_tok_s": 79.1}})
    assert arm(root) == []


def test_two_paired_buckets_pass(arm, tmp_path):
    root = _record(tmp_path, {
        "decode_b8": {"baseline_tok_s": 78.76, "candidate_tok_s": 79.1},
        "decode_b1": {"baseline_tok_s": 120.0, "candidate_tok_s": 121.0},
    })
    assert arm(root) == []


def test_an_empty_perf_passes(arm, tmp_path):
    assert arm(_record(tmp_path, {})) == []


def test_a_candidate_without_a_baseline_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, {"decode_b8": {"candidate_tok_s": 79.1}}))
    assert len(bad) == 1 and "one end of the ratio" in bad[0]


def test_a_baseline_without_a_candidate_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, {"decode_b8": {"baseline_tok_s": 78.76}}))
    assert len(bad) == 1 and "baseline_tok_s" in bad[0]


def test_the_break_names_the_bucket(arm, tmp_path):
    root = _record(tmp_path, {"prefill_512": {"candidate_tok_s": 1.0}})
    assert "perf.prefill_512" in arm(root)[0]


def test_the_break_names_the_missing_field(arm, tmp_path):
    root = _record(tmp_path, {"prefill_512": {"candidate_tok_s": 1.0}})
    assert "baseline_tok_s" in arm(root)[0]


def test_the_break_names_the_run_and_file(arm, tmp_path):
    root = _record(tmp_path, {"decode_b8": {"candidate_tok_s": 1.0}})
    assert "gates/000001/gate.json" in arm(root)[0]


def test_every_unpaired_bucket_is_reported(arm, tmp_path):
    root = _record(tmp_path, {
        "decode_b8": {"candidate_tok_s": 1.0},
        "decode_b1": {"baseline_tok_s": 2.0},
        "prefill_512": {"baseline_tok_s": 3.0, "candidate_tok_s": 4.0},
    })
    assert len(arm(root)) == 2


def test_a_bucket_with_neither_end_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, {"decode_b8": {"median_tok_s": 78.0}})) == []


def test_a_bucket_that_is_not_an_object_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, {"decode_b8": [78.76]})) == []


def test_a_perf_that_is_not_an_object_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, [78.76])) == []


def test_a_record_without_perf_is_not_judged(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates/000001"
    gate.mkdir(parents=True)
    (gate / "gate.json").write_text(json.dumps({"decision": "rejected"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_body_that_is_not_an_object_is_not_judged(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates/000001"
    gate.mkdir(parents=True)
    (gate / "gate.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_gate_named_file_is_read(arm, tmp_path):
    _record(tmp_path, {"decode_b8": {"candidate_tok_s": 1.0}}, run="000002", name="gate_result.json")
    assert len(arm(tmp_path)) == 1


def test_a_clean_record_beside_a_breaking_one_is_not_reported(arm, tmp_path):
    _record(tmp_path, {"decode_b8": {"baseline_tok_s": 1.0, "candidate_tok_s": 2.0}}, run="000002")
    root = _record(tmp_path, {"decode_b8": {"candidate_tok_s": 1.0}}, run="000001")
    bad = arm(root)
    assert len(bad) == 1 and "gates/000001/" in bad[0]


def test_a_tree_without_gates_reports_nothing(arm, tmp_path):
    assert arm(tmp_path) == []


def test_the_arm_reads_the_real_tree_clean(arm):
    assert arm(Path(__file__).resolve().parents[1]) == []

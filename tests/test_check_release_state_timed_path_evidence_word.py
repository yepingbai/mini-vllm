"""Arm 603: a timed-path claim that carries evidence carries a word."""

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
    return checked._a_timed_path_claim_that_carries_evidence_carries_a_word_unbound


def _record(tmp_path: Path, payload, run="000001", name="gate.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def test_a_word_evidence_passes(arm, tmp_path):
    root = _record(tmp_path, {"timed_path_evidence": "git diff --stat lists only docs/"})
    assert arm(root) == []


def test_a_claim_without_evidence_passes(arm, tmp_path):
    assert arm(_record(tmp_path, {"timed_path_untouched": True})) == []


def test_a_nested_evidence_passes(arm, tmp_path):
    root = _record(tmp_path, {"proof": {"timed_path_evidence": "no engine file moved"}})
    assert arm(root) == []


def test_evidence_in_a_list_is_read(arm, tmp_path):
    root = _record(tmp_path, {"claims": [{"timed_path_evidence": "no engine file moved"}]})
    assert arm(root) == []


def test_an_empty_evidence_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, {"timed_path_evidence": ""}))
    assert len(bad) == 1 and "000001/gate.json" in bad[0]


def test_a_blank_evidence_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, {"timed_path_evidence": "   "}))
    assert len(bad) == 1 and "not a word" in bad[0]


def test_a_null_evidence_breaks(arm, tmp_path):
    assert len(arm(_record(tmp_path, {"timed_path_evidence": None}))) == 1


def test_a_numeric_evidence_breaks(arm, tmp_path):
    assert len(arm(_record(tmp_path, {"timed_path_evidence": 0}))) == 1


def test_a_list_evidence_breaks(arm, tmp_path):
    assert len(arm(_record(tmp_path, {"timed_path_evidence": ["a"]}))) == 1


def test_a_document_that_is_not_an_object_is_skipped(arm, tmp_path):
    root = _record(tmp_path, ["timed_path_evidence"])
    assert arm(root) == []


def test_a_missing_gates_directory_passes(arm, tmp_path):
    assert arm(tmp_path) == []


def test_two_records_with_empty_evidence_are_both_reported(arm, tmp_path):
    _record(tmp_path, {"timed_path_evidence": ""})
    _record(tmp_path, {"timed_path_evidence": ""}, run="000002")
    assert len(arm(tmp_path)) == 2


def test_other_json_files_are_read_too(arm, tmp_path):
    bad = arm(_record(tmp_path, {"timed_path_evidence": ""}, name="no_gate.json"))
    assert len(bad) == 1


def test_an_untouched_claim_beside_empty_evidence_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, {"timed_path_untouched": True, "timed_path_evidence": ""}))
    assert len(bad) == 1


def test_an_untouched_claim_beside_words_passes(arm, tmp_path):
    root = _record(tmp_path, {"timed_path_untouched": True, "timed_path_evidence": "diff lists only docs/"})
    assert arm(root) == []


def test_a_false_claim_beside_words_passes(arm, tmp_path):
    root = _record(tmp_path, {"timed_path_untouched": False, "timed_path_evidence": "layernorm moved"})
    assert arm(root) == []


def test_a_non_boolean_claim_is_not_read(arm, tmp_path):
    root = _record(tmp_path, {"timed_path_untouched": "yes", "timed_path_evidence": "diff lists only docs/"})
    assert arm(root) == []


def test_a_nested_non_object_with_the_key_is_skipped(arm, tmp_path):
    root = _record(tmp_path, {"notes": [1, 2, {"timed_path_evidence": "no engine file moved"}]})
    assert arm(root) == []

"""A round's pytest record must not report a skipped test."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_slice_record_skips_no_test_unbound"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_release_state"] = module
    spec.loader.exec_module(module)
    return module


def _record(root: Path, run: str, record) -> Path:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    text = record if isinstance(record, str) else json.dumps(record)
    (gate / "pytest.json").write_text(text, encoding="utf-8")
    return root


def test_a_slice_that_skipped_nothing_is_green(checked, tmp_path):
    _record(tmp_path, "175429", {"run_id": "175429", "passed": 6455, "skipped": 0})
    assert checked._slice_record_skips_no_test_unbound(tmp_path) == []


def test_a_slice_that_skipped_a_test_is_reported(checked, tmp_path):
    _record(tmp_path, "175429", {"run_id": "175429", "passed": 6455, "skipped": 2})
    findings = checked._slice_record_skips_no_test_unbound(tmp_path)
    assert len(findings) == 1
    assert "175429" in findings[0] and "2 skipped" in findings[0]


def test_a_record_without_the_count_is_not_judged(checked, tmp_path):
    _record(tmp_path, "175429", {"run_id": "175429", "passed": 6455})
    assert checked._slice_record_skips_no_test_unbound(tmp_path) == []


def test_a_boolean_count_is_not_judged(checked, tmp_path):
    _record(tmp_path, "175429", {"run_id": "175429", "skipped": True})
    assert checked._slice_record_skips_no_test_unbound(tmp_path) == []


def test_a_false_count_is_not_a_skip(checked, tmp_path):
    _record(tmp_path, "175429", {"run_id": "175429", "skipped": False})
    assert checked._slice_record_skips_no_test_unbound(tmp_path) == []


def test_a_string_count_is_not_judged(checked, tmp_path):
    _record(tmp_path, "175429", {"run_id": "175429", "skipped": "0"})
    assert checked._slice_record_skips_no_test_unbound(tmp_path) == []


def test_a_null_count_is_not_judged(checked, tmp_path):
    _record(tmp_path, "175429", {"run_id": "175429", "skipped": None})
    assert checked._slice_record_skips_no_test_unbound(tmp_path) == []


def test_a_negative_count_is_reported(checked, tmp_path):
    _record(tmp_path, "175429", {"run_id": "175429", "skipped": -1})
    assert len(checked._slice_record_skips_no_test_unbound(tmp_path)) == 1


def test_two_rounds_are_judged_on_their_own(checked, tmp_path):
    _record(tmp_path, "175429", {"skipped": 0})
    _record(tmp_path, "175500", {"skipped": 1})
    findings = checked._slice_record_skips_no_test_unbound(tmp_path)
    assert len(findings) == 1 and "175500" in findings[0]


def test_a_file_that_will_not_parse_is_not_judged(checked, tmp_path):
    _record(tmp_path, "175429", "{not json")
    assert checked._slice_record_skips_no_test_unbound(tmp_path) == []


def test_a_record_that_is_not_an_object_is_not_judged(checked, tmp_path):
    _record(tmp_path, "175429", [1, 2, 3])
    assert checked._slice_record_skips_no_test_unbound(tmp_path) == []


def test_a_root_without_gates_is_green(checked, tmp_path):
    assert checked._slice_record_skips_no_test_unbound(tmp_path) == []


def test_the_real_archive_still_passes(checked):
    assert checked._slice_record_skips_no_test_unbound(ROOT) == []

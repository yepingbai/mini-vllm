"""A proposal that files a measurement must bind something and break no more."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_proposal_measurement_counts_its_own_binding_unbound"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_release_state"] = module
    spec.loader.exec_module(module)
    return module


def _round(root: Path, run: str, entries) -> Path:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(
        json.dumps({"proposals": entries}), encoding="utf-8"
    )
    return root


def _entry(pid: str, binds, breaks) -> dict:
    return {"id": pid, "measured": {"binds": binds, "breaks": breaks}}


def test_a_measurement_with_both_counts_is_green(checked, tmp_path):
    _round(tmp_path, "193045", [_entry("193045-p1", 146, 6)])
    assert checked._proposal_measurement_counts_its_own_binding_unbound(tmp_path) == []


def test_a_measurement_with_no_breaks_is_green(checked, tmp_path):
    _round(tmp_path, "193045", [_entry("193045-p1", 533, 0)])
    assert checked._proposal_measurement_counts_its_own_binding_unbound(tmp_path) == []


def test_breaks_equal_to_binds_is_green(checked, tmp_path):
    _round(tmp_path, "193045", [_entry("193045-p1", 4, 4)])
    assert checked._proposal_measurement_counts_its_own_binding_unbound(tmp_path) == []


def test_a_measurement_that_binds_nothing_is_reported(checked, tmp_path):
    _round(tmp_path, "193045", [_entry("193045-p1", 0, 0)])
    findings = checked._proposal_measurement_counts_its_own_binding_unbound(tmp_path)
    assert len(findings) == 1
    assert "193045-p1" in findings[0]
    assert "binds no record" in findings[0]


def test_a_negative_binding_is_reported(checked, tmp_path):
    _round(tmp_path, "193045", [_entry("193045-p1", -3, 0)])
    findings = checked._proposal_measurement_counts_its_own_binding_unbound(tmp_path)
    assert len(findings) == 1
    assert "binds no record" in findings[0]


def test_more_breaks_than_binds_is_reported(checked, tmp_path):
    _round(tmp_path, "193045", [_entry("193045-p1", 3, 5)])
    findings = checked._proposal_measurement_counts_its_own_binding_unbound(tmp_path)
    assert len(findings) == 1
    assert "breaks more than it binds" in findings[0]


def test_a_negative_break_count_is_reported(checked, tmp_path):
    _round(tmp_path, "193045", [_entry("193045-p1", 5, -1)])
    findings = checked._proposal_measurement_counts_its_own_binding_unbound(tmp_path)
    assert len(findings) == 1
    assert "breaks more than it binds" in findings[0]


def test_each_bad_entry_is_reported_once(checked, tmp_path):
    _round(
        tmp_path,
        "193045",
        [_entry("193045-p1", 0, 0), _entry("193045-p2", 3, 5), _entry("193045-p3", 12, 0)],
    )
    findings = checked._proposal_measurement_counts_its_own_binding_unbound(tmp_path)
    assert len(findings) == 2
    assert findings[0].count("193045-p1") == 1
    assert findings[1].count("193045-p2") == 1


def test_an_entry_without_a_measurement_is_not_judged(checked, tmp_path):
    _round(tmp_path, "193045", [{"id": "193045-p1", "title": "text only"}])
    assert checked._proposal_measurement_counts_its_own_binding_unbound(tmp_path) == []


def test_a_measured_block_that_is_not_an_object_is_not_judged(checked, tmp_path):
    _round(tmp_path, "193045", [{"id": "193045-p1", "measured": "146/6"}])
    assert checked._proposal_measurement_counts_its_own_binding_unbound(tmp_path) == []


def test_a_count_written_as_prose_is_not_judged(checked, tmp_path):
    _round(
        tmp_path,
        "193045",
        [{"id": "193045-p1", "measured": {"binds": "146 rounds", "breaks": "6"}}],
    )
    assert checked._proposal_measurement_counts_its_own_binding_unbound(tmp_path) == []


def test_a_boolean_count_is_not_judged(checked, tmp_path):
    _round(tmp_path, "193045", [{"id": "193045-p1", "measured": {"binds": True, "breaks": 0}}])
    assert checked._proposal_measurement_counts_its_own_binding_unbound(tmp_path) == []


def test_a_record_without_a_proposal_list_is_not_judged(checked, tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "193045"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(json.dumps({"run_id": "193045"}), encoding="utf-8")
    assert checked._proposal_measurement_counts_its_own_binding_unbound(tmp_path) == []


def test_the_real_archive_still_passes(checked):
    assert checked._proposal_measurement_counts_its_own_binding_unbound(ROOT) == []

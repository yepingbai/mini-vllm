"""Tests for the decision-chronology arm.

``_decision_is_stamped_after_what_it_decides_unbound`` binds ``decided_at`` in a
bundle's decision record to the ``filed_at`` stamps before it and the
``approval.at`` stamp after it.
"""

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_decision_is_stamped_after_what_it_decides_unbound"


def _module():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def arm():
    return getattr(_module(), ARM)


def _bundle(tmp_path, filed="2026-12-24T07:00:00+08:00",
            decided="2026-12-24T07:02:00+08:00",
            approved="2026-12-24T07:03:00+08:00"):
    run = tmp_path / "benchmarks" / "results" / "gates" / "070000"
    run.mkdir(parents=True)
    (run / "proposals.json").write_text(json.dumps({
        "run_id": "070000",
        "proposals": [{"id": "070000-p1", "filed_at": filed}],
    }), encoding="utf-8")
    (run / "proposals_decision.json").write_text(json.dumps({
        "run_id": "070000",
        "approved": {"id": "070000-p1"},
        "decided_at": decided,
    }), encoding="utf-8")
    (run / "no_gate.json").write_text(json.dumps({
        "run_id": "070000",
        "approval": {"approved_by": "tl", "approval": "APPROVED:070000-p1",
                     "one_variable": True, "at": approved},
    }), encoding="utf-8")
    return tmp_path


def test_the_real_archive_runs_forward(arm):
    assert arm(ROOT) == []


def test_a_missing_archive_is_not_judged(arm, tmp_path):
    assert arm(tmp_path) == []


def test_a_forward_chain_is_fine(arm, tmp_path):
    assert arm(_bundle(tmp_path)) == []


def test_a_decision_before_its_proposal_is_reported(arm, tmp_path):
    bad = arm(_bundle(tmp_path, filed="2026-12-24T07:05:00+08:00"))
    assert len(bad) == 1
    assert "is decided at 2026-12-24T07:02:00+08:00, before the proposal 070000-p1" in bad[0]
    assert "was filed at 2026-12-24T07:05:00+08:00" in bad[0]


def test_an_approval_before_the_decision_is_reported(arm, tmp_path):
    bad = arm(_bundle(tmp_path, approved="2026-12-24T07:01:00+08:00"))
    assert len(bad) == 1
    assert "is approved at 2026-12-24T07:01:00+08:00, before the decision" in bad[0]


def test_equal_stamps_are_not_inversions(arm, tmp_path):
    assert arm(_bundle(tmp_path, filed="2026-12-24T07:02:00+08:00",
                       approved="2026-12-24T07:02:00+08:00")) == []


def test_a_bundle_without_a_decision_record_is_not_judged(arm, tmp_path):
    run = tmp_path / "benchmarks" / "results" / "gates" / "070000"
    run.mkdir(parents=True)
    (run / "proposals.json").write_text(json.dumps({
        "proposals": [{"id": "070000-p1", "filed_at": "2026-12-24T07:00:00+08:00"}]}),
        encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unparseable_decision_stamp_is_not_judged(arm, tmp_path):
    root = _bundle(tmp_path)
    path = root / "benchmarks" / "results" / "gates" / "070000" / "proposals_decision.json"
    record = json.loads(path.read_text())
    record["decided_at"] = "not a time"
    path.write_text(json.dumps(record), encoding="utf-8")
    assert arm(root) == []


def test_a_missing_filed_stamp_is_not_judged(arm, tmp_path):
    root = _bundle(tmp_path, decided="2026-12-24T07:02:00+08:00")
    path = root / "benchmarks" / "results" / "gates" / "070000" / "proposals.json"
    data = json.loads(path.read_text())
    data["proposals"][0].pop("filed_at")
    path.write_text(json.dumps(data), encoding="utf-8")
    assert arm(root) == []


def test_naive_and_aware_stamps_are_not_compared(arm, tmp_path):
    assert arm(_bundle(tmp_path, filed="2026-12-24T07:00:00")) == []


def test_two_inversions_are_both_reported(arm, tmp_path):
    bad = arm(_bundle(tmp_path, filed="2026-12-24T07:05:00+08:00",
                      approved="2026-12-24T07:01:00+08:00"))
    assert len(bad) == 2


def test_a_gate_json_approval_is_also_read(arm, tmp_path):
    root = _bundle(tmp_path, approved="2026-12-24T07:01:00+08:00")
    run = root / "benchmarks" / "results" / "gates" / "070000"
    (run / "no_gate.json").unlink()
    (run / "gate.json").write_text(json.dumps({
        "approval": {"at": "2026-12-24T07:01:00+08:00"}}), encoding="utf-8")
    assert len(arm(root)) == 1


def test_a_decision_without_an_approval_block_is_not_judged(arm, tmp_path):
    root = _bundle(tmp_path)
    run = root / "benchmarks" / "results" / "gates" / "070000"
    (run / "no_gate.json").write_text(json.dumps({"run_id": "070000"}), encoding="utf-8")
    assert arm(root) == []


def test_the_real_archive_states_both_stamps(arm):
    text = (ROOT / "benchmarks" / "results" / "gates" / "075411"
            / "proposals_decision.json").read_text(encoding="utf-8")
    assert "decided_at" in text


def test_the_arm_is_wired_into_the_run(arm):
    text = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "bad_decision_chronology = %s(root)" % ARM in text
    assert "a decision is stamped before what it decides: " in text


def test_the_docstring_states_what_it_measured(arm):
    doc = arm.__doc__ or ""
    assert "Measured: 64 bundles pair a decision" in doc
    assert "Not judged:" in doc

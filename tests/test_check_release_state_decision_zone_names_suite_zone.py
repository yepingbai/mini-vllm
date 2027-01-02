"""A decision is stamped in the zone the suite record beside it is stamped in."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._a_decision_is_stamped_in_the_zone_its_suite_record_is_stamped_unbound


def _round(tmp_path, decided="2027-01-02T13:58:44+08:00", recorded="2027-01-02T14:20:00+08:00", run="135809"):
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals_decision.json").write_text(json.dumps({"decided_at": decided}), encoding="utf-8")
    (gate / "pytest.json").write_text(json.dumps({"recorded_at": recorded}), encoding="utf-8")
    return tmp_path


def _gate(tmp_path, run="135809"):
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    return gate


def test_a_tree_without_gates_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_the_same_zone_is_silent(tmp_path):
    assert ARM(_round(tmp_path)) == []


def test_a_colon_less_offset_is_the_same_zone(tmp_path):
    assert ARM(_round(tmp_path, recorded="2027-01-02T14:20:00+0800")) == []


def test_another_zone_is_reported(tmp_path):
    assert len(ARM(_round(tmp_path, recorded="2027-01-02T06:20:00+00:00"))) == 1


def test_the_break_names_the_round(tmp_path):
    assert "144500" in ARM(_round(tmp_path, recorded="2027-01-02T06:20:00+00:00", run="144500"))[0]


def test_the_break_names_the_decision_zone(tmp_path):
    assert "+08:00" in ARM(_round(tmp_path, recorded="2027-01-02T06:20:00+00:00"))[0]


def test_the_break_names_the_suite_zone(tmp_path):
    assert "+00:00" in ARM(_round(tmp_path, recorded="2027-01-02T06:20:00+00:00"))[0]


def test_a_gate_directory_without_a_decision_is_skipped(tmp_path):
    gate = _gate(tmp_path)
    (gate / "pytest.json").write_text(json.dumps({"recorded_at": "2027-01-02T06:20:00+00:00"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_decision_without_a_stamp_is_skipped(tmp_path):
    gate = _gate(tmp_path)
    (gate / "proposals_decision.json").write_text(json.dumps({"filed": []}), encoding="utf-8")
    (gate / "pytest.json").write_text(json.dumps({"recorded_at": "2027-01-02T06:20:00+00:00"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_decision_stamp_that_is_not_text_is_skipped(tmp_path):
    gate = _gate(tmp_path)
    (gate / "proposals_decision.json").write_text(json.dumps({"decided_at": 135844}), encoding="utf-8")
    (gate / "pytest.json").write_text(json.dumps({"recorded_at": "2027-01-02T06:20:00+00:00"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_decision_stamp_without_an_offset_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, decided="2027-01-02T13:58:44", recorded="2027-01-02T06:20:00+00:00")) == []


def test_no_suite_beside_the_decision_is_skipped(tmp_path):
    gate = _gate(tmp_path)
    (gate / "proposals_decision.json").write_text(json.dumps({"decided_at": "2027-01-02T13:58:44+08:00"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_suite_without_a_stamp_is_skipped(tmp_path):
    gate = _gate(tmp_path)
    (gate / "proposals_decision.json").write_text(json.dumps({"decided_at": "2027-01-02T13:58:44+08:00"}), encoding="utf-8")
    (gate / "pytest.json").write_text(json.dumps({"passed": 1}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_suite_stamp_that_is_not_text_is_skipped(tmp_path):
    gate = _gate(tmp_path)
    (gate / "proposals_decision.json").write_text(json.dumps({"decided_at": "2027-01-02T13:58:44+08:00"}), encoding="utf-8")
    (gate / "pytest.json").write_text(json.dumps({"recorded_at": ["x"]}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_suite_stamp_without_an_offset_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, recorded="2027-01-02T14:20:00")) == []


def test_an_unreadable_decision_is_skipped(tmp_path):
    gate = _gate(tmp_path)
    (gate / "proposals_decision.json").write_text("{not json", encoding="utf-8")
    (gate / "pytest.json").write_text(json.dumps({"recorded_at": "2027-01-02T06:20:00+00:00"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_an_unreadable_suite_is_skipped(tmp_path):
    gate = _gate(tmp_path)
    (gate / "proposals_decision.json").write_text(json.dumps({"decided_at": "2027-01-02T13:58:44+08:00"}), encoding="utf-8")
    (gate / "pytest.json").write_text("{not json", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_decision_that_is_not_an_object_is_skipped(tmp_path):
    gate = _gate(tmp_path)
    (gate / "proposals_decision.json").write_text(json.dumps(["2027-01-02T13:58:44+08:00"]), encoding="utf-8")
    (gate / "pytest.json").write_text(json.dumps({"recorded_at": "2027-01-02T06:20:00+00:00"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_two_rounds_are_judged_apart(tmp_path):
    _round(tmp_path, run="135809")
    _round(tmp_path, recorded="2027-01-02T06:20:00+00:00", run="144500")
    assert len(ARM(tmp_path)) == 1

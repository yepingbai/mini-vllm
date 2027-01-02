"""A decision is stamped in the zone the filing it rules on is stamped in."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._a_decision_is_stamped_in_the_zone_its_filing_is_stamped_unbound


def _round(tmp_path, filed="2027-01-02T12:11:38+08:00", decided="2027-01-02T12:11:40+08:00", run="121022"):
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(json.dumps({"filed_at": filed}), encoding="utf-8")
    (gate / "proposals_decision.json").write_text(json.dumps({"decided_at": decided}), encoding="utf-8")
    return tmp_path


def test_a_tree_without_gates_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_the_same_zone_is_silent(tmp_path):
    assert ARM(_round(tmp_path)) == []


def test_a_colon_less_offset_is_the_same_zone(tmp_path):
    assert ARM(_round(tmp_path, filed="2027-01-02T12:11:38+0800")) == []


def test_another_zone_is_reported(tmp_path):
    assert len(ARM(_round(tmp_path, decided="2027-01-02T04:11:40+00:00"))) == 1


def test_the_break_names_the_round(tmp_path):
    assert "123456" in ARM(_round(tmp_path, decided="2027-01-02T04:11:40+00:00", run="123456"))[0]


def test_the_break_names_the_decision_zone(tmp_path):
    assert "+00:00" in ARM(_round(tmp_path, decided="2027-01-02T04:11:40+00:00"))[0]


def test_the_break_names_the_filing_zone(tmp_path):
    assert "+08:00" in ARM(_round(tmp_path, decided="2027-01-02T04:11:40+00:00"))[0]


def test_a_gate_directory_without_a_decision_is_skipped(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "121022"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(json.dumps({"filed_at": "2027-01-02T12:11:38+08:00"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_decision_without_a_stamp_is_skipped(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "121022"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(json.dumps({"filed_at": "2027-01-02T12:11:38+08:00"}), encoding="utf-8")
    (gate / "proposals_decision.json").write_text(json.dumps({"filed": []}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_decision_stamp_that_is_not_text_is_skipped(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "121022"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(json.dumps({"filed_at": "2027-01-02T12:11:38+08:00"}), encoding="utf-8")
    (gate / "proposals_decision.json").write_text(json.dumps({"decided_at": 121140}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_decision_stamp_without_an_offset_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, decided="2027-01-02T12:11:40")) == []


def test_no_filing_beside_the_decision_is_skipped(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "121022"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals_decision.json").write_text(json.dumps({"decided_at": "2027-01-02T04:11:40+00:00"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_filing_without_a_stamp_is_skipped(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "121022"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(json.dumps({"cycle": "121022"}), encoding="utf-8")
    (gate / "proposals_decision.json").write_text(json.dumps({"decided_at": "2027-01-02T04:11:40+00:00"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_filing_stamp_that_is_not_text_is_skipped(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "121022"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(json.dumps({"filed_at": ["x"]}), encoding="utf-8")
    (gate / "proposals_decision.json").write_text(json.dumps({"decided_at": "2027-01-02T04:11:40+00:00"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_filing_stamp_without_an_offset_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, filed="2027-01-02T12:11:38", decided="2027-01-02T04:11:40+00:00")) == []


def test_an_unreadable_decision_is_skipped(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "121022"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(json.dumps({"filed_at": "2027-01-02T12:11:38+08:00"}), encoding="utf-8")
    (gate / "proposals_decision.json").write_text("{not json", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_an_unreadable_filing_is_skipped(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "121022"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text("{not json", encoding="utf-8")
    (gate / "proposals_decision.json").write_text(json.dumps({"decided_at": "2027-01-02T04:11:40+00:00"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_two_rounds_are_judged_apart(tmp_path):
    _round(tmp_path, run="121022")
    _round(tmp_path, decided="2027-01-02T04:11:40+00:00", run="121023")
    assert len(ARM(tmp_path)) == 1

def test_a_decision_that_is_not_an_object_is_skipped(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "121022"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(json.dumps({"filed_at": "2027-01-02T12:11:38+08:00"}), encoding="utf-8")
    (gate / "proposals_decision.json").write_text(json.dumps(["2027-01-02T04:11:40+00:00"]), encoding="utf-8")
    assert ARM(tmp_path) == []

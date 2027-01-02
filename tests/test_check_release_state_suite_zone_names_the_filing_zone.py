"""A suite record is stamped in the zone its round filed its proposals in."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._a_suite_is_recorded_in_the_zone_its_round_filed_in_unbound


def _round(tmp_path, filed="2027-01-02T13:29:20+08:00", recorded="2027-01-02T13:47:20+08:00", run="132454"):
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(json.dumps({"filed_at": filed}), encoding="utf-8")
    (gate / "pytest.json").write_text(json.dumps({"recorded_at": recorded}), encoding="utf-8")
    return tmp_path


def _gate(tmp_path, run="132454"):
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    return gate


def test_a_tree_without_gates_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_the_same_zone_is_silent(tmp_path):
    assert ARM(_round(tmp_path)) == []


def test_a_colon_less_offset_is_the_same_zone(tmp_path):
    assert ARM(_round(tmp_path, recorded="2027-01-02T13:47:20+0800")) == []


def test_another_zone_is_reported(tmp_path):
    assert len(ARM(_round(tmp_path, recorded="2027-01-02T05:47:20+00:00"))) == 1


def test_the_break_names_the_round(tmp_path):
    assert "140000" in ARM(_round(tmp_path, recorded="2027-01-02T05:47:20+00:00", run="140000"))[0]


def test_the_break_names_the_suite_zone(tmp_path):
    assert "+00:00" in ARM(_round(tmp_path, recorded="2027-01-02T05:47:20+00:00"))[0]


def test_the_break_names_the_filing_zone(tmp_path):
    assert "+08:00" in ARM(_round(tmp_path, recorded="2027-01-02T05:47:20+00:00"))[0]


def test_a_gate_directory_without_a_suite_is_skipped(tmp_path):
    gate = _gate(tmp_path)
    (gate / "proposals.json").write_text(json.dumps({"filed_at": "2027-01-02T13:29:20+08:00"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_suite_without_a_stamp_is_skipped(tmp_path):
    gate = _gate(tmp_path)
    (gate / "proposals.json").write_text(json.dumps({"filed_at": "2027-01-02T13:29:20+08:00"}), encoding="utf-8")
    (gate / "pytest.json").write_text(json.dumps({"passed": 1}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_suite_stamp_that_is_not_text_is_skipped(tmp_path):
    gate = _gate(tmp_path)
    (gate / "proposals.json").write_text(json.dumps({"filed_at": "2027-01-02T13:29:20+08:00"}), encoding="utf-8")
    (gate / "pytest.json").write_text(json.dumps({"recorded_at": 134720}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_suite_stamp_without_an_offset_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, recorded="2027-01-02T13:47:20")) == []


def test_no_filing_beside_the_suite_is_skipped(tmp_path):
    gate = _gate(tmp_path)
    (gate / "pytest.json").write_text(json.dumps({"recorded_at": "2027-01-02T05:47:20+00:00"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_filing_without_a_stamp_is_skipped(tmp_path):
    gate = _gate(tmp_path)
    (gate / "proposals.json").write_text(json.dumps({"cycle": "132454"}), encoding="utf-8")
    (gate / "pytest.json").write_text(json.dumps({"recorded_at": "2027-01-02T05:47:20+00:00"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_filing_stamp_that_is_not_text_is_skipped(tmp_path):
    gate = _gate(tmp_path)
    (gate / "proposals.json").write_text(json.dumps({"filed_at": ["x"]}), encoding="utf-8")
    (gate / "pytest.json").write_text(json.dumps({"recorded_at": "2027-01-02T05:47:20+00:00"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_filing_stamp_without_an_offset_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, filed="2027-01-02T13:29:20", recorded="2027-01-02T05:47:20+00:00")) == []


def test_an_unreadable_suite_is_skipped(tmp_path):
    gate = _gate(tmp_path)
    (gate / "proposals.json").write_text(json.dumps({"filed_at": "2027-01-02T13:29:20+08:00"}), encoding="utf-8")
    (gate / "pytest.json").write_text("{not json", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_an_unreadable_filing_is_skipped(tmp_path):
    gate = _gate(tmp_path)
    (gate / "proposals.json").write_text("{not json", encoding="utf-8")
    (gate / "pytest.json").write_text(json.dumps({"recorded_at": "2027-01-02T05:47:20+00:00"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_suite_that_is_not_an_object_is_skipped(tmp_path):
    gate = _gate(tmp_path)
    (gate / "proposals.json").write_text(json.dumps({"filed_at": "2027-01-02T13:29:20+08:00"}), encoding="utf-8")
    (gate / "pytest.json").write_text(json.dumps(["2027-01-02T05:47:20+00:00"]), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_two_rounds_are_judged_apart(tmp_path):
    _round(tmp_path, run="132454")
    _round(tmp_path, recorded="2027-01-02T05:47:20+00:00", run="140000")
    assert len(ARM(tmp_path)) == 1

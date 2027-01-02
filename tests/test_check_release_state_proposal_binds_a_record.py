"""A filed proposal binds at least one record."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._a_filed_proposal_binds_at_least_one_record_unbound


def _round(tmp_path, run, binds, item_id="080600-p1"):
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    doc = {"run_id": run, "proposals": [{"id": item_id, "binds": binds, "breaks": 0}]}
    (gate / "proposals.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return tmp_path


def test_a_tree_without_gates_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_a_proposal_that_binds_one_record_is_silent(tmp_path):
    assert ARM(_round(tmp_path, "080600", 1)) == []


def test_a_proposal_that_binds_many_records_is_silent(tmp_path):
    assert ARM(_round(tmp_path, "080600", 1011)) == []


def test_a_proposal_that_binds_nothing_is_reported(tmp_path):
    assert len(ARM(_round(tmp_path, "080600", 0))) == 1


def test_a_negative_census_is_reported(tmp_path):
    assert len(ARM(_round(tmp_path, "080600", -3))) == 1


def test_the_break_names_the_proposal(tmp_path):
    assert "'080600-p1'" in ARM(_round(tmp_path, "080600", 0))[0]


def test_the_break_names_the_round_it_files(tmp_path):
    assert "gates/123456/proposals.json" in ARM(_round(tmp_path, "123456", 0))[0]


def test_the_break_states_the_census_it_found(tmp_path):
    assert "binding 0" in ARM(_round(tmp_path, "080600", 0))[0]


def test_only_the_zero_bound_proposal_is_reported(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "080600"
    gate.mkdir(parents=True, exist_ok=True)
    doc = {"proposals": [
        {"id": "080600-p1", "binds": 9, "breaks": 0},
        {"id": "080600-p2", "binds": 0, "breaks": 0},
        {"id": "080600-p3", "binds": 4, "breaks": 1},
    ]}
    (gate / "proposals.json").write_text(json.dumps(doc), encoding="utf-8")
    bad = ARM(tmp_path)
    assert len(bad) == 1
    assert "'080600-p2'" in bad[0]


def test_a_proposal_without_a_census_is_skipped(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "080600"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(json.dumps({"proposals": [{"id": "080600-p1"}]}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_string_census_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, "080600", "12")) == []


def test_a_null_census_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, "080600", None)) == []


def test_a_boolean_census_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, "080600", True)) == []


def test_a_proposal_record_that_is_not_an_object_is_skipped(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "080600"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(json.dumps({"proposals": ["080600-p1"]}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_file_without_a_proposal_list_is_skipped(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "080600"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(json.dumps({"run_id": "080600"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_proposal_file_that_is_not_an_object_is_skipped(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "080600"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(json.dumps([{"binds": 0}]), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_proposal_file_that_does_not_parse_is_skipped(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "080600"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text("{not json", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_two_rounds_are_read_independently(tmp_path):
    assert ARM(_round(_round(tmp_path, "080600", 2), "090000", 0)) == ARM(_round(tmp_path / "x", "090000", 0))


def test_a_float_census_that_is_positive_is_silent(tmp_path):
    assert ARM(_round(tmp_path, "080600", 2.5)) == []

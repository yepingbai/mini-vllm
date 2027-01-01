"""A suite artifact has to be recorded at or after the round filed its scope."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._the_suite_artifact_is_recorded_after_the_round_filed_its_scope_unbound


def _repo(tmp_path, rounds):
    gates = tmp_path / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True, exist_ok=True)
    for rid, (recorded, filed, raw_pytest, raw_proposals) in rounds.items():
        d = gates / rid
        d.mkdir(parents=True, exist_ok=True)
        (d / "pytest.json").write_text(
            raw_pytest if raw_pytest is not None else json.dumps({"recorded_at": recorded}), encoding="utf-8"
        )
        (d / "proposals.json").write_text(
            raw_proposals if raw_proposals is not None else json.dumps({"filed_at": filed}), encoding="utf-8"
        )
    return tmp_path


def test_a_tree_with_no_gates_dir_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_a_round_with_no_artifact_is_silent(tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "101010"
    gates.mkdir(parents=True)
    assert ARM(tmp_path) == []


def test_an_unreadable_artifact_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, {"101010": (None, None, "{nope", json.dumps({"filed_at": "2027-01-01T10:00:00+08:00"}))})) == []


def test_an_artifact_that_is_not_an_object_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, {"101010": (None, None, "[1]", json.dumps({"filed_at": "2027-01-01T10:00:00+08:00"}))})) == []


def test_an_artifact_with_no_stamp_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, {"101010": (None, "2027-01-01T10:00:00+08:00", json.dumps({}), None)})) == []


def test_no_proposals_record_is_silent(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "101010"
    d.mkdir(parents=True)
    (d / "pytest.json").write_text(json.dumps({"recorded_at": "2027-01-01T10:05:00+08:00"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_proposals_record_with_no_stamp_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, {"101010": ("2027-01-01T10:05:00+08:00", None, None, json.dumps({"filed_at": ""}))})) == []


def test_an_unreadable_proposals_record_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, {"101010": ("2027-01-01T10:05:00+08:00", None, None, "{nope")})) == []


def test_a_suite_recorded_after_the_filing_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, {"101010": ("2027-01-01T10:35:00+08:00", "2027-01-01T10:05:00+08:00", None, None)})) == []


def test_a_suite_recorded_at_the_filing_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, {"101010": ("2027-01-01T10:05:00+08:00", "2027-01-01T10:05:00+08:00", None, None)})) == []


def test_a_suite_recorded_before_the_filing_is_a_break(tmp_path):
    assert len(ARM(_repo(tmp_path, {"101010": ("2027-01-01T09:05:00+08:00", "2027-01-01T10:05:00+08:00", None, None)}))) == 1


def test_the_finding_names_the_artifact(tmp_path):
    got = ARM(_repo(tmp_path, {"101010": ("2027-01-01T09:05:00+08:00", "2027-01-01T10:05:00+08:00", None, None)}))
    assert "benchmarks/results/gates/101010/pytest.json" in got[0]


def test_the_finding_names_the_proposals_record(tmp_path):
    got = ARM(_repo(tmp_path, {"101010": ("2027-01-01T09:05:00+08:00", "2027-01-01T10:05:00+08:00", None, None)}))
    assert "benchmarks/results/gates/101010/proposals.json" in got[0]


def test_the_finding_carries_both_stamps(tmp_path):
    got = ARM(_repo(tmp_path, {"101010": ("2027-01-01T09:05:00+08:00", "2027-01-01T10:05:00+08:00", None, None)}))
    assert "2027-01-01T09:05:00+08:00" in got[0] and "2027-01-01T10:05:00+08:00" in got[0]


def test_the_finding_says_the_suite_ran_before_its_scope(tmp_path):
    got = ARM(_repo(tmp_path, {"101010": ("2027-01-01T09:05:00+08:00", "2027-01-01T10:05:00+08:00", None, None)}))
    assert "ran before the scope" in got[0]


def test_two_rounds_out_of_order_report_two_findings(tmp_path):
    rounds = {
        "101010": ("2027-01-01T09:05:00+08:00", "2027-01-01T10:05:00+08:00", None, None),
        "111111": ("2027-01-01T11:01:00+08:00", "2027-01-01T12:05:00+08:00", None, None),
    }
    assert len(ARM(_repo(tmp_path, rounds))) == 2


def test_a_good_round_does_not_mask_a_bad_one(tmp_path):
    rounds = {
        "101010": ("2027-01-01T10:35:00+08:00", "2027-01-01T10:05:00+08:00", None, None),
        "111111": ("2027-01-01T11:01:00+08:00", "2027-01-01T12:05:00+08:00", None, None),
    }
    got = ARM(_repo(tmp_path, rounds))
    assert len(got) == 1 and "111111" in got[0]


def test_a_blank_stamp_is_not_read_as_a_clock(tmp_path):
    assert ARM(_repo(tmp_path, {"101010": ("   ", "2027-01-01T10:05:00+08:00", None, None)})) == []


def test_a_filing_with_no_suite_artifact_beside_it_is_silent(tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "101010"
    gates.mkdir(parents=True)
    (gates / "proposals.json").write_text(json.dumps({"filed_at": "2027-01-01T10:05:00+08:00"}), encoding="utf-8")
    assert ARM(tmp_path) == []

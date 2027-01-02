"""A proposal from a read-only lane is stamped read-only."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._a_read_only_lane_states_its_proposal_read_only_unbound


def _round(tmp_path, run, item):
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(
        json.dumps({"run_id": run, "proposals": [item]}, ensure_ascii=False), encoding="utf-8"
    )
    return tmp_path


def _item(lane, **extra):
    doc = {"id": "085248-p1", "lane": lane, "binds": 900, "breaks": 0}
    doc.update(extra)
    return doc


def test_a_tree_without_gates_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_a_readonly_proposal_stamped_read_only_is_silent(tmp_path):
    assert ARM(_round(tmp_path, "085248", _item("readonly", read_only=True))) == []


def test_a_probe_proposal_stamped_read_only_is_silent(tmp_path):
    assert ARM(_round(tmp_path, "085248", _item("probe", read_only=True))) == []


def test_a_readonly_proposal_without_the_stamp_is_reported(tmp_path):
    assert len(ARM(_round(tmp_path, "085248", _item("readonly")))) == 1


def test_a_probe_proposal_without_the_stamp_is_reported(tmp_path):
    assert len(ARM(_round(tmp_path, "085248", _item("probe")))) == 1


def test_a_readonly_proposal_stamped_false_is_reported(tmp_path):
    assert len(ARM(_round(tmp_path, "085248", _item("readonly", read_only=False)))) == 1


def test_the_break_names_the_proposal(tmp_path):
    assert "'085248-p1'" in ARM(_round(tmp_path, "085248", _item("readonly")))[0]


def test_the_break_names_the_round_it_files(tmp_path):
    assert "gates/123456/proposals.json" in ARM(_round(tmp_path, "123456", _item("probe")))[0]


def test_the_break_names_the_lane(tmp_path):
    assert "'probe'" in ARM(_round(tmp_path, "085248", _item("probe")))[0]


def test_a_proposal_from_another_lane_is_not_judged(tmp_path):
    assert ARM(_round(tmp_path, "085248", _item("correctness"))) == []


def test_the_newer_read_only_checker_lane_is_not_judged(tmp_path):
    assert ARM(_round(tmp_path, "085248", _item("read-only-checker"))) == []


def test_a_release_lane_is_not_judged(tmp_path):
    assert ARM(_round(tmp_path, "085248", _item("release"))) == []


def test_a_proposal_without_a_lane_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, "085248", {"id": "085248-p1"})) == []


def test_a_lane_that_is_not_a_string_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, "085248", {"id": "085248-p1", "lane": 7})) == []


def test_a_lane_spelled_with_other_case_is_not_judged(tmp_path):
    assert ARM(_round(tmp_path, "085248", _item("ReadOnly"))) == []


def test_a_proposal_record_that_is_not_an_object_is_skipped(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "085248"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(json.dumps({"proposals": ["085248-p1"]}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_file_without_a_proposal_list_is_skipped(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "085248"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(json.dumps({"run_id": "085248"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_proposal_file_that_does_not_parse_is_skipped(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "085248"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text("{not json", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_only_the_unstamped_proposal_is_reported(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "085248"
    gate.mkdir(parents=True, exist_ok=True)
    doc = {"proposals": [
        {"id": "085248-p1", "lane": "readonly", "read_only": True},
        {"id": "085248-p2", "lane": "probe"},
        {"id": "085248-p3", "lane": "correctness"},
    ]}
    (gate / "proposals.json").write_text(json.dumps(doc), encoding="utf-8")
    bad = ARM(tmp_path)
    assert len(bad) == 1
    assert "'085248-p2'" in bad[0]

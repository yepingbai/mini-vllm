"""A220 -- the proposal a gate record approves must be one the same record filed."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

FILED = ["163001-r2-sched", "163001-r2-attn", "163001-r2-mem"]
APPROVED = "163001-r2-attn"


def _record(tmp_path, payload, name="163001-r2"):
    gdir = tmp_path / "benchmarks" / "results" / "gates" / name
    gdir.mkdir(parents=True, exist_ok=True)
    (gdir / "proposals_decision.json").write_text(json.dumps(payload), encoding="utf-8")


def _inner(approved=APPROVED, filed=None):
    return {"proposals": {"filed": list(FILED if filed is None else filed),
                          "approved": approved}}


def _scan(tmp_path, ledger=True):
    if ledger:
        (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_gate_filed_approval(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_an_approval_of_a_filed_proposal_is_clean(tmp_path):
    _record(tmp_path, _inner())
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_a_top_level_filed_list_is_read(tmp_path):
    _record(tmp_path, {"filed": list(FILED), "approved": APPROVED})
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_an_approval_of_an_unfiled_proposal_fires(tmp_path):
    _record(tmp_path, _inner(approved="163001-r2-profile"))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 0, 1]
    assert rep[0]["check"] == "A220-filed-approval"
    assert rep[0]["level"] == "WARN"
    assert "it names '163001-r2-profile' but files 3 proposal(s)" in rep[0]["msg"]


def test_another_cycles_proposal_fires(tmp_path):
    _record(tmp_path, _inner(approved="152040-sched"))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 0, 1]
    assert "152040-sched" in rep[0]["msg"]


def test_a_record_that_approves_nothing_is_left_alone(tmp_path):
    _record(tmp_path, _inner(approved=""))
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0]


def test_a_record_with_no_approved_key_is_left_alone(tmp_path):
    _record(tmp_path, {"proposals": {"filed": list(FILED)}})
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0]


def test_an_approved_id_the_shape_holds_as_absent_is_left_alone(tmp_path):
    _record(tmp_path, {"filed": list(FILED)})
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0]


def test_an_approval_held_as_a_dict_is_read_by_its_title(tmp_path):
    _record(tmp_path, {"filed": list(FILED), "approved": {"title": APPROVED}})
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_an_empty_filed_list_still_holds_the_approval_to_it(tmp_path):
    _record(tmp_path, _inner(filed=[]))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 0, 1]


def test_a_record_whose_filed_field_is_not_a_list_is_skipped(tmp_path):
    _record(tmp_path, {"proposals": {"filed": "163001-r2-attn", "approved": APPROVED}})
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_an_unreadable_record_is_skipped(tmp_path):
    gdir = tmp_path / "benchmarks" / "results" / "gates" / "163001-r2"
    gdir.mkdir(parents=True, exist_ok=True)
    (gdir / "proposals_decision.json").write_text("{not json", encoding="utf-8")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_one_drifting_record_among_two_is_counted_once(tmp_path):
    _record(tmp_path, _inner(), name="163001-r2")
    _record(tmp_path, _inner(approved="150001-other"), name="152040")
    rep, counts = _scan(tmp_path)
    assert counts == [2, 2, 1, 1]
    assert len(rep) == 1


def test_the_warning_names_the_record_and_the_line_it_files(tmp_path):
    _record(tmp_path, _inner(approved="151003-profile-attribution"))
    rep, _ = _scan(tmp_path)
    assert rep[0]["path"].endswith(os.path.join("gates", "163001-r2",
                                                "proposals_decision.json"))
    assert rep[0]["line"]
    assert "immutable" in rep[0]["msg"]

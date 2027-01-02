"""Two proposals filed in one round must not share a title."""

import json

from pathlib import Path

from scripts import check_release_state as crs

ROOT = Path(__file__).resolve().parents[1]


def build(tmp_path, rounds=None):
    rounds = {"000001": [("000001-p1", "a"), ("000001-p2", "b")]} if rounds is None else rounds
    gates = tmp_path / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    for rid, items in rounds.items():
        (gates / rid).mkdir()
        body = {"proposals": [{"id": i, "title": t} for i, t in items]}
        (gates / rid / "proposals.json").write_text(json.dumps(body), encoding="utf-8")
    return tmp_path


def arm(root):
    return crs._a_round_files_distinct_proposal_titles_unbound(root)


def test_distinct_titles_pass(tmp_path):
    assert arm(build(tmp_path)) == []


def test_a_repeated_title_breaks(tmp_path):
    root = build(tmp_path, rounds={"000001": [("000001-p1", "a"), ("000001-p2", "a")]})
    assert "already carries" in " ".join(arm(root))


def test_the_second_id_is_named(tmp_path):
    root = build(tmp_path, rounds={"000001": [("000001-p1", "a"), ("000001-p2", "a")]})
    report = " ".join(arm(root))
    assert "000001-p2" in report and "000001-p1" in report


def test_the_round_is_named(tmp_path):
    root = build(tmp_path, rounds={"000777": [("000777-p1", "a"), ("000777-p2", "a")]})
    assert "000777" in " ".join(arm(root))


def test_surrounding_whitespace_is_not_a_new_title(tmp_path):
    root = build(tmp_path, rounds={"000001": [("000001-p1", "a"), ("000001-p2", " a ")]})
    assert arm(root) != []


def test_three_way_collision_reports_each_later_id(tmp_path):
    items = [("000001-p1", "a"), ("000001-p2", "a"), ("000001-p3", "a")]
    assert len(arm(build(tmp_path, rounds={"000001": items}))) == 2


def test_only_the_colliding_round_breaks(tmp_path):
    rounds = {"000001": [("000001-p1", "a")],
              "000002": [("000002-p1", "a"), ("000002-p2", "a")]}
    report = arm(build(tmp_path, rounds=rounds))
    assert len(report) == 1 and "000002" in report[0]


def test_the_same_title_in_two_rounds_passes(tmp_path):
    rounds = {"000001": [("000001-p1", "a")], "000002": [("000002-p1", "a")]}
    assert arm(build(tmp_path, rounds=rounds)) == []


def test_a_proposal_without_a_title_is_not_judged(tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "000001"
    gates.mkdir(parents=True)
    body = {"proposals": [{"id": "000001-p1", "title": "a"}, {"id": "000001-p2"}]}
    (gates / "proposals.json").write_text(json.dumps(body), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_untitled_pair_is_not_judged(tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "000001"
    gates.mkdir(parents=True)
    body = {"proposals": [{"id": "000001-p1", "title": ""}, {"id": "000001-p2", "title": " "}]}
    (gates / "proposals.json").write_text(json.dumps(body), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_non_object_proposal_is_not_judged(tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "000001"
    gates.mkdir(parents=True)
    (gates / "proposals.json").write_text(
        json.dumps({"proposals": ["000001-p1", "000001-p2"]}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_an_empty_list_is_not_judged(tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "000001"
    gates.mkdir(parents=True)
    (gates / "proposals.json").write_text(json.dumps({"proposals": []}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_file_is_skipped(tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "000001"
    gates.mkdir(parents=True)
    (gates / "proposals.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_tree_without_gates_passes(tmp_path):
    assert arm(tmp_path) == []


def test_the_archive_is_clean():
    assert crs._a_round_files_distinct_proposal_titles_unbound(ROOT) == []

"""The gate registry's entries have to stand in the order the rounds were created."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._the_gate_registry_entries_stand_in_the_order_the_rounds_were_created_unbound


def _repo(tmp_path, entries, raw=None):
    path = tmp_path / "benchmarks" / "results" / "gate_registry.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        path.write_text(raw, encoding="utf-8")
    else:
        path.write_text(json.dumps({"entries": entries}), encoding="utf-8")
    return tmp_path


def _entry(run, stamp):
    return {"run_id": run, "created_at": stamp}


def test_a_tree_with_no_registry_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_an_unreadable_registry_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, None, raw="{not json")) == []


def test_a_registry_that_is_not_an_object_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, None, raw="[1, 2, 3]")) == []


def test_a_registry_with_no_entries_key_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, None, raw=json.dumps({"rule": "x"}))) == []


def test_entries_that_are_not_a_list_are_silent(tmp_path):
    assert ARM(_repo(tmp_path, {"a": 1}, raw=json.dumps({"entries": {"a": 1}}))) == []


def test_an_empty_registry_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, [])) == []


def test_one_entry_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, [_entry("101010", "2027-01-01T10:00:00+08:00")])) == []


def test_ascending_entries_are_silent(tmp_path):
    rows = [_entry("101010", "2027-01-01T10:00:00+08:00"), _entry("111111", "2027-01-01T11:00:00+08:00")]
    assert ARM(_repo(tmp_path, rows)) == []


def test_two_entries_with_the_same_stamp_are_silent(tmp_path):
    rows = [_entry("101010", "2027-01-01T10:00:00+08:00"), _entry("111111", "2027-01-01T10:00:00+08:00")]
    assert ARM(_repo(tmp_path, rows)) == []


def test_a_descending_pair_is_a_break(tmp_path):
    rows = [_entry("111111", "2027-01-01T11:00:00+08:00"), _entry("101010", "2027-01-01T10:00:00+08:00")]
    assert len(ARM(_repo(tmp_path, rows))) == 1


def test_the_finding_names_the_registry(tmp_path):
    rows = [_entry("111111", "2027-01-01T11:00:00+08:00"), _entry("101010", "2027-01-01T10:00:00+08:00")]
    assert "benchmarks/results/gate_registry.json" in ARM(_repo(tmp_path, rows))[0]


def test_the_finding_names_the_late_entry(tmp_path):
    rows = [_entry("111111", "2027-01-01T11:00:00+08:00"), _entry("101010", "2027-01-01T10:00:00+08:00")]
    assert "'101010'" in ARM(_repo(tmp_path, rows))[0]


def test_the_finding_names_the_entry_above_it(tmp_path):
    rows = [_entry("111111", "2027-01-01T11:00:00+08:00"), _entry("101010", "2027-01-01T10:00:00+08:00")]
    assert "'111111'" in ARM(_repo(tmp_path, rows))[0]


def test_the_finding_says_the_registry_walks_out_of_order(tmp_path):
    rows = [_entry("111111", "2027-01-01T11:00:00+08:00"), _entry("101010", "2027-01-01T10:00:00+08:00")]
    assert "out of the order they were created" in ARM(_repo(tmp_path, rows))[0]


def test_a_fully_reversed_registry_reports_every_pair(tmp_path):
    rows = [
        _entry("111111", "2027-01-01T12:00:00+08:00"),
        _entry("101010", "2027-01-01T11:00:00+08:00"),
        _entry("090909", "2027-01-01T10:00:00+08:00"),
    ]
    assert len(ARM(_repo(tmp_path, rows))) == 2


def test_an_entry_that_is_not_an_object_breaks_the_chain(tmp_path):
    rows = [_entry("111111", "2027-01-01T12:00:00+08:00"), "not an entry", _entry("090909", "2027-01-01T10:00:00+08:00")]
    assert ARM(_repo(tmp_path, rows)) == []


def test_an_entry_with_no_stamp_breaks_the_chain(tmp_path):
    rows = [_entry("111111", "2027-01-01T12:00:00+08:00"), {"run_id": "101010"}, _entry("090909", "2027-01-01T10:00:00+08:00")]
    assert ARM(_repo(tmp_path, rows)) == []


def test_an_entry_with_a_blank_stamp_breaks_the_chain(tmp_path):
    rows = [_entry("111111", "2027-01-01T12:00:00+08:00"), _entry("101010", "   "), _entry("090909", "2027-01-01T10:00:00+08:00")]
    assert ARM(_repo(tmp_path, rows)) == []


def test_a_single_out_of_order_pair_among_many_is_one_finding(tmp_path):
    rows = [
        _entry("101010", "2027-01-01T10:00:00+08:00"),
        _entry("111111", "2027-01-01T11:00:00+08:00"),
        _entry("121212", "2027-01-01T09:00:00+08:00"),
        _entry("131313", "2027-01-01T13:00:00+08:00"),
    ]
    assert len(ARM(_repo(tmp_path, rows))) == 1

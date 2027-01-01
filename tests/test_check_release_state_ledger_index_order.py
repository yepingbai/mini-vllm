"""The ledger index has to list the rounds in the order the ledger created them."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._the_ledger_index_lists_the_rounds_in_the_order_they_were_created_unbound


def _repo(tmp_path, runs, rows, raw_index=None, raw_row=None):
    index = tmp_path / "benchmarks" / "results" / "dashboard" / "ledger-index.json"
    ledger = tmp_path / "benchmarks" / "ledger"
    index.parent.mkdir(parents=True, exist_ok=True)
    ledger.mkdir(parents=True, exist_ok=True)
    index.write_text(raw_index if raw_index is not None else json.dumps({"runs": runs}), encoding="utf-8")
    for name, stamp in rows.items():
        if raw_row is not None and stamp is None:
            (ledger / f"{name}.json").write_text(raw_row, encoding="utf-8")
        else:
            (ledger / f"{name}.json").write_text(json.dumps({"created_at": stamp}), encoding="utf-8")
    return tmp_path


def test_a_tree_with_no_index_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_an_unreadable_index_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, None, {}, raw_index="{not json")) == []


def test_an_index_that_is_not_an_object_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, None, {}, raw_index="[1]")) == []


def test_an_index_with_no_runs_list_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, None, {}, raw_index=json.dumps({"count": 0}))) == []


def test_an_empty_index_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, [], {})) == []


def test_one_run_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, ["101010"], {"101010": "2027-01-01T10:00:00+08:00"})) == []


def test_ascending_rounds_are_silent(tmp_path):
    runs = ["101010", "111111"]
    rows = {"101010": "2027-01-01T10:00:00+08:00", "111111": "2027-01-01T11:00:00+08:00"}
    assert ARM(_repo(tmp_path, runs, rows)) == []


def test_two_rounds_with_the_same_stamp_are_silent(tmp_path):
    runs = ["101010", "111111"]
    rows = {"101010": "2027-01-01T10:00:00+08:00", "111111": "2027-01-01T10:00:00+08:00"}
    assert ARM(_repo(tmp_path, runs, rows)) == []


def test_a_descending_pair_is_a_break(tmp_path):
    runs = ["111111", "101010"]
    rows = {"101010": "2027-01-01T10:00:00+08:00", "111111": "2027-01-01T11:00:00+08:00"}
    assert len(ARM(_repo(tmp_path, runs, rows))) == 1


def test_the_finding_names_the_index(tmp_path):
    runs = ["111111", "101010"]
    rows = {"101010": "2027-01-01T10:00:00+08:00", "111111": "2027-01-01T11:00:00+08:00"}
    assert "benchmarks/results/dashboard/ledger-index.json" in ARM(_repo(tmp_path, runs, rows))[0]


def test_the_finding_names_the_late_run(tmp_path):
    runs = ["111111", "101010"]
    rows = {"101010": "2027-01-01T10:00:00+08:00", "111111": "2027-01-01T11:00:00+08:00"}
    assert "'101010'" in ARM(_repo(tmp_path, runs, rows))[0]


def test_the_finding_names_the_run_above_it(tmp_path):
    runs = ["111111", "101010"]
    rows = {"101010": "2027-01-01T10:00:00+08:00", "111111": "2027-01-01T11:00:00+08:00"}
    assert "'111111'" in ARM(_repo(tmp_path, runs, rows))[0]


def test_the_finding_says_the_index_walks_out_of_order(tmp_path):
    runs = ["111111", "101010"]
    rows = {"101010": "2027-01-01T10:00:00+08:00", "111111": "2027-01-01T11:00:00+08:00"}
    assert "out of the order the ledger created them" in ARM(_repo(tmp_path, runs, rows))[0]


def test_a_reversed_index_reports_every_pair(tmp_path):
    runs = ["131313", "121212", "111111"]
    rows = {
        "111111": "2027-01-01T11:00:00+08:00",
        "121212": "2027-01-01T12:00:00+08:00",
        "131313": "2027-01-01T13:00:00+08:00",
    }
    assert len(ARM(_repo(tmp_path, runs, rows))) == 2


def test_a_name_with_no_row_breaks_the_chain(tmp_path):
    runs = ["111111", "999999", "101010"]
    rows = {"101010": "2027-01-01T10:00:00+08:00", "111111": "2027-01-01T11:00:00+08:00"}
    assert ARM(_repo(tmp_path, runs, rows)) == []


def test_a_row_with_no_stamp_breaks_the_chain(tmp_path):
    runs = ["111111", "101010"]
    rows = {"101010": None, "111111": "2027-01-01T11:00:00+08:00"}
    assert ARM(_repo(tmp_path, runs, rows, raw_row=json.dumps({"run_id": "101010"}))) == []


def test_a_name_that_is_not_a_string_breaks_the_chain(tmp_path):
    runs = ["111111", 7, "101010"]
    rows = {"101010": "2027-01-01T10:00:00+08:00", "111111": "2027-01-01T11:00:00+08:00"}
    assert ARM(_repo(tmp_path, runs, rows)) == []


def test_out_of_order_pair_hidden_behind_a_blank_name_is_silent(tmp_path):
    runs = ["111111", "   ", "101010"]
    rows = {"101010": "2027-01-01T10:00:00+08:00", "111111": "2027-01-01T11:00:00+08:00"}
    assert ARM(_repo(tmp_path, runs, rows)) == []


def test_one_bad_pair_among_many_is_one_finding(tmp_path):
    runs = ["101010", "111111", "121212", "131313"]
    rows = {
        "101010": "2027-01-01T10:00:00+08:00",
        "111111": "2027-01-01T11:00:00+08:00",
        "121212": "2027-01-01T09:00:00+08:00",
        "131313": "2027-01-01T13:00:00+08:00",
    }
    assert len(ARM(_repo(tmp_path, runs, rows))) == 1

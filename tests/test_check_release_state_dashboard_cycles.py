"""The dashboard's cycle table has to walk the rounds its index lists."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._the_dashboard_cycles_walk_the_rounds_the_index_lists_unbound


def _repo(tmp_path, cycles, runs, raw_table=None, raw_index=None):
    d = tmp_path / "benchmarks" / "results" / "dashboard"
    d.mkdir(parents=True, exist_ok=True)
    (d / "dashboard.json").write_text(
        raw_table if raw_table is not None else json.dumps({"cycles": cycles}), encoding="utf-8"
    )
    (d / "ledger-index.json").write_text(
        raw_index if raw_index is not None else json.dumps({"runs": runs}), encoding="utf-8"
    )
    return tmp_path


def _cy(name, n):
    return {"run_id": name, "n": n}


def test_a_tree_with_no_dashboard_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_a_tree_with_only_the_table_is_silent(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "dashboard"
    d.mkdir(parents=True)
    (d / "dashboard.json").write_text(json.dumps({"cycles": []}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_an_unreadable_table_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, None, ["101010"], raw_table="{nope")) == []


def test_an_index_that_is_not_an_object_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, [_cy("101010", 1)], None, raw_index="[1]")) == []


def test_a_table_with_no_cycles_list_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, None, ["101010"], raw_table=json.dumps({"summary": {}}))) == []


def test_an_index_with_no_runs_list_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, [_cy("101010", 1)], None, raw_index=json.dumps({"count": 1}))) == []


def test_an_empty_pair_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, [], [])) == []


def test_one_matching_round_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, [_cy("101010", 1)], ["101010"])) == []


def test_two_matching_rounds_are_silent(tmp_path):
    assert ARM(_repo(tmp_path, [_cy("101010", 1), _cy("111111", 2)], ["101010", "111111"])) == []


def test_a_row_name_the_index_does_not_put_there_is_a_break(tmp_path):
    assert len(ARM(_repo(tmp_path, [_cy("111111", 1)], ["101010"]))) == 1


def test_the_finding_names_the_table(tmp_path):
    got = ARM(_repo(tmp_path, [_cy("111111", 1)], ["101010"]))
    assert "benchmarks/results/dashboard/dashboard.json" in got[0]


def test_the_finding_names_the_index(tmp_path):
    got = ARM(_repo(tmp_path, [_cy("111111", 1)], ["101010"]))
    assert "benchmarks/results/dashboard/ledger-index.json" in got[0]


def test_the_finding_carries_both_names(tmp_path):
    got = ARM(_repo(tmp_path, [_cy("111111", 1)], ["101010"]))
    assert "'111111'" in got[0] and "'101010'" in got[0]


def test_the_finding_says_the_two_halves_differ(tmp_path):
    got = ARM(_repo(tmp_path, [_cy("111111", 1)], ["101010"]))
    assert "describe different rounds" in got[0]


def test_a_wrong_rank_is_a_break(tmp_path):
    got = ARM(_repo(tmp_path, [_cy("101010", 7)], ["101010"]))
    assert len(got) == 1 and "position 1" in got[0]


def test_a_rank_that_is_not_a_number_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, [{"run_id": "101010", "n": "1"}], ["101010"])) == []


def test_a_permuted_pair_reports_each_displaced_round(tmp_path):
    cycles = [_cy("111111", 1), _cy("101010", 2)]
    got = ARM(_repo(tmp_path, cycles, ["101010", "111111"]))
    assert len(got) == 2


def test_a_cycle_that_is_not_an_object_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, [7, _cy("111111", 2)], ["101010", "111111"])) == []


def test_a_table_longer_than_the_index_is_silent_past_the_end(tmp_path):
    cycles = [_cy("101010", 1), _cy("111111", 2)]
    assert ARM(_repo(tmp_path, cycles, ["101010"])) == []

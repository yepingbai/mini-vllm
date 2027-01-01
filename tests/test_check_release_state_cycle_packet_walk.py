"""The cycles page packet has to name the round its index lists at that position."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._the_cycle_packet_walks_the_rounds_the_index_lists_unbound


def _repo(tmp_path, cycles, runs, raw_packet=None, raw_index=None):
    d = tmp_path / "benchmarks" / "results" / "dashboard"
    d.mkdir(parents=True, exist_ok=True)
    body = raw_packet if raw_packet is not None else json.dumps({"cycles": cycles})
    (d / "live-cycles-data.js").write_text(
        "/* generated */\nwindow.__CYCLES__ = " + body + ";\n", encoding="utf-8"
    )
    (d / "ledger-index.json").write_text(
        raw_index if raw_index is not None else json.dumps({"runs": runs}), encoding="utf-8"
    )
    return tmp_path


def _cy(name):
    return {"run_id": name}


def test_a_tree_with_no_packet_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_a_tree_with_only_the_packet_is_silent(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "dashboard"
    d.mkdir(parents=True)
    (d / "live-cycles-data.js").write_text('window.__CYCLES__ = {"cycles": []};', encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_packet_without_payload_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, None, ["101010"], raw_packet="")) == []


def test_a_packet_that_is_not_json_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, None, ["101010"], raw_packet="{nope")) == []


def test_a_payload_that_is_not_an_object_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, None, ["101010"], raw_packet="[1, 2]")) == []


def test_an_unreadable_index_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, [_cy("101010")], None, raw_index="{nope")) == []


def test_an_index_that_is_not_an_object_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, [_cy("101010")], None, raw_index="[1]")) == []


def test_a_packet_with_no_cycles_list_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, None, ["101010"], raw_packet=json.dumps({"gate": 1.03}))) == []


def test_an_index_with_no_runs_list_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, [_cy("101010")], None, raw_index=json.dumps({"count": 1}))) == []


def test_an_empty_pair_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, [], [])) == []


def test_one_matching_round_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, [_cy("101010")], ["101010"])) == []


def test_two_matching_rounds_are_silent(tmp_path):
    assert ARM(_repo(tmp_path, [_cy("101010"), _cy("111111")], ["101010", "111111"])) == []


def test_a_name_the_index_does_not_put_there_is_a_break(tmp_path):
    assert len(ARM(_repo(tmp_path, [_cy("111111")], ["101010"]))) == 1


def test_two_rounds_in_the_wrong_order_are_a_break(tmp_path):
    assert len(ARM(_repo(tmp_path, [_cy("111111"), _cy("101010")], ["101010", "111111"]))) == 2


def test_the_finding_names_the_packet(tmp_path):
    assert "benchmarks/results/dashboard/live-cycles-data.js" in ARM(
        _repo(tmp_path, [_cy("111111")], ["101010"])
    )[0]


def test_the_finding_names_the_index(tmp_path):
    assert "benchmarks/results/dashboard/ledger-index.json" in ARM(
        _repo(tmp_path, [_cy("111111")], ["101010"])
    )[0]


def test_the_finding_names_both_rounds(tmp_path):
    finding = ARM(_repo(tmp_path, [_cy("111111")], ["101010"]))[0]
    assert "'111111'" in finding and "'101010'" in finding


def test_a_position_past_the_end_of_the_index_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, [_cy("101010"), _cy("111111")], ["101010"])) == []


def test_a_cycle_that_is_not_an_object_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, ["101010"], ["202020"])) == []

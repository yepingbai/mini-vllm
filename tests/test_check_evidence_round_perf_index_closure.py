"""A230 -- a round's perf_index must be the geometric mean of its own case ratios."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _gm(*ratios):
    product = 1.0
    for ratio in ratios:
        product *= ratio
    return product ** (1.0 / len(ratios))


def _round(number, ratios, perf_index="auto", **extra):
    round_ = {"round": number, "order": "ABBA", "start_order": "baseline-first"}
    round_.update(ratios)
    if perf_index == "auto":
        round_["perf_index"] = _gm(*ratios.values())
    elif perf_index is not None:
        round_["perf_index"] = perf_index
    round_.update(extra)
    return round_


def _row(tmp_path, run_id, rounds=None, payload="auto"):
    path = tmp_path / "benchmarks" / "ledger" / ("%s.json" % run_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    if payload != "auto":
        path.write_text(payload, encoding="utf-8")
        return path
    row = {"run_id": run_id, "perf_index": 1.05, "decision": "accepted",
           "rounds": rounds if rounds is not None else []}
    path.write_text(json.dumps(row), encoding="utf-8")
    return path


def _scan(tmp_path, ledger=True):
    if ledger:
        (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_round_perf_index_closure(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_round_whose_index_closes_is_clean(tmp_path):
    _row(tmp_path, "033005", [_round(1, {"decode_b8": 1.08, "decode_b1": 1.03,
                                         "prefill_512": 1.27})])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 1, 0, 0]


def test_a_round_whose_index_does_not_close_warns(tmp_path):
    _row(tmp_path, "033005", [_round(1, {"decode_b8": 1.08, "decode_b1": 1.03,
                                         "prefill_512": 1.27}, perf_index=1.30)])
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert counts == [1, 1, 0, 1, 0]
    assert rep[0]["level"] == "WARN"


def test_the_warning_names_the_round_case_set_and_both_numbers(tmp_path):
    _row(tmp_path, "033005", [_round(3, {"decode_b8": 1.0, "decode_b1": 1.0,
                                         "prefill_512": 1.0}, perf_index=1.25)])
    rep, _ = _scan(tmp_path)
    message = rep[0]["msg"]
    assert "round 3" in message
    assert "decode_b8" in message and "prefill_512" in message
    assert "1.25" in message
    assert "1.0" in message


def test_the_warning_cites_the_row_it_came_from(tmp_path):
    path = _row(tmp_path, "033005", [_round(1, {"decode_b8": 1.08, "decode_b1": 1.03},
                                            perf_index=1.30)])
    rep, _ = _scan(tmp_path)
    assert rep[0]["path"] == str(path)


def test_each_row_is_reported_once_however_many_rounds_drift(tmp_path):
    _row(tmp_path, "033005", [_round(1, {"decode_b8": 1.08, "decode_b1": 1.03}, perf_index=1.3),
                              _round(2, {"decode_b8": 1.08, "decode_b1": 1.03}, perf_index=1.4),
                              _round(3, {"decode_b8": 1.08, "decode_b1": 1.03}, perf_index=1.5)])
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert counts == [1, 3, 0, 3, 0]


def test_a_drifting_round_is_found_even_when_its_neighbour_closes(tmp_path):
    _row(tmp_path, "033005", [_round(1, {"decode_b8": 1.08, "decode_b1": 1.03}),
                              _round(2, {"decode_b8": 1.08, "decode_b1": 1.03}, perf_index=1.4)])
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert counts == [1, 2, 1, 1, 0]
    assert "round 2" in rep[0]["msg"]


def test_a_round_with_fewer_than_two_ratios_makes_no_claim(tmp_path):
    _row(tmp_path, "033005", [_round(1, {"decode_b8": 1.08}, perf_index=1.9)])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0, 0, 1]


def test_a_round_without_a_perf_index_makes_no_claim(tmp_path):
    _row(tmp_path, "033005", [_round(1, {"decode_b8": 1.08, "decode_b1": 1.03},
                                     perf_index=None)])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0, 0, 1]


def test_a_non_positive_ratio_makes_no_claim(tmp_path):
    _row(tmp_path, "033005", [_round(1, {"decode_b8": 0.0, "decode_b1": 1.03}, perf_index=0.5)])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0, 0, 1]


def test_a_boolean_ratio_makes_no_claim(tmp_path):
    _row(tmp_path, "033005", [_round(1, {"decode_b8": True, "decode_b1": 1.03},
                                     perf_index=1.03),
                              _round(2, {"decode_b8": 1.08, "decode_b1": 1.03})])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 2, 1, 0, 1]


def test_a_row_without_rounds_makes_no_claim(tmp_path):
    _row(tmp_path, "033005", [])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0, 0]


def test_a_broken_row_is_skipped(tmp_path):
    _row(tmp_path, "033005", payload="{not json")
    _row(tmp_path, "033006", [_round(1, {"decode_b8": 1.08, "decode_b1": 1.03})])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 1, 0, 0]


def test_a_tree_without_a_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_round_perf_index_closure(rep, [str(tmp_path / "empty")], counts)
    assert rep == []
    assert counts == [0, 0, 0, 0, 0]


def test_a_ledger_dir_that_is_gone_claims_nothing(tmp_path):
    (tmp_path / "benchmarks").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_round_perf_index_closure(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [0, 0, 0, 0, 0]

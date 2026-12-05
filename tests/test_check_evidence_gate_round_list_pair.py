"""A245 -- the two artifacts of one gate run must record the same rounds.

``gate.json`` and the ``comparison.json`` beside it each keep a ``rounds`` list. A241 sets
the two verdicts against each other and A230 walks the ratios inside one list, but the
lists were never counted side by side, so one file could record four rounds and the other
three. The arm requires equal length and, for round objects, equal labels.
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _dir(tmp_path, name="045005", gate=None, comp=None):
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "ledger.jsonl").write_text("", encoding="utf-8")
    gdir = repo / "benchmarks" / "results" / "gates" / name
    gdir.mkdir(parents=True, exist_ok=True)
    if gate is not None:
        (gdir / "gate.json").write_text(json.dumps(gate), encoding="utf-8")
    if comp is not None:
        (gdir / "comparison.json").write_text(json.dumps(comp), encoding="utf-8")
    return ledger


def _rounds(n=4, order="cb"):
    return [{"round": i + 1, "order": order if i % 2 == 0 else "bc", "start_order": order,
             "perf_index": 1.0} for i in range(n)]


def _scan(paths):
    rep, counts = [], []
    ce.check_gate_round_list_pair(rep, paths, counts)
    return rep, counts


def test_two_lists_of_four_close(tmp_path):
    ledger = _dir(tmp_path, gate={"rounds": _rounds()}, comp={"rounds": _rounds()})
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [1, 1, 0, 0]


def test_bare_numbers_compare_by_length(tmp_path):
    ledger = _dir(tmp_path, gate={"rounds": [1, 2, 3, 4]}, comp={"rounds": [1.0, 2.0, 3.0, 4.0]})
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [1, 1, 0, 0]


def test_short_list_is_reported(tmp_path):
    ledger = _dir(tmp_path, gate={"rounds": _rounds(4)}, comp={"rounds": _rounds(3)})
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert rep[0]["check"] == "A245-gate-round-list-pair"
    assert rep[0]["level"] == "WARN"
    assert "4 round(s)" in rep[0]["msg"]
    assert counts == [1, 0, 1, 0]


def test_bare_number_length_split_is_reported(tmp_path):
    ledger = _dir(tmp_path, gate={"rounds": [1, 2, 3, 4]}, comp={"rounds": [1, 2, 3]})
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert counts == [1, 0, 1, 0]


def test_round_label_split_is_reported(tmp_path):
    left = _rounds()
    right = _rounds()
    right[1]["round"] = 9
    ledger = _dir(tmp_path, gate={"rounds": left}, comp={"rounds": right})
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert "round 2 round" in rep[0]["msg"]
    assert counts == [1, 0, 0, 1]


def test_order_split_is_reported(tmp_path):
    left = _rounds()
    right = _rounds()
    right[0]["order"] = "bc"
    ledger = _dir(tmp_path, gate={"rounds": left}, comp={"rounds": right})
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert "order" in rep[0]["msg"]
    assert counts == [1, 0, 0, 1]


def test_per_round_rounding_is_not_a_split(tmp_path):
    left = _rounds()
    right = _rounds()
    left[0]["perf_index"] = 1.0057
    right[0]["perf_index"] = 1.0056534208389334
    ledger = _dir(tmp_path, gate={"rounds": left}, comp={"rounds": right})
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [1, 1, 0, 0]


def test_label_missing_on_one_side_makes_no_claim(tmp_path):
    left = _rounds()
    right = _rounds()
    del right[2]["start_order"]
    ledger = _dir(tmp_path, gate={"rounds": left}, comp={"rounds": right})
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [1, 1, 0, 0]


def test_mixed_shapes_make_no_claim(tmp_path):
    ledger = _dir(tmp_path, gate={"rounds": _rounds()}, comp={"rounds": [1.0, 2.0, 3.0, 4.0]})
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_empty_lists_make_no_claim(tmp_path):
    ledger = _dir(tmp_path, gate={"rounds": []}, comp={"rounds": []})
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_directory_without_both_artifacts_is_silent(tmp_path):
    ledger = _dir(tmp_path, gate={"rounds": _rounds()}, comp=None)
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_rounds_that_are_not_lists_make_no_claim(tmp_path):
    ledger = _dir(tmp_path, gate={"rounds": 4}, comp={"rounds": [1, 2, 3, 4]})
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_unreadable_artifact_is_skipped(tmp_path):
    ledger = _dir(tmp_path, gate={"rounds": _rounds()}, comp={"rounds": _rounds()})
    bad = os.path.join(os.path.dirname(os.path.dirname(str(ledger))),
                       "benchmarks", "results", "gates", "045005", "comparison.json")
    with open(bad, "w", encoding="utf-8") as f:
        f.write("{not json")
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_tree_without_ledger_root_is_silent(tmp_path):
    rep, counts = _scan([str(tmp_path / "nowhere")])
    assert rep == []
    assert counts == [0, 0, 0, 0]

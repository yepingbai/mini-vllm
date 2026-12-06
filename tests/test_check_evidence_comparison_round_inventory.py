"""A152: a comparison's rounds array must be the sequence its design claims."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _round(n):
    return {"round": n, "order": "ABBA", "start_order": "baseline-first",
            "decode_b1": 1.01, "decode_b8": 1.02, "prefill_512": 1.03,
            "perf_index": 1.02}


def _repo(tmp_path, rounds=None, said=4, sub="repo"):
    repo = tmp_path / sub
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    g = repo / "benchmarks" / "results" / "gates" / "001001"
    g.mkdir(parents=True)
    data = {"kind": "gate", "run_id": "001001", "config": {}}
    if said is not None:
        data["config"]["rounds"] = said
    if rounds is not None:
        data["rounds"] = rounds
    (g / "comparison.json").write_text(json.dumps(data), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_comparison_round_inventory(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_four_pass_run_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [_round(i) for i in range(1, 5)]))
    assert rep == []
    assert counts == [1, 2, 0]


def test_a_missing_pass_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [_round(1), _round(2), _round(3)]))
    assert len(rep) == 1
    assert "A152-comparison-round-inventory" in rep[0]["check"]
    assert "config.rounds=4" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_a_gap_in_the_numbering_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [_round(1), _round(2), _round(4), _round(5)]))
    assert len(rep) == 1
    assert "1, 2, 4, 5" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_a_repeated_number_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [_round(1), _round(1), _round(2), _round(3)]))
    assert len(rep) == 1
    assert counts == [1, 2, 1]


def test_unnumbered_entries_are_reported(tmp_path):
    rounds = [_round(1), _round(2), _round(3), {"order": "ABBA"}]
    rep, counts = _scan(_repo(tmp_path, rounds))
    assert len(rep) == 1
    assert counts == [1, 2, 1]


def test_an_absent_config_count_is_judged_on_numbering(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [_round(i) for i in range(1, 5)], said=None))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_config_count_without_numbering_still_relies_on_it(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [_round(1), _round(2)], said=2))
    assert rep == []
    assert counts == [1, 2, 0]


def test_both_identities_can_fail_at_once(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [_round(1), _round(3)], said=4))
    assert len(rep) == 2
    assert counts == [1, 2, 2]


def test_a_file_without_rounds_is_not_read(tmp_path):
    rep, counts = _scan(_repo(tmp_path, None))
    assert rep == []
    assert counts == [0, 0, 0]

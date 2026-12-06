"""A80: a row must keep exactly the rounds its own config declares."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, rows=None):
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    for name, row in (rows or {}).items():
        (ledger / f"{name}.json").write_text(json.dumps(row), encoding="utf-8")
    return ledger


def _row(run_id, rounds=4, config_rounds=4, numbers=None):
    nums = list(range(1, rounds + 1)) if numbers is None else numbers
    return {"run_id": run_id,
            "config": {"rounds": config_rounds},
            "rounds": [{"round": n, "perf_index": 1.0} for n in nums]}


def _scan(ledger):
    rep, counts = [], []
    ce.check_round_inventory(rep, [str(ledger)], counts)
    return rep, counts


def test_four_declared_and_four_kept_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"120000": _row("120000")}))
    assert rep == []
    assert counts == [1, 2, 0]


def test_a_lost_round_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"120000": _row("120000", rounds=2, config_rounds=4,
                                                        numbers=[1, 2])}))
    assert len(rep) == 1
    assert rep[0]["check"] == "A80-round-inventory-drift"
    assert rep[0]["level"] == "WARN"
    assert "rounds=4" in rep[0]["msg"] and "keeps 2" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_a_gap_in_the_numbering_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"120000": _row("120000", numbers=[1, 3, 4, 4])}))
    assert len(rep) == 1
    assert "[1, 3, 4, 4]" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_duplicate_numbers_are_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"120000": _row("120000", numbers=[1, 2, 2, 3])}))
    assert len(rep) == 1
    assert counts == [1, 2, 1]


def test_an_unnumbered_round_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"120000": _row("120000", numbers=[1, 2, 3, None])}))
    assert len(rep) == 1
    assert counts == [1, 2, 1]


def test_a_row_without_rounds_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"120000": {"run_id": "120000",
                                                   "config": {"rounds": 4}}}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_row_without_a_declared_round_count_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"120000": {"run_id": "120000",
                                                    "rounds": [{"round": 1}]}}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_empty_rounds_list_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"120000": {"run_id": "120000",
                                                    "config": {"rounds": 4},
                                                    "rounds": []}}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_two_rows_are_each_counted_once(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"120000": _row("120000"),
                                         "130000": _row("130000")}))
    assert rep == []
    assert counts == [2, 4, 0]

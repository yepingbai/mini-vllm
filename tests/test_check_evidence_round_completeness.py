"""A81: every stored round must carry all the cases the row declares."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

CASES = ["decode_b8", "decode_b1", "prefill_512"]


def _repo(tmp_path, rows=None):
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    for name, row in (rows or {}).items():
        (ledger / f"{name}.json").write_text(json.dumps(row), encoding="utf-8")
    return ledger


def _round(n, **over):
    row = {"round": n, "decode_b8": 1.01, "decode_b1": 1.02,
           "prefill_512": 1.03, "perf_index": 1.02}
    row.update(over)
    return row


def _row(run_id, rounds=None, cases=CASES):
    return {"run_id": run_id, "config": {"cases": cases, "rounds": 2},
            "rounds": rounds if rounds is not None else [_round(1), _round(2)]}


def _scan(ledger):
    rep, counts = [], []
    ce.check_round_completeness(rep, [str(ledger)], counts)
    return rep, counts


def test_two_complete_rounds_are_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"120000": _row("120000")}))
    assert rep == []
    assert counts == [1, 8, 0]


def test_a_round_that_lost_a_case_is_flagged(tmp_path):
    rounds = [_round(1), _round(2, prefill_512=None)]
    rep, counts = _scan(_repo(tmp_path, {"120000": _row("120000", rounds=rounds)}))
    assert len(rep) == 1
    assert rep[0]["check"] == "A81-round-incomplete"
    assert rep[0]["level"] == "WARN"
    assert "prefill_512" in rep[0]["msg"] and "round 2" in rep[0]["msg"]
    assert counts == [1, 8, 1]


def test_a_non_positive_ratio_is_flagged(tmp_path):
    rounds = [_round(1, decode_b8=0.0), _round(2)]
    rep, counts = _scan(_repo(tmp_path, {"120000": _row("120000", rounds=rounds)}))
    assert len(rep) == 1
    assert "decode_b8" in rep[0]["msg"]
    assert counts == [1, 8, 1]


def test_a_round_without_an_index_is_flagged(tmp_path):
    rounds = [_round(1), _round(2, perf_index=None)]
    rep, counts = _scan(_repo(tmp_path, {"120000": _row("120000", rounds=rounds)}))
    assert len(rep) == 1
    assert "no finite perf_index" in rep[0]["msg"]
    assert counts == [1, 8, 1]


def test_a_round_entry_that_is_not_an_object_is_flagged(tmp_path):
    rounds = [_round(1), "round 2"]
    rep, counts = _scan(_repo(tmp_path, {"120000": _row("120000", rounds=rounds)}))
    assert len(rep) == 1
    assert "not an object" in rep[0]["msg"]
    assert counts == [1, 5, 1]


def test_the_declared_cases_come_from_config_not_from_the_round(tmp_path):
    row = _row("120000", rounds=[_round(1), _round(2)])
    row["config"]["cases"] = CASES + ["decode_b16"]
    rep, counts = _scan(_repo(tmp_path, {"120000": row}))
    assert len(rep) == 2
    assert all("decode_b16" in r["msg"] for r in rep)
    assert counts == [1, 10, 2]


def test_the_cases_fall_back_to_the_metrics_keys(tmp_path):
    row = _row("120000")
    del row["config"]
    row["metrics"] = {c: {} for c in CASES}
    rep, counts = _scan(_repo(tmp_path, {"120000": row}))
    assert rep == []
    assert counts == [1, 8, 0]


def test_a_row_without_rounds_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"120000": {"run_id": "120000",
                                                   "config": {"cases": CASES}}}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_row_without_declared_cases_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"120000": {"run_id": "120000",
                                                   "rounds": [_round(1)]}}))
    assert rep == []
    assert counts == [0, 0, 0]

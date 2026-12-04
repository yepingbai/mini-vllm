"""A65: a gate's stated index must be the product its own ratios give."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _geomean(*values):
    return (values[0] * values[1] * values[2]) ** (1.0 / 3.0)


def _comparison(run_id="120000", rounds=None, ratios=(1.05, 1.06, 1.02),
                index=None, round_indexes=None):
    """A comparison.json shaped like run_gate.py writes, from the given ratios."""
    b1, b8, pre = ratios
    if rounds is None:
        rounds = [{"round": 1, "order": "ABBA", "start_order": "baseline-first",
                   "decode_b1": b1, "decode_b8": b8, "prefill_512": pre,
                   "perf_index": _geomean(b1, b8, pre)}]
    if round_indexes is not None:
        for row, value in zip(rounds, round_indexes):
            row["perf_index"] = value
    return {
        "kind": "gate_comparison",
        "run_id": run_id,
        "rounds": rounds,
        "metrics": {
            "decode_b8": {"baseline": {}, "candidate": {}, "ratio_tok_s": b8},
            "decode_b1": {"baseline": {}, "candidate": {}, "ratio_tok_s": b1},
            "prefill_512": {"baseline": {}, "candidate": {},
                            "ratio_ttft_base_over_candidate": pre},
        },
        "perf_index": _geomean(b1, b8, pre) if index is None else index,
    }


def _repo(tmp_path, data):
    ledger = tmp_path / "repo" / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    gates = tmp_path / "repo" / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    run_id = data.get("run_id", "120000")
    (gates / run_id).mkdir()
    (gates / run_id / "comparison.json").write_text(json.dumps(data),
                                                    encoding="utf-8")
    return ledger


def _scan(root):
    rep, counts = [], []
    ce.check_gate_arithmetic(rep, [str(root)], counts)
    return rep, counts


def test_consistent_artifact_is_quiet(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _comparison()))
    assert rep == []
    assert counts == [1, 2, 0]


def test_two_rounds_are_both_re_derived(tmp_path):
    rounds = [
        {"round": 1, "decode_b1": 1.05, "decode_b8": 1.06, "prefill_512": 1.02,
         "perf_index": _geomean(1.05, 1.06, 1.02)},
        {"round": 2, "decode_b1": 0.99, "decode_b8": 1.01, "prefill_512": 1.00,
         "perf_index": _geomean(0.99, 1.01, 1.00)},
    ]
    rep, counts = _scan(_repo(tmp_path, _comparison(rounds=rounds)))
    assert rep == []
    assert counts == [1, 3, 0]


def test_top_level_index_that_does_not_follow_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _comparison(index=1.20)))
    assert len(rep) == 1
    assert rep[0]["check"] == "A65-gate-arithmetic-drift"
    assert rep[0]["level"] == "WARN"
    assert "states perf_index=1.2" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_round_index_that_does_not_follow_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _comparison(round_indexes=[1.5])))
    assert len(rep) == 1
    assert "round 1" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_round_with_a_lost_case_is_skipped_not_guessed(tmp_path):
    rounds = [{"round": 1, "decode_b1": 1.05, "decode_b8": None,
               "prefill_512": 1.02, "perf_index": 1.9}]
    rep, counts = _scan(_repo(tmp_path, _comparison(rounds=rounds)))
    assert rep == []
    assert counts == [1, 1, 0]


def test_ratio_that_is_not_a_usable_number_is_skipped(tmp_path):
    data = _comparison()
    data["metrics"]["decode_b8"]["ratio_tok_s"] = 0.0
    rep, counts = _scan(_repo(tmp_path, data))
    assert rep == []
    assert counts == [1, 1, 0]


def test_missing_gates_directory_is_quiet(tmp_path):
    ledger = tmp_path / "repo" / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    rep, counts = _scan(ledger)
    assert rep == []
    assert counts == [0, 0, 0]

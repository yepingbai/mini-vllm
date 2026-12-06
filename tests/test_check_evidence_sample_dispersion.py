"""A66: a gate's sample count and CV must be the ones its own samples give."""
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

PRIMARY = [100.0, 104.0, 96.0, 100.0]
TTFT = [2000.0, 2020.0, 1980.0, 2000.0]


def _cv(values):
    return statistics.pstdev(values) / statistics.fmean(values)


def _side(primary=PRIMARY, ttft=TTFT, samples=None, pcv="auto", tcv="auto"):
    item = {"primary_tok_s_values": list(primary), "ttft_values": list(ttft)}
    item["samples"] = len(primary) if samples is None else samples
    item["primary_tok_s_cv"] = _cv(primary) if pcv == "auto" else pcv
    item["ttft_cv"] = _cv(ttft) if tcv == "auto" else tcv
    return item


def _comparison(**sides):
    base = _side(**sides.get("baseline", {}))
    cand = _side(**sides.get("candidate", {}))
    return {
        "kind": "gate_comparison",
        "run_id": "120000",
        "metrics": {
            "decode_b8": {"baseline": dict(base), "candidate": dict(cand)},
        },
    }


def _repo(tmp_path, data):
    ledger = tmp_path / "repo" / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    gates = tmp_path / "repo" / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    d = gates / data.get("run_id", "120000")
    d.mkdir()
    (d / "comparison.json").write_text(json.dumps(data), encoding="utf-8")
    return ledger


def _scan(root):
    rep, counts = [], []
    ce.check_sample_dispersion(rep, [str(root)], counts)
    return rep, counts


def test_consistent_block_is_quiet(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _comparison()))
    # 2 sides x (1 sample count + 2 cv fields)
    assert rep == []
    assert counts == [1, 6, 0]


def test_understated_cv_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _comparison(
        candidate={"pcv": 0.01})))
    assert len(rep) == 1
    assert rep[0]["check"] == "A66-dispersion-drift"
    assert rep[0]["level"] == "WARN"
    assert "primary_tok_s_cv" in rep[0]["msg"]
    assert counts == [1, 6, 1]


def test_understated_ttft_cv_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _comparison(
        baseline={"tcv": 0.0})))
    assert len(rep) == 1
    assert "ttft_cv" in rep[0]["msg"]
    assert counts == [1, 6, 1]


def test_sample_count_that_beats_the_vector_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _comparison(
        baseline={"samples": 8})))
    assert len(rep) == 1
    assert "states samples=8" in rep[0]["msg"]
    assert "keeps 4 primary sample(s)" in rep[0]["msg"]
    assert counts == [1, 6, 1]


def test_one_sample_records_no_cv_and_agrees(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _comparison(
        baseline={"primary": [100.0], "ttft": [2000.0],
                  "pcv": None, "tcv": None})))
    assert rep == []
    assert counts == [1, 6, 0]


def test_cv_where_the_vector_gives_none_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _comparison(
        baseline={"primary": [100.0], "pcv": 0.02})))
    assert len(rep) == 1
    assert "records primary_tok_s_cv=0.02" in rep[0]["msg"]
    assert counts == [1, 6, 1]


def test_missing_gates_directory_is_quiet(tmp_path):
    ledger = tmp_path / "repo" / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    rep, counts = _scan(ledger)
    assert rep == []
    assert counts == [0, 0, 0]

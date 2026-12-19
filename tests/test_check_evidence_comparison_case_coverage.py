"""A154: a comparison must pool all three cases its index divides."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

THREE = ["decode_b1", "decode_b8", "prefill_512"]


def _block():
    return {"ratio_tok_s": 1.01,
            "baseline": {"out_tok_s": 1.0},
            "candidate": {"out_tok_s": 1.01}}


def _repo(tmp_path, cases=None, listed=None, sub="repo"):
    repo = tmp_path / sub
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    g = repo / "benchmarks" / "results" / "gates" / "001001"
    g.mkdir(parents=True)
    data = {"kind": "gate", "run_id": "001001", "config": {}}
    if cases is not None:
        data["metrics"] = {c: _block() for c in cases}
    if listed is not _DROP:
        data["config"]["cases"] = THREE if listed is None else listed
    (g / "comparison.json").write_text(json.dumps(data), encoding="utf-8")
    return repo


class _Drop(object):
    pass


_DROP = _Drop()


def _scan(repo):
    rep, counts = [], []
    ce.check_comparison_case_coverage(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_three_cases_and_three_listed_are_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, cases=THREE))
    assert rep == []
    assert counts == [1, 2, 0]


def test_a_metrics_block_missing_a_case_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, cases=THREE[:2]))
    assert len(rep) == 1
    assert "A154-comparison-case-coverage" in rep[0]["check"]
    assert "prefill_512" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_an_extra_pooled_case_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, cases=THREE + ["decode_b16"]))
    assert len(rep) == 1
    assert "decode_b16" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_a_config_listing_a_case_the_gate_never_pooled_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, cases=THREE, listed=THREE + ["decode_b16"]))
    assert len(rep) == 1
    assert "config.cases" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_a_config_omitting_a_pooled_case_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, cases=THREE, listed=THREE[:2]))
    assert len(rep) == 1
    assert "config.cases" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_a_config_without_a_cases_list_is_not_compared(tmp_path):
    rep, counts = _scan(_repo(tmp_path, cases=THREE, listed=_DROP))
    assert rep == []
    assert counts == [1, 1, 0]


def test_both_sets_can_drift_at_once(tmp_path):
    rep, counts = _scan(_repo(tmp_path, cases=["decode_b1"], listed=["decode_b8"]))
    assert len(rep) == 2
    assert counts == [1, 2, 2]


def test_a_file_without_metrics_is_not_read(tmp_path):
    rep, counts = _scan(_repo(tmp_path, cases=None))
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_empty_metrics_object_is_not_read(tmp_path):
    repo = _repo(tmp_path, cases=None)
    g = repo / "benchmarks" / "results" / "gates" / "001001" / "comparison.json"
    data = json.loads(g.read_text(encoding="utf-8"))
    data["metrics"] = {}
    g.write_text(json.dumps(data), encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]

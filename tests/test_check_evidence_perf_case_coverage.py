"""A140: a gate comparison must carry all three frozen perf cases."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

THREE = ["decode_b1", "decode_b8", "prefill_512"]


def _block(value=1.0):
    return {"baseline": {"primary_tok_s": value}, "candidate": {"primary_tok_s": value}}


def _repo(tmp_path, cases=THREE, declared=THREE, write_config=True, sub="repo"):
    repo = tmp_path / sub
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    gates = repo / "benchmarks" / "results" / "gates"
    d = gates / "001000"
    d.mkdir(parents=True)
    data = {"metrics": {case: _block() for case in cases}}
    if write_config:
        data["config"] = {"cases": list(declared)}
    (d / "comparison.json").write_text(json.dumps(data), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_perf_case_coverage(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_complete_comparison_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 2, 0]


def test_a_dropped_case_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, cases=THREE[:2], declared=THREE[:2]))
    assert len(rep) == 1
    assert "A140-perf-case-coverage" in rep[0]["check"]
    assert "prefill_512" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_an_extra_case_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, cases=THREE + ["decode_b16"],
                              declared=THREE + ["decode_b16"]))
    assert len(rep) == 1
    assert "decode_b16" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_a_config_that_names_another_case_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, declared=["decode_b1", "decode_b8",
                                                  "prefill_256"]))
    assert len(rep) == 1
    assert "config.cases" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_a_config_that_drops_a_case_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, declared=THREE[:2]))
    assert len(rep) == 1
    assert "config.cases" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_a_comparison_without_a_config_still_checks_metrics(tmp_path):
    rep, counts = _scan(_repo(tmp_path, cases=THREE[:2], write_config=False))
    assert len(rep) == 1
    assert "metrics" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_comparison_without_metrics_is_skipped(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "gates" / "001000" / "comparison.json").write_text(
        json.dumps({"config": {"cases": list(THREE)}}), encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_case_set_that_agrees_is_clean_even_when_smaller(tmp_path):
    # Nothing to compare against must not be read as agreement: the frozen three
    # is the only acceptable set, and this smaller one must still be reported.
    rep, counts = _scan(_repo(tmp_path, cases=["decode_b8"], declared=["decode_b8"]))
    assert len(rep) == 1
    assert counts == [1, 2, 1]

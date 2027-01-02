"""A125: a bundle's ratio must be the ratio of its own two numbers."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

CASES = {"decode_b1": {"baseline": 10.0, "candidate": 12.0, "ratio": 1.2},
         "prefill_512": {"baseline": 1200.0, "candidate": 1000.0, "ratio": 1.2}}


def _repo(tmp_path, bundles=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    vroot = repo / "benchmarks" / "results" / "versions"
    vroot.mkdir(parents=True)
    for name, cases in (bundles if bundles is not None else [("v001", CASES)]):
        d = vroot / name
        d.mkdir(parents=True)
        (d / "manifest.json").write_text(json.dumps({"cases": cases}),
                                         encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_bundle_ratio_arithmetic(
        rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_ratios_that_hold_are_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [2, 2, 0]


def test_a_throughput_ratio_divided_the_wrong_way_is_reported(tmp_path):
    cases = {"decode_b1": dict(CASES["decode_b1"], ratio=round(10.0 / 12.0, 6))}
    rep, counts = _scan(_repo(tmp_path, [("v001", cases)]))
    assert len(rep) == 1
    assert "A125-bundle-ratio" in rep[0]["check"]
    assert counts == [1, 0, 1]


def test_a_latency_ratio_is_divided_baseline_over_candidate(tmp_path):
    cases = {"prefill_512": dict(CASES["prefill_512"], ratio=0.8333)}
    rep, counts = _scan(_repo(tmp_path, [("v001", cases)]))
    assert len(rep) == 1
    assert counts == [1, 0, 1]


def test_a_retyped_ratio_is_reported(tmp_path):
    cases = {"decode_b1": dict(CASES["decode_b1"], ratio=1.25)}
    rep, counts = _scan(_repo(tmp_path, [("v001", cases)]))
    assert rep and counts == [1, 0, 1]


def test_a_case_without_a_ratio_makes_no_claim(tmp_path):
    cases = {"decode_b1": {"baseline": 10.0, "candidate": 12.0}}
    rep, counts = _scan(_repo(tmp_path, [("v001", cases)]))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_zero_baseline_is_skipped(tmp_path):
    cases = {"decode_b1": {"baseline": 0.0, "candidate": 12.0, "ratio": 1.2}}
    rep, counts = _scan(_repo(tmp_path, [("v001", cases)]))
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_unreadable_manifest_is_skipped(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "versions" / "v001"
     / "manifest.json").write_text("{nope", encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_one_warning_per_bundle_naming_every_case(tmp_path):
    cases = {"decode_b1": dict(CASES["decode_b1"], ratio=2.0),
             "prefill_512": dict(CASES["prefill_512"], ratio=2.0)}
    rep, counts = _scan(_repo(tmp_path, [("v001", cases)]))
    assert len(rep) == 1
    assert "decode_b1" in rep[0]["msg"] and "prefill_512" in rep[0]["msg"]
    assert counts == [2, 0, 2]

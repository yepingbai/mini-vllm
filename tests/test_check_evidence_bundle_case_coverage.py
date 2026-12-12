"""A144: a bundle's manifest must carry the three cases its index divides."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

THREE = ["decode_b1", "decode_b8", "prefill_512"]


def _repo(tmp_path, cases=THREE, csv_cases=THREE, write_csv=True, write_manifest=True,
          sub="repo"):
    repo = tmp_path / sub
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    d = repo / "benchmarks" / "results" / "versions" / "v001"
    d.mkdir(parents=True)
    if write_manifest:
        (d / "manifest.json").write_text(
            json.dumps({"version": "v001", "cases": {c: {"ratio": 1.0} for c in cases}}),
            encoding="utf-8")
    if write_csv:
        text = "case,label,unit,baseline,candidate,ratio_vs_baseline,note\n"
        for case in csv_cases:
            text += "%s,x,tok/s,1,1,1,higher_is_better\n" % case
        (d / "metrics.csv").write_text(text, encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_bundle_case_coverage(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_complete_bundle_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 2, 0]


def test_a_manifest_missing_a_case_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, cases=THREE[:2]))
    assert len(rep) == 1
    assert "A144-bundle-case-coverage" in rep[0]["check"]
    assert "prefill_512" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_a_manifest_and_csv_that_disagree_are_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, csv_cases=THREE[:2]))
    assert len(rep) == 1
    assert "metrics.csv" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_a_bundle_without_a_csv_still_checks_the_manifest(tmp_path):
    rep, counts = _scan(_repo(tmp_path, cases=THREE[:2], write_csv=False))
    assert len(rep) == 1
    assert "manifest cases" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_manifest_without_a_cases_block_is_skipped(tmp_path):
    repo = _repo(tmp_path, write_manifest=False)
    (repo / "benchmarks" / "results" / "versions" / "v001" / "manifest.json").write_text(
        json.dumps({"version": "v001"}), encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_empty_cases_block_is_skipped(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "versions" / "v001" / "manifest.json").write_text(
        json.dumps({"version": "v001", "cases": {}}), encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_bundle_without_a_manifest_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, write_manifest=False))
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_extra_case_in_the_manifest_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, cases=THREE + ["decode_b16"],
                              csv_cases=THREE + ["decode_b16"]))
    assert len(rep) == 1
    assert "decode_b16" in rep[0]["msg"]
    assert counts == [1, 2, 1]

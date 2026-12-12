"""A126: each bundle's cumulative must be the last one times its own gain."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, bundles=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    vroot = repo / "benchmarks" / "results" / "versions"
    vroot.mkdir(parents=True)
    for name, payload in (bundles if bundles is not None
                          else [("v001", {"perf_index": 1.1, "cumulative": 1.1}),
                                ("v002", {"perf_index": 1.2, "cumulative": 1.32})]):
        d = vroot / name
        d.mkdir(parents=True)
        (d / "manifest.json").write_text(json.dumps(payload), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_cumulative_chain(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_chain_that_multiplies_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [2, 2, 0]


def test_a_retyped_cumulative_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [
        ("v001", {"perf_index": 1.1, "cumulative": 1.1}),
        ("v002", {"perf_index": 1.2, "cumulative": 1.5})]))
    assert len(rep) == 1
    assert "A126-cumulative-chain" in rep[0]["check"]
    assert "v002" in rep[0]["msg"]
    assert counts == [2, 1, 1]


def test_a_revised_perf_index_breaks_the_chain(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [
        ("v001", {"perf_index": 1.1, "cumulative": 1.1}),
        ("v002", {"perf_index": 1.3, "cumulative": 1.32})]))
    assert rep and counts == [2, 1, 1]


def test_the_first_bundle_multiplies_one(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [
        ("v001", {"perf_index": 1.05, "cumulative": 1.2})]))
    assert rep and counts == [1, 0, 1]


def test_a_bundle_without_a_product_makes_no_claim(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [("v001", {"perf_index": 1.1})]))
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_unreadable_manifest_is_skipped(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "versions" / "v002"
     / "manifest.json").write_text("{nope", encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [1, 1, 0]


def test_one_warning_per_broken_bundle(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [
        ("v001", {"perf_index": 1.1, "cumulative": 1.1}),
        ("v002", {"perf_index": 1.2, "cumulative": 1.4}),
        ("v003", {"perf_index": 1.0, "cumulative": 1.4})]))
    assert len(rep) == 1
    assert counts == [3, 2, 1]


def test_no_versions_at_all(tmp_path):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]

"""A113: the ledger rows a gate artifact cites must exist in the archive."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

BASIS = ("unchanged; no timing was run this cycle. The reference is the last paired gate "
         "measurement on this base, cycle 132037's decode_b8 baseline side "
         "(ledger/132037.json metrics.decode_b8.baseline.primary_tok_s = 80.36799).")


def _repo(tmp_path, basis=BASIS, rows=("132037",), extra=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "benchmarks" / "results" / "gates" / "134408").mkdir(parents=True)
    for rid in rows:
        (repo / "benchmarks" / "ledger" / (rid + ".json")).write_text(
            json.dumps({"run_id": rid}), encoding="utf-8")
    artifact = repo / "benchmarks" / "results" / "gates" / "134408" / "no_gate.json"
    artifact.write_text(json.dumps({"cycle": "134408", "b8_tok_s": 80.37, "b8_basis": basis}),
                        encoding="utf-8")
    for name, body in (extra or {}).items():
        directory = repo / "benchmarks" / "results" / "gates" / name
        directory.mkdir(parents=True)
        (directory / "no_gate.json").write_text(json.dumps(body), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_basis_citations(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_citation_that_resolves_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_citation_to_a_removed_row_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, rows=()))
    assert len(rep) == 1
    assert "cites ledger/132037.json" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_the_row_short_form_is_read(tmp_path):
    rep, counts = _scan(_repo(tmp_path, basis="the v011 level, row 033005", rows=("033005",)))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_basis_naming_no_row_makes_no_claim(tmp_path):
    rep, counts = _scan(_repo(tmp_path, basis="unchanged; this round ran no timing."))
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_artifact_without_a_basis_makes_no_claim(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "gates" / "134408" / "no_gate.json").write_text(
        json.dumps({"cycle": "134408", "b8_tok_s": 80.37}), encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_two_citations_one_missing_counts_both(tmp_path):
    basis = "prior level (ledger/132037.json) and an older one (row 999999)"
    rep, counts = _scan(_repo(tmp_path, basis=basis))
    assert len(rep) == 1
    assert "999999" in rep[0]["msg"]
    assert counts == [2, 1, 1]


def test_the_same_missing_row_twice_warns_once(tmp_path):
    basis = "see ledger/999999.json and again ledger/999999.json"
    rep, counts = _scan(_repo(tmp_path, basis=basis, rows=()))
    assert len(rep) == 1
    assert counts == [2, 0, 2]


def test_two_artifacts_each_get_their_own_warning(tmp_path):
    extra = {"140620": {"cycle": "140620", "b8_basis": "same base, row 132037"}}
    repo = _repo(tmp_path, rows=(), extra=extra)
    rep, counts = _scan(repo)
    assert len(rep) == 2
    assert counts == [2, 0, 2]

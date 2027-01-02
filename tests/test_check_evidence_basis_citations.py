"""A113: the ledger rows a gate artifact cites must exist in the archive."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

BASIS = ("unchanged; no timing was run this cycle. The reference is the last paired gate "
         "measurement on this base, cycle 132037's decode_b8 baseline side "
         "(ledger/132037.json metrics.decode_b8.baseline.primary_tok_s = 80.36799).")

UNIT = {"decode_b8": {"baseline": {"primary_tok_s": 80.36799}}}


def _row(rid, unit=True, extra=None):
    """A ledger row shaped like the archive's: a unit, or deliberately none."""
    body = {"run_id": rid}
    if unit:
        body["metrics"] = UNIT
        body["candidate"] = {"primary_tok_s": 80.36799}
        body["baseline"] = {"primary_tok_s": 80.36799}
    else:
        body["metrics"] = None
        body["candidate"] = None
        body["baseline"] = None
    body.update(extra or {})
    return body


def _repo(tmp_path, basis=BASIS, rows=("132037",), extra=None, bodies=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "benchmarks" / "results" / "gates" / "134408").mkdir(parents=True)
    bodies = bodies or {}
    for rid in rows:
        body = bodies.get(rid, _row(rid))
        (repo / "benchmarks" / "ledger" / (rid + ".json")).write_text(
            json.dumps(body), encoding="utf-8")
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
    # ``cycle 132037`` and ``ledger/132037.json`` are two names for one row.
    assert counts == [2, 2, 0, 1, 1, 0]


def test_a_citation_to_a_removed_row_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, rows=()))
    assert len(rep) == 1
    assert "cites ledger/132037.json" in rep[0]["msg"]
    assert counts == [2, 0, 2, 1, 0, 0]


def test_the_row_short_form_is_read(tmp_path):
    rep, counts = _scan(_repo(tmp_path, basis="the v011 level, row 033005", rows=("033005",)))
    assert rep == []
    assert counts == [1, 1, 0, 1, 1, 0]


def test_a_basis_naming_no_row_makes_no_claim(tmp_path):
    rep, counts = _scan(_repo(tmp_path, basis="unchanged; this round ran no timing."))
    assert rep == []
    assert counts == [0, 0, 0, 0, 0, 0]


def test_an_artifact_without_a_basis_makes_no_claim(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "gates" / "134408" / "no_gate.json").write_text(
        json.dumps({"cycle": "134408", "b8_tok_s": 80.37}), encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0, 0, 0, 0]


def test_two_citations_one_missing_counts_both(tmp_path):
    basis = "prior level (ledger/132037.json) and an older one (row 999999)"
    rep, counts = _scan(_repo(tmp_path, basis=basis))
    assert len(rep) == 1
    assert "999999" in rep[0]["msg"]
    assert counts == [2, 1, 1, 2, 1, 0]


def test_the_same_missing_row_twice_warns_once(tmp_path):
    basis = "see ledger/999999.json and again ledger/999999.json"
    rep, counts = _scan(_repo(tmp_path, basis=basis, rows=()))
    assert len(rep) == 1
    assert counts == [2, 0, 2, 1, 0, 0]


def test_two_artifacts_each_get_their_own_warning(tmp_path):
    extra = {"140620": {"cycle": "140620", "b8_basis": "same base, row 132037"}}
    repo = _repo(tmp_path, rows=(), extra=extra)
    rep, counts = _scan(repo)
    assert len(rep) == 2
    assert counts == [3, 0, 3, 2, 0, 0]


def test_a_row_that_holds_no_unit_cannot_be_a_provenance(tmp_path):
    """The row resolves, but it has no measurement: the B8 it explains is unaudited."""
    repo = _repo(tmp_path, basis="same base, row 033005", rows=("033005",),
                 bodies={"033005": _row("033005", unit=False)})
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert rep[0]["check"] == "A113-basis-unit"
    assert rep[0]["level"] == "ERROR"
    assert "033005" in rep[0]["msg"]
    assert counts == [1, 1, 0, 1, 0, 1]


def test_a_timeline_reference_is_not_a_provenance_claim(tmp_path):
    """``at cycle 025001`` dates the number; it does not say the row measured it."""
    basis = "reused last published B8 median (no gate run this round); measured 78.76 tok/s at cycle 025001"
    repo = _repo(tmp_path, basis=basis, rows=("025001",),
                 bodies={"025001": _row("025001", unit=False)})
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [1, 1, 0, 0, 0, 0]


def test_a_full_path_is_a_provenance_claim(tmp_path):
    """``benchmarks/ledger/181004.json`` names the file the number was read from."""
    basis = "see benchmarks/ledger/181004.json for the whole run"
    repo = _repo(tmp_path, basis=basis, rows=("181004",),
                 bodies={"181004": _row("181004", unit=False)})
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert rep[0]["check"] == "A113-basis-unit"
    assert "181004" in rep[0]["msg"]
    assert counts == [1, 1, 0, 1, 0, 1]


def test_a_full_path_to_a_row_with_a_unit_is_clean(tmp_path):
    """The longer spelling earns no exemption: it passes only by holding a unit."""
    basis = "same base, benchmarks/ledger/182003.json candidate decode_b8"
    repo = _repo(tmp_path, basis=basis, rows=("182003",))
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [1, 1, 0, 1, 1, 0]


def test_a_path_and_a_short_form_count_one_row_twice(tmp_path):
    """Two spellings of one row are two claims, and the unit is read once per row."""
    basis = "row 182003, i.e. benchmarks/ledger/182003.json"
    repo = _repo(tmp_path, basis=basis, rows=("182003",),
                 bodies={"182003": _row("182003", unit=False)})
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert counts == [2, 2, 0, 1, 0, 1]


def test_a_candidate_side_unit_alone_satisfies_the_claim(tmp_path):
    """A gate row may carry the unit only on the candidate/baseline blocks."""
    body = {"run_id": "033005", "metrics": None, "candidate": {"primary_tok_s": 78.76},
            "baseline": None}
    repo = _repo(tmp_path, basis="same base, row 033005", rows=("033005",),
                 bodies={"033005": body})
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [1, 1, 0, 1, 1, 0]


def test_a_timestamp_is_not_a_row_citation(tmp_path):
    """``cycle 20261130-113000`` names a time, not the row 202611."""
    basis = "unchanged since the run stamped cycle 20261130-113000"
    repo = _repo(tmp_path, basis=basis, rows=())
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0, 0, 0, 0]


def test_a_longer_number_is_not_a_truncated_row_id(tmp_path):
    """Seven digits are not the six-digit id the first six of them spell."""
    basis = "see ledger/0330052.json (a different row) and then row 033005"
    repo = _repo(tmp_path, basis=basis, rows=("033005",))
    rep, counts = _scan(repo)
    assert rep == []
    # The long number is not a citation at all; the short one is one claim.
    assert counts == [1, 1, 0, 1, 1, 0]

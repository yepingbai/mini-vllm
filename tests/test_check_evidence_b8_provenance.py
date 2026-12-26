"""A121: a B8 stated as a version's candidate must be that version's candidate."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

CSV = """case,label,unit,baseline,candidate,ratio_vs_baseline,note
decode_b1,B1 decode,tok/s,16.1424,16.2315,1.0055,higher_is_better
decode_b8,B8 decode,tok/s,80.3032,78.7644,0.9808,higher_is_better
"""

BASIS = ("not re-measured. 78.76 is v011's decode_b8 candidate (row 033005); this "
         "cycle changed no engine file.")


def _repo(tmp_path, basis=BASIS, b8=78.76, cycles=("001000",), csv=CSV, version="v011",
          row=None, row_primary=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "benchmarks" / "results" / "gates").mkdir(parents=True)
    if version:
        vdir = repo / "benchmarks" / "results" / "versions" / version
        vdir.mkdir(parents=True)
        if csv is not None:
            (vdir / "metrics.csv").write_text(csv, encoding="utf-8")
    if row is not None:
        cell = 78.7644 if row_primary is None else row_primary
        (repo / "benchmarks" / "ledger" / (row + ".json")).write_text(json.dumps({
            "run_id": row, "decision": "accepted",
            "metrics": {"decode_b8": {"candidate": {"primary_tok_s": cell},
                                      "baseline": {"primary_tok_s": 80.3032}}},
        }), encoding="utf-8")
    for cycle in cycles:
        gdir = repo / "benchmarks" / "results" / "gates" / cycle
        gdir.mkdir(parents=True)
        (gdir / "no_gate.json").write_text(json.dumps({
            "cycle": cycle, "kind": "no_gate", "decision": "rejected",
            "perf_index": 1.0, "b8_tok_s": b8, "b8_basis": basis,
        }), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_b8_provenance(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_b8_quoting_the_frozen_candidate_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_number_the_bundle_does_not_hold_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, basis=BASIS.replace("78.76", "79.10")))
    assert len(rep) == 1
    assert "does not hold" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_a_headline_number_that_contradicts_its_provenance_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, b8=70.0))
    assert len(rep) == 1
    assert "provenance beside it disagree" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_a_version_without_a_candidate_row_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, version="v099"))
    assert len(rep) == 1
    assert "cannot be read" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_prose_that_only_mentions_a_version_makes_no_claim(tmp_path):
    rep, counts = _scan(_repo(tmp_path, basis=(
        "not re-measured; v011 is the shipped version and this cycle changed no engine file.")))
    assert rep == []
    assert counts == [0, 0, 0]


def test_the_two_decimal_print_is_accepted(tmp_path):
    rep, counts = _scan(_repo(tmp_path, b8=78.76))
    assert rep == []
    assert counts == [1, 1, 0]


def test_every_self_identified_row_is_checked(tmp_path):
    rep, counts = _scan(_repo(tmp_path, cycles=("001000", "002000")))
    assert rep == []
    assert counts == [2, 2, 0]


def test_a_tree_without_gate_dirs_makes_no_claim(tmp_path):
    repo = _repo(tmp_path)
    for child in (repo / "benchmarks" / "results" / "gates").iterdir():
        for f in child.iterdir():
            f.unlink()
        child.rmdir()
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


LEVEL_BASIS = ("unchanged; accepted v011 level = ledger/033005.json "
               "metrics.decode_b8.candidate.primary_tok_s 78.7644. No timing is claimed.")


def test_accepted_version_level_ledger_phrase_is_checked(tmp_path):
    """The second phrasing the archive uses is read, and this one is clean."""
    rep, counts = _scan(_repo(tmp_path, basis=LEVEL_BASIS, row="033005"))
    assert rep == []
    assert counts == [1, 1, 0]


def test_accepted_version_level_phrase_cannot_quote_the_baseline_side(tmp_path):
    """Quoting the row's baseline while calling it the candidate still fires."""
    rep, counts = _scan(_repo(tmp_path, basis=LEVEL_BASIS.replace("78.7644", "80.3032"),
                             row="033005"))
    assert len(rep) == 1
    assert "does not hold" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_the_named_row_cell_is_read_not_just_the_version(tmp_path):
    """A quote can match the frozen bundle and still contradict the row it cites."""
    rep, counts = _scan(_repo(tmp_path, basis=LEVEL_BASIS, row="033005",
                             row_primary=70.0))
    assert len(rep) == 1
    assert "the cited row does not hold" in rep[0]["msg"]
    assert counts == [1, 0, 1]

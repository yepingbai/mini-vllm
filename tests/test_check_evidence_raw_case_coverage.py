"""A145: a raw.json side must still carry the three cases the gate divided."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

THREE = ["decode_b1", "decode_b8", "prefill_512"]


def _repo(tmp_path, cases=THREE, candidate_cases=THREE, write_candidate=True,
          empty_case=None, sub="repo"):
    repo = tmp_path / sub
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    d = repo / "benchmarks" / "results" / "gates" / "001001"
    d.mkdir(parents=True)

    def block(case_names):
        out = {}
        for case in case_names:
            out[case] = [] if case == empty_case else [
                {"wall_s": 1.0, "out_tokens": 128, "decode_tok_s": 78.0}]
        return out

    data = {"baseline": block(cases)}
    if write_candidate:
        data["candidate"] = block(candidate_cases)
    (d / "raw.json").write_text(json.dumps(data), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_raw_case_coverage(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_complete_raw_store_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [2, 4, 0]


def test_a_baseline_missing_a_case_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, cases=THREE[:2]))
    assert len(rep) == 1
    assert "A145-raw-case-coverage" in rep[0]["check"]
    assert "prefill_512" in rep[0]["msg"]
    assert "baseline" in rep[0]["msg"]
    assert counts == [2, 3, 1]


def test_a_candidate_missing_a_case_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, candidate_cases=THREE[:2]))
    assert len(rep) == 1
    assert "candidate carries" in rep[0]["msg"]
    assert counts == [2, 3, 1]


def test_a_missing_candidate_block_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, write_candidate=False))
    assert len(rep) == 1
    assert "the candidate block is absent" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_a_case_with_no_stored_sample_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, empty_case="decode_b8"))
    assert len(rep) == 1
    assert "no sample for" in rep[0]["msg"]
    assert counts == [2, 4, 1]


def test_a_gate_dir_without_raw_json_is_skipped(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "gates" / "001001" / "raw.json").unlink()
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_unreadable_raw_json_is_left_alone(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "gates" / "001001" / "raw.json").write_text(
        "{not json", encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_raw_json_that_is_a_list_is_left_alone(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "gates" / "001001" / "raw.json").write_text(
        "[]", encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]

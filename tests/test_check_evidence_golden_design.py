"""A82: the golden workload must be the design its own faces declare."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, golden):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    path = repo / "benchmarks" / "golden" / "golden.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(golden), encoding="utf-8")
    return repo


def _golden(max_new=3, expected=3, cases=2, ids=None, prefill=512):
    ids = [f"acc-0{i + 1}" for i in range(cases)] if ids is None else ids
    return {"generation": {"max_new_tokens": max_new},
            "accuracy_cases": [{"id": ids[i] if i < len(ids) else f"acc-0{i + 1}",
                                "prompt_token_ids": [1, 2],
                                "expected_token_ids": [7] * expected}
                               for i in range(cases)],
            "perf_cases": {"decode_b1": {"prompt_token_ids": [1] * 128},
                           "decode_b8": {"prompt_token_ids": [1] * 8},
                           "prefill_512": {"prompt_token_ids": [1] * prefill}}}


def _scan(repo):
    rep, counts = [], []
    ce.check_golden_design(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_golden_that_matches_its_own_claims_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _golden()))
    assert rep == []
    assert counts == [1, 5, 0]


def test_an_expected_list_shorter_than_max_new_tokens_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _golden(max_new=4, expected=3)))
    assert len(rep) == 2
    assert all(r["check"] == "A82-golden-design-drift" for r in rep)
    assert all(r["level"] == "WARN" for r in rep)
    assert "max_new_tokens=4" in rep[0]["msg"]
    assert counts == [1, 5, 2]


def test_an_expected_list_longer_than_max_new_tokens_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _golden(max_new=2, expected=3)))
    assert len(rep) == 2
    assert counts == [1, 5, 2]


def test_a_repeated_case_id_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _golden(ids=["acc-01", "acc-01"])))
    assert len(rep) == 1
    assert "repeats an accuracy case id" in rep[0]["msg"]
    assert counts == [1, 5, 1]


def test_a_prefill_prompt_of_the_wrong_length_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _golden(prefill=128)))
    assert len(rep) == 1
    assert "prefill_512" in rep[0]["msg"] and "128" in rep[0]["msg"]
    assert counts == [1, 5, 1]


def test_a_golden_without_a_generation_block_skips_the_length_claims(tmp_path):
    golden = _golden()
    del golden["generation"]
    rep, counts = _scan(_repo(tmp_path, golden))
    assert rep == []
    assert counts == [1, 3, 0]


def test_a_golden_without_perf_cases_skips_the_prefill_claim(tmp_path):
    golden = _golden()
    del golden["perf_cases"]
    rep, counts = _scan(_repo(tmp_path, golden))
    assert rep == []
    assert counts == [1, 4, 0]


def test_a_missing_golden_is_skipped(tmp_path):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_unreadable_golden_is_skipped(tmp_path):
    repo = _repo(tmp_path, _golden())
    (repo / "benchmarks" / "golden" / "golden.json").write_text("{not json",
                                                                encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]

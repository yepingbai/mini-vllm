"""A179: an accuracy block quoted inside another artifact is still the golden's."""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

GOLDEN = {
    "schema_version": 1,
    "model": {"model_sha256": "m" * 64},
    "accuracy_cases": [
        {"id": "acc-01", "prompt": "The capital of France is",
         "expected_token_ids": [12095, 13]},
        {"id": "acc-02", "prompt": "One plus one is",
         "expected_token_ids": [16, 13]},
    ],
}


def _repo(tmp_path, golden=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "benchmarks" / "golden").mkdir(parents=True)
    path = repo / "benchmarks" / "golden" / "golden.json"
    path.write_text(json.dumps(golden or GOLDEN), encoding="utf-8")
    return repo


def _write(repo, name, data, gate=False):
    base = repo / "benchmarks" / "results"
    if gate:
        base = base / "gates" / "001001"
    base.mkdir(parents=True, exist_ok=True)
    (base / name).write_text(json.dumps(data), encoding="utf-8")
    return base / name


def _digest(repo):
    raw = (repo / "benchmarks" / "golden" / "golden.json").read_bytes()
    return hashlib.sha256(raw).hexdigest()


def _block(**over):
    blk = {"id": "acc-01", "prompt": "The capital of France is",
           "expected_token_ids": [12095, 13]}
    blk.update(over)
    return blk


def _scan(repo):
    rep, counts = [], []
    ce.check_quoted_accuracy_golden(
        rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_faithful_quote_is_clean(tmp_path):
    repo = _repo(tmp_path)
    _write(repo, "comparison.json", {"accuracy": _block()})
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [1, 2, 0]


def test_a_pinned_digest_is_rederived(tmp_path):
    repo = _repo(tmp_path)
    _write(repo, "comparison.json",
           {"accuracy": _block(golden_sha256=_digest(repo))})
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [1, 3, 0]


def test_a_stale_digest_is_reported(tmp_path):
    repo = _repo(tmp_path)
    _write(repo, "comparison.json", {"accuracy": _block(golden_sha256="a" * 64)})
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert "A179-quoted-accuracy-golden" in rep[0]["check"]
    assert "golden_sha256=aaaaaaaaaaaa" in rep[0]["msg"]
    assert counts == [1, 3, 1]


def test_a_changed_prompt_is_reported(tmp_path):
    repo = _repo(tmp_path)
    _write(repo, "no_gate.json", {"accuracy": _block(prompt="Something else")})
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert "acc-01: the quoted prompt differs" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_changed_expected_tokens_are_reported(tmp_path):
    repo = _repo(tmp_path)
    _write(repo, "no_gate.json", {"accuracy": _block(expected_token_ids=[1, 2])})
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert "the quoted expected tokens differ" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_a_foreign_model_digest_is_reported(tmp_path):
    repo = _repo(tmp_path)
    _write(repo, "comparison.json",
           {"accuracy": _block(model_sha256="b" * 64)})
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert "model_sha256=bbbbbbbbbbbb" in rep[0]["msg"]
    assert counts == [1, 3, 1]


def test_a_nested_quote_is_found(tmp_path):
    repo = _repo(tmp_path)
    _write(repo, "gate.json", {"rounds": [{"r": 1, "accuracy": {"cases": [
        _block(expected_token_ids=[9])]}}]})
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert counts == [1, 2, 1]


def test_the_standalone_certificate_is_left_to_a68(tmp_path):
    repo = _repo(tmp_path)
    _write(repo, "accuracy.json", {"cases": [_block()]}, gate=True)
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_unknown_case_id_is_tolerated(tmp_path):
    repo = _repo(tmp_path)
    _write(repo, "comparison.json", {"accuracy": _block(id="acc-99")})
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_missing_golden_skips_the_arm(tmp_path):
    repo = _repo(tmp_path)
    _write(repo, "comparison.json", {"accuracy": _block(expected_token_ids=[1])})
    (repo / "benchmarks" / "golden" / "golden.json").unlink()
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_unparseable_golden_skips_the_arm(tmp_path):
    repo = _repo(tmp_path)
    _write(repo, "comparison.json", {"accuracy": _block(expected_token_ids=[1])})
    (repo / "benchmarks" / "golden" / "golden.json").write_text("{", encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_several_quotes_are_counted(tmp_path):
    repo = _repo(tmp_path)
    _write(repo, "comparison.json", {"accuracy": _block()})
    _write(repo, "no_gate.json", {"accuracy": _block(golden_sha256="c" * 64)})
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert counts == [2, 5, 1]

"""A159: a comparison must name the golden's model, not just any model."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

MODEL = "/data/home/lucasbai/models/Qwen3-0.6B"
DIGEST = "f47f71177f32bcd101b7573ec9171e6a57f4f4d31148d38e382306f42996874b"


def _repo(tmp_path, model=MODEL, digest=DIGEST, golden_model=True, sub="repo"):
    repo = tmp_path / sub
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    golden = repo / "benchmarks" / "golden"
    golden.mkdir(parents=True)
    data = {"accuracy_cases": []}
    if golden_model:
        data["model"] = {"path": MODEL, "model_sha256": DIGEST}
    (golden / "golden.json").write_text(json.dumps(data), encoding="utf-8")
    g = repo / "benchmarks" / "results" / "gates" / "001001"
    g.mkdir(parents=True)
    comparison = {"kind": "gate_comparison", "run_id": "001001", "passed": False}
    if model is not _DROP:
        comparison["model"] = model
    if digest is not _DROP:
        comparison["model_sha256"] = digest
    (g / "comparison.json").write_text(json.dumps(comparison), encoding="utf-8")
    return repo


class _Drop(object):
    pass


_DROP = _Drop()


def _scan(repo):
    rep, counts = [], []
    ce.check_comparison_model(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_the_golden_model_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 2, 0]


def test_another_path_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, model="/tmp/other-model"))
    assert len(rep) == 1
    assert "A159-comparison-model" in rep[0]["check"]
    assert "/tmp/other-model" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_another_digest_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, digest="0" * 64))
    assert len(rep) == 1
    assert "000000000000" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_a_missing_path_is_left_to_the_other_arms(tmp_path):
    rep, counts = _scan(_repo(tmp_path, model=_DROP))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_missing_digest_is_left_to_the_other_arms(tmp_path):
    rep, counts = _scan(_repo(tmp_path, digest=_DROP))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_comparison_with_no_model_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, model=_DROP, digest=_DROP))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_golden_without_a_model_block_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, golden_model=False))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_missing_golden_is_skipped(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "golden" / "golden.json").unlink()
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_the_finding_cites_the_model_field(tmp_path):
    rep, _ = _scan(_repo(tmp_path, digest="0" * 64))
    assert rep[0]["path"].endswith("comparison.json")
    assert rep[0]["line"]

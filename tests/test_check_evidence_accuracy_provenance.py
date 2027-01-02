"""A74: an accuracy block's own digests must name the row's candidate."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

CAND = "a" * 40
OTHER = "b" * 40
MODEL = "c" * 64
OTHER_MODEL = "d" * 64


def _repo(tmp_path, rows=None):
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    for name, row in (rows or {}).items():
        (ledger / f"{name}.json").write_text(json.dumps(row), encoding="utf-8")
    return ledger


def _row(run_id, accuracy, candidate=CAND, model=MODEL):
    return {
        "run_id": run_id,
        "candidate": {"sha": candidate},
        "model": {"sha256": model},
        "accuracy": accuracy,
    }


def _scan(root):
    rep, counts = [], []
    ce.check_accuracy_provenance(rep, [str(root)], counts)
    return rep, counts


def test_digests_that_name_the_row_are_clean(tmp_path):
    root = _repo(tmp_path, {"120000": _row(
        "120000", {"git_commit": CAND, "model_sha256": MODEL, "exact": 12})})
    rep, counts = _scan(root)
    assert rep == []
    assert counts == [1, 2, 0]


def test_an_accuracy_run_of_another_commit_is_flagged(tmp_path):
    root = _repo(tmp_path, {"120000": _row(
        "120000", {"git_commit": OTHER, "model_sha256": MODEL})})
    rep, counts = _scan(root)
    assert len(rep) == 1
    assert rep[0]["check"] == "A74-accuracy-provenance-drift"
    assert rep[0]["level"] == "WARN"
    assert "b" * 12 in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_accuracy_measured_on_other_weights_is_flagged(tmp_path):
    root = _repo(tmp_path, {"120000": _row(
        "120000", {"git_commit": CAND, "model_sha256": OTHER_MODEL})})
    rep, counts = _scan(root)
    assert len(rep) == 1
    assert rep[0]["check"] == "A74-accuracy-provenance-drift"
    assert "model_sha256" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_both_digests_wrong_is_two_identities_apart(tmp_path):
    root = _repo(tmp_path, {"120000": _row(
        "120000", {"git_commit": OTHER, "model_sha256": OTHER_MODEL})})
    rep, counts = _scan(root)
    assert counts == [1, 2, 2]


def test_a_row_without_an_accuracy_block_is_skipped(tmp_path):
    root = _repo(tmp_path, {"120000": {"run_id": "120000", "decision": "rejected"}})
    rep, counts = _scan(root)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_legacy_accuracy_block_without_digests_is_not_accused(tmp_path):
    root = _repo(tmp_path, {"120000": _row("120000", {"exact": 12, "total": 12})})
    rep, counts = _scan(root)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_digest_without_a_counterpart_value_is_skipped_not_guessed(tmp_path):
    row = {"run_id": "120000", "accuracy": {"git_commit": CAND}}
    rep, counts = _scan(_repo(tmp_path, {"120000": row}))
    assert rep == []
    assert counts == [1, 0, 0]


def test_uppercase_and_whitespace_still_matches(tmp_path):
    root = _repo(tmp_path, {"120000": _row(
        "120000", {"git_commit": CAND.upper() + "  ", "model_sha256": MODEL})})
    rep, counts = _scan(root)
    assert rep == []
    assert counts == [1, 2, 0]

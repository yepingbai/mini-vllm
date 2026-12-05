"""A157: a comparison's passes must keep the measurement order they claim."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

GOOD = [("ABBA", "baseline-first"), ("BAAB", "baseline-first"),
        ("ABBA", "candidate-first"), ("BAAB", "candidate-first")]


def _repo(tmp_path, rounds=None, sub="repo"):
    repo = tmp_path / sub
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    g = repo / "benchmarks" / "results" / "gates" / "001001"
    g.mkdir(parents=True)
    data = {"kind": "gate", "run_id": "001001", "passed": True}
    if rounds is not None:
        data["rounds"] = [{"round": i + 1, "order": o, "start_order": s}
                          for i, (o, s) in enumerate(rounds)]
    (g / "comparison.json").write_text(json.dumps(data), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_comparison_round_order(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_the_designed_order_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, rounds=GOOD))
    assert rep == []
    assert counts == [1, 3, 0]


def test_a_file_without_rounds_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_unbalanced_pass_order_is_reported(tmp_path):
    rounds = list(GOOD)
    rounds[0] = ("AAAB", "baseline-first")
    rep, counts = _scan(_repo(tmp_path, rounds=rounds))
    assert len(rep) == 1
    assert "A157-comparison-round-order" in rep[0]["check"]
    assert "AAAB" in rep[0]["msg"]
    assert counts == [1, 3, 1]


def test_a_non_palindromic_order_is_reported(tmp_path):
    rounds = list(GOOD)
    rounds[2] = ("ABAB", "candidate-first")
    rep, counts = _scan(_repo(tmp_path, rounds=rounds))
    assert len(rep) == 1
    assert "ABAB" in rep[0]["msg"]
    assert counts[2] == 1


def test_a_single_order_repeated_is_reported(tmp_path):
    rounds = [("ABBA", "baseline-first"), ("ABBA", "baseline-first"),
              ("ABBA", "candidate-first"), ("ABBA", "candidate-first")]
    rep, counts = _scan(_repo(tmp_path, rounds=rounds))
    assert len(rep) == 1
    assert "exactly two" in rep[0]["msg"]
    assert counts[2] == 1


def test_a_dropped_first_side_swap_is_reported(tmp_path):
    rounds = [(o, "baseline-first") for o, _ in GOOD]
    rep, counts = _scan(_repo(tmp_path, rounds=rounds))
    assert len(rep) == 1
    assert "start_order" in rep[0]["msg"] or "swap" in rep[0]["msg"]
    assert counts[2] == 1


def test_a_first_side_swapped_twice_is_reported(tmp_path):
    rounds = [("ABBA", "baseline-first"), ("BAAB", "candidate-first"),
              ("ABBA", "baseline-first"), ("BAAB", "candidate-first")]
    rep, counts = _scan(_repo(tmp_path, rounds=rounds))
    assert len(rep) == 1
    assert "two blocks" in rep[0]["msg"]
    assert counts[2] == 1


def test_a_missing_start_order_is_reported(tmp_path):
    rounds = list(GOOD)
    rounds[1] = ("BAAB", "")
    rep, counts = _scan(_repo(tmp_path, rounds=rounds))
    assert len(rep) == 1
    assert "start_order" in rep[0]["msg"]
    assert counts[2] == 1


def test_the_finding_cites_the_rounds_location(tmp_path):
    rounds = list(GOOD)
    rounds[0] = ("AAAB", "baseline-first")
    rep, _ = _scan(_repo(tmp_path, rounds=rounds))
    assert rep[0]["path"].endswith("comparison.json")
    assert rep[0]["line"]

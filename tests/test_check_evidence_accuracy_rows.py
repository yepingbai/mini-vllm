"""A67: an accuracy verdict's summary must be the case rows beneath it."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

SAME = [12095, 13, 576]
OTHER = [12095, 13, 1234]


def _row(cid="acc-01", expected=None, actual=None, exact="auto", fm="auto"):
    expected = list(SAME) if expected is None else list(expected)
    actual = list(SAME) if actual is None else list(actual)
    want = expected == actual
    index = None
    if not want:
        index = next((i for i in range(min(len(expected), len(actual)))
                      if expected[i] != actual[i]), min(len(expected), len(actual)))
    return {
        "id": cid,
        "prompt": "p",
        "expected_token_ids": expected,
        "actual_token_ids": actual,
        "exact": want if exact == "auto" else exact,
        "first_mismatch": index if fm == "auto" else fm,
    }


def _accuracy(rows, total="auto", exact="auto", passed="auto"):
    rows = rows if rows is not None else [_row("acc-01"), _row("acc-02")]
    n_exact = sum(1 for r in rows if r.get("exact") is True)
    total = len(rows) if total == "auto" else total
    exact = n_exact if exact == "auto" else exact
    passed = (exact == total and total != 0) if passed == "auto" else passed
    return {"kind": "accuracy", "mode": "exact", "total": total, "exact": exact,
            "token_agreement": 1.0, "passed": passed, "cases": rows}


def _repo(tmp_path, data):
    ledger = tmp_path / "repo" / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    gates = tmp_path / "repo" / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    d = gates / data.get("run_id", "120000")
    d.mkdir()
    (d / "accuracy.json").write_text(json.dumps(data), encoding="utf-8")
    return ledger


def _scan(root):
    rep, counts = [], []
    ce.check_accuracy_rows(rep, [str(root)], counts)
    return rep, counts


def test_consistent_file_is_quiet(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _accuracy(None)))
    assert rep == []
    assert counts == [1, 2, 0]


def test_row_flag_that_contradicts_its_tokens_is_flagged(tmp_path):
    data = _accuracy([_row("acc-01", actual=OTHER, exact=True)])
    rep, counts = _scan(_repo(tmp_path, data))
    assert len(rep) == 1
    assert rep[0]["check"] == "A67-accuracy-row-drift"
    assert rep[0]["level"] == "WARN"
    assert "acc-01" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_first_mismatch_index_that_does_not_follow_is_flagged(tmp_path):
    data = _accuracy([_row("acc-01", actual=OTHER, fm=0)])
    rep, counts = _scan(_repo(tmp_path, data))
    assert len(rep) == 1
    assert "first_mismatch=0" in rep[0]["msg"]
    assert "part at 2" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_total_that_does_not_match_the_rows_is_flagged(tmp_path):
    data = _accuracy(None, total=12)
    rep, counts = _scan(_repo(tmp_path, data))
    assert len(rep) >= 1
    assert any("states total=12" in r["msg"] for r in rep)
    assert counts == [1, 2, 1]


def test_exact_count_that_does_not_match_the_rows_is_flagged(tmp_path):
    data = _accuracy([_row("acc-01"), _row("acc-02", actual=OTHER)])
    data["exact"] = 2
    data["passed"] = True   # so the only thing that does not follow is the count
    rep, counts = _scan(_repo(tmp_path, data))
    assert len(rep) == 1
    assert "states exact=2" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_passed_that_does_not_follow_is_flagged(tmp_path):
    data = _accuracy([_row("acc-01"), _row("acc-02", actual=OTHER)])
    data["passed"] = True
    rep, counts = _scan(_repo(tmp_path, data))
    assert len(rep) == 1
    assert "states passed=True" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_missing_gates_directory_is_quiet(tmp_path):
    ledger = tmp_path / "repo" / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    rep, counts = _scan(ledger)
    assert rep == []
    assert counts == [0, 0, 0]

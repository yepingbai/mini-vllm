"""A33: dashboard.json's per-row cumulative chain must be a product of its rows.

``summary.cumulative`` is the release's headline, and A22 ties that single number
to the newest frozen bundle.  The 425 per-row ``cumulative`` cells that produce
it were unbound: each states "this is the chain after me", alongside ``n``
("this is my position") and ``perf_ok`` ("this row cleared the bar").

A33 does not copy ``accepted_cycle``.  It asserts what the chain *means*: every
step is either no change or exactly ``previous * perf_index``, and a step that
multiplies belongs to a row whose ``decision`` says accepted.  A chain carried
over from another ledger, a row multiplied twice or an unaccepted row folded in
all break it while the endpoint stays reachable.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402


def _board(spec, cumulative=None, summary_cumulative=None):
    """spec is [(run_id, decision, perf_index)]; the chain is built the way build_model does."""
    rows, chain = [], 1.0
    for i, (run_id, decision, perf_index) in enumerate(spec, start=1):
        if decision == "accepted" and perf_index is not None:
            chain *= perf_index
        rows.append({
            "n": i, "run_id": run_id, "decision": decision,
            "perf_index": perf_index, "cumulative": chain,
            "perf_ok": perf_index is not None and perf_index >= 1.03,
        })
    if cumulative is not None:
        for pos, value in cumulative.items():
            rows[pos]["cumulative"] = value
    total = rows[-1]["cumulative"] if rows else 1.0
    return {"summary": {"cumulative": total if summary_cumulative is None else summary_cumulative},
            "cycles": rows}


def _tree(tmp_path, board) -> Path:
    root = tmp_path / "benchmarks"
    (root / "ledger").mkdir(parents=True, exist_ok=True)
    dash = root / "results" / "dashboard"
    dash.mkdir(parents=True, exist_ok=True)
    (dash / "dashboard.json").write_text(json.dumps(board))
    return root


SPEC = [("900000", "accepted", 1.05), ("900001", "rejected", 0.99),
        ("900002", "accepted", 1.02)]


def _scan(tree):
    rep, counts = [], []
    ce.check_dashboard_chain(rep, [str(tree)], counts)
    return rep, counts


def test_matching_chain_passes(tmp_path):
    rep, counts = _scan(_tree(tmp_path, _board(SPEC)))
    assert rep == []
    assert counts == [1, 3, 10, 10, 0]


def test_chain_that_is_not_a_product_is_reported(tmp_path):
    """The endpoint is reachable from the wrong rows too; only the step exposes it."""
    board = _board(SPEC, cumulative={1: 1.03})
    board["cycles"][2]["cumulative"] = 1.03 * 1.02
    rep, _ = _scan(_tree(tmp_path, board))
    assert [r["check"] for r in rep] == ["A33-dashboard-chain-drift"]
    assert "900001" in rep[0]["msg"]  # the step after the corrupted cell is unmatchable


def test_multiplying_row_must_be_accepted(tmp_path):
    board = _board(SPEC)
    board["cycles"][1]["cumulative"] = board["cycles"][0]["cumulative"] * 0.99
    board["cycles"][2]["cumulative"] = board["cycles"][1]["cumulative"] * 1.02
    board["summary"]["cumulative"] = board["cycles"][2]["cumulative"]
    rep, _ = _scan(_tree(tmp_path, board))
    assert [r["check"] for r in rep] == ["A33-dashboard-chain-drift"]
    assert "not 'accepted'" in rep[0]["msg"]


def test_perf_ok_is_rederived_at_the_bar(tmp_path):
    board = _board([("900000", "rejected", 1.03), ("900001", "rejected", 1.029)])
    board["cycles"][1]["perf_ok"] = True
    rep, _ = _scan(_tree(tmp_path, board))
    assert [r["check"] for r in rep] == ["A33-dashboard-chain-drift"]
    assert "perf_ok" in rep[0]["msg"]


def test_ordinal_and_endpoint_are_bound(tmp_path):
    board = _board(SPEC)
    board["cycles"][2]["n"] = 4
    rep, _ = _scan(_tree(tmp_path, board))
    assert "n is 4" in rep[0]["msg"]
    board = _board(SPEC, summary_cumulative=2.9)
    rep, _ = _scan(_tree(tmp_path, board))
    assert "summary.cumulative" in rep[0]["msg"]


def test_missing_board_is_silent(tmp_path):
    """No board at all is not this arm's finding: the tree simply never published."""
    root = tmp_path / "benchmarks"
    (root / "ledger").mkdir(parents=True, exist_ok=True)
    (root / "results" / "dashboard").mkdir(parents=True, exist_ok=True)
    rep, counts = _scan(root)
    assert rep == []
    assert counts == [0, 0, 0, 0, 0]


def test_empty_cycles_is_unreadable(tmp_path):
    """A board that exists but names no row is unreadable, not a skip."""
    rep, counts = _scan(_tree(tmp_path, {"cycles": []}))
    assert [r["check"] for r in rep] == ["A33-dashboard-chain-unreadable"]
    assert counts == [0, 0, 0, 0, 1]
    assert "cycles" in rep[0]["msg"]


def test_truncated_board_is_unreadable(tmp_path):
    """The 40000-byte bite: json.load fails, and the chain was compared with nothing."""
    board = _board(SPEC)
    tree = _tree(tmp_path, board)
    path = tree / "results" / "dashboard" / "dashboard.json"
    path.write_text(json.dumps(board)[:40000][:-12])
    rep, counts = _scan(tree)
    assert [r["check"] for r in rep] == ["A33-dashboard-chain-unreadable"]
    assert counts == [0, 0, 0, 0, 1]
    assert "not readable JSON" in rep[0]["msg"]


def test_non_object_row_is_unreadable(tmp_path):
    """One corrupt row must not cost the other rows their verification."""
    board = _board(SPEC)
    board["cycles"][1] = "900001"
    rep, counts = _scan(_tree(tmp_path, board))
    assert [r["check"] for r in rep] == ["A33-dashboard-chain-unreadable"]
    assert "1 of 3 rows" in rep[0]["msg"]
    assert counts == [1, 2, 7, 7, 1]

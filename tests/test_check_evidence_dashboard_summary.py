"""A34: dashboard.json's summary must name the row it speaks about, and its delta.

``build_model`` picks ``measured`` by walking the board backwards to the newest
row where *any* case has a candidate value -- not the newest row, and not the
newest accepted one -- then quotes that row's perf_index, run_id and three
candidate values, plus three deltas computed against the board's *first* row
(``+198.9% vs #1``).  A22 binds the summary's counts and A27 the KPI cells; the
row the summary describes and the distance it reports were unbound.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402


def _row(run_id, n, b1=None, b8=None, prefill=None, perf_index=None,
         decision="rejected"):
    return {"n": n, "run_id": run_id, "decision": decision,
            "perf_index": perf_index, "b1": b1, "b8": b8, "prefill_ms": prefill}


def _delta(now, before):
    if not now or not before:
        return ""
    return f"{(now / before - 1.0) * 100:+.1f}% vs #1"


def _board(rows):
    """The summary is built exactly the way ``build_model`` builds it."""
    measured = None
    for row in reversed(rows):
        if any(row.get(k) is not None for k in ("b1", "b8", "prefill_ms")):
            measured = row
            break
    first = rows[0] if rows else {}

    def delta(key):
        now, before = (measured or {}).get(key), first.get(key)
        if not now or not before:
            return ""
        return f"{(now / before - 1.0) * 100:+.1f}% vs #1"

    return {
        "cycles": rows,
        "summary": {
            "cycles": len(rows), "accepted": 0, "cumulative": 1.0,
            "latest_perf_index": (measured or {}).get("perf_index"),
            "latest_cycle": (measured or {}).get("run_id"),
            "b1": (measured or {}).get("b1"), "b8": (measured or {}).get("b8"),
            "prefill_ms": (measured or {}).get("prefill_ms"),
            "b1_delta": delta("b1"), "b8_delta": delta("b8"),
            "prefill_delta": delta("prefill_ms"),
        },
    }


def _tree(tmp_path, board) -> Path:
    root = tmp_path / "benchmarks"
    (root / "ledger").mkdir(parents=True, exist_ok=True)
    dash = root / "results" / "dashboard"
    dash.mkdir(parents=True, exist_ok=True)
    (dash / "dashboard.json").write_text(json.dumps(board))
    return root


ROWS = [_row("900000", 1, b1=5.5, b8=30.0, prefill=1400.0, perf_index=1.1),
        _row("900001", 2, b1=16.4, b8=78.0, prefill=902.0, perf_index=0.99),
        _row("900002", 3)]


def _scan(tree):
    rep, counts = [], []
    ce.check_dashboard_summary(rep, [str(tree)], counts)
    return rep, counts


def test_matching_summary_passes(tmp_path):
    rep, counts = _scan(_tree(tmp_path, _board(ROWS)))
    assert rep == []
    assert counts == [1, 8, 8, 0]


def test_newest_row_is_not_assumed_to_be_the_measured_one(tmp_path):
    """The last row measured nothing, so the summary must describe row 2."""
    board = _board(ROWS)
    board["summary"]["latest_cycle"] = "900002"
    board["summary"]["latest_perf_index"] = None
    rep, _ = _scan(_tree(tmp_path, board))
    assert [r["check"] for r in rep] == ["A34-dashboard-summary-drift"]
    assert "latest_cycle is '900002'" in rep[0]["msg"]


def test_delta_is_recomputed_against_the_first_row(tmp_path):
    board = _board(ROWS)
    board["summary"]["b1_delta"] = "+199.0% vs #1"
    rep, _ = _scan(_tree(tmp_path, board))
    assert [r["check"] for r in rep] == ["A34-dashboard-summary-drift"]
    assert "b1_delta" in rep[0]["msg"]


def test_unmeasured_pairs_render_empty_strings(tmp_path):
    rows = [_row("900000", 1, b1=None, b8=30.0, prefill=None, perf_index=1.0),
            _row("900001", 2, b1=None, b8=78.0, prefill=None, perf_index=0.9)]
    board = _board(rows)
    assert board["summary"]["b1_delta"] == ""
    rep, counts = _scan(_tree(tmp_path, board))
    assert rep == []
    assert counts == [1, 8, 8, 0]


def test_missing_summary_keys_are_reported(tmp_path):
    board = _board(ROWS)
    del board["summary"]["prefill_delta"]
    rep, _ = _scan(_tree(tmp_path, board))
    assert [r["check"] for r in rep] == ["A34-dashboard-summary-drift"]
    assert "prefill_delta" in rep[0]["msg"]


def test_board_without_rows_is_unreadable(tmp_path):
    tree = _tree(tmp_path, {"cycles": [], "summary": {}})
    rep, counts = _scan(tree)
    assert rep == []
    assert counts == [0, 0, 0, 1]


RELEASE_AND_ATTEMPT = [
    _row("900000", 1, b1=5.5, b8=30.0, prefill=1400.0, perf_index=1.1),
    _row("900001", 2, b1=15.936, b8=78.764, prefill=901.63, perf_index=1.0995,
         decision="accepted"),
    _row("900002", 3, b1=16.44, b8=82.38, prefill=901.73, perf_index=0.9888),
]


def _acceptance_board():
    """A correct board after cycle 055559: the rejected row measures, but the
    headline still speaks about the last accepted release (row 2)."""
    board = _board(RELEASE_AND_ATTEMPT)
    head, first = RELEASE_AND_ATTEMPT[1], RELEASE_AND_ATTEMPT[0]
    board["summary"].update({
        "latest_cycle": head["run_id"],
        "latest_perf_index": head["perf_index"],
        "b1": head["b1"], "b8": head["b8"], "prefill_ms": head["prefill_ms"],
        "b1_delta": _delta(head["b1"], first["b1"]),
        "b8_delta": _delta(head["b8"], first["b8"]),
        "prefill_delta": _delta(head["prefill_ms"], first["prefill_ms"]),
    })
    return board


def test_headline_may_be_an_older_accepted_row_than_the_newest_measured_one(tmp_path):
    """Cycle 055559 made "the row the summary speaks about" the newest *accepted*
    row; A34 used to re-derive "the newest measured row", so it blessed a summary
    owned by a rejected experiment (the pre-055559 board did exactly that)."""
    rep, counts = _scan(_tree(tmp_path, _acceptance_board()))
    assert rep == []
    assert counts == [1, 8, 8, 0]


def test_a_rejected_row_owning_the_headline_is_drift(tmp_path):
    """The same three rows, summarised the old way: the arm must now red."""
    rep, _ = _scan(_tree(tmp_path, _board(RELEASE_AND_ATTEMPT)))
    assert [r["check"] for r in rep] == ["A34-dashboard-summary-drift"]
    assert "900002" in rep[0]["msg"]

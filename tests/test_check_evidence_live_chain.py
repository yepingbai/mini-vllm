"""A38: the live bundle's chain, decisions and stamps must match the board.

``live-cycles-data.js`` inlines every cycle for the interactive page, including
``cumulative`` -- a second, independent computation of the release chain that
the static board also derives and A33 re-derives there -- plus an ``accepted``
boolean and a ``stamp`` label.  A25 binds the numbers a row carries
(``perf_index``, the case values, accuracy, the identifiers) but never these
three, so the two artifacts could disagree about what the archive multiplies to
while each stays internally coherent.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402


def _rows(spec):
    """spec: list of (run_id, decision); cumulative is chained like the board."""
    rows, cum = [], 1.0
    for i, (run_id, decision) in enumerate(spec):
        perf = 1.05 if decision == "accepted" else 0.99
        cum = cum * perf if decision == "accepted" else cum
        rows.append({
            "n": i + 1, "run_id": run_id, "decision": decision,
            "created_at": f"2026-12-03T2{i}:05:00+0800",
            "stamp": f"12-03 2{i}:05",
            "perf_index": perf, "cumulative": cum,
            "accepted": decision == "accepted",
        })
    return rows


SPEC = [("900001", "accepted"), ("900002", "rejected"), ("900003", "accepted")]


def _board(rows):
    return {"cycles": [{"run_id": r["run_id"], "n": r["n"],
                        "decision": r["decision"], "perf_index": r["perf_index"],
                        "cumulative": r["cumulative"]} for r in rows],
            "summary": {"cycles": len(rows)}}


def _tree(tmp_path, rows, board=None, payload=None, js=None, board_text=None):
    base = tmp_path / "benchmarks"
    (base / "ledger").mkdir(parents=True)
    dash = base / "results" / "dashboard"
    dash.mkdir(parents=True)
    for r in rows:
        (base / "ledger" / f'{r["run_id"]}.json').write_text(
            json.dumps({k: v for k, v in r.items() if k != "stamp"}))
    if board_text is not None:
        (dash / "dashboard.json").write_bytes(
            board_text if isinstance(board_text, bytes) else board_text.encode())
    else:
        (dash / "dashboard.json").write_text(json.dumps(board or _board(rows)))
    body = payload if payload is not None else {"gate": 1.03, "cycles": rows}
    if js is not None:
        (dash / "live-cycles-data.js").write_bytes(
            js if isinstance(js, bytes) else js.encode())
    else:
        (dash / "live-cycles-data.js").write_text(
            "/* generated */\nwindow.__CYCLES__ = " + json.dumps(body) + ";\n")
    gate = base / "results" / "gates" / "999999"
    gate.mkdir(parents=True)
    return base, [str(gate)]


def _scan(tmp_path, **kw):
    base, paths = _tree(tmp_path, kw.pop("rows", None) or _rows(SPEC), **kw)
    rep, counts = [], []
    ce.check_live_cycles_chain(rep, paths, counts)
    return rep, counts


def test_matching_bundle_passes(tmp_path):
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 9, 9, 0]


def test_an_accepted_flag_left_behind_is_caught(tmp_path):
    rows = _rows(SPEC)
    rows[1]["accepted"] = True
    rep, _ = _scan(tmp_path, rows=rows)
    assert [r["check"] for r in rep] == ["A38-live-chain-drift"]
    assert "900002.accepted prints True" in rep[0]["msg"]


def test_a_stamp_that_no_longer_labels_the_cycle_is_caught(tmp_path):
    rows = _rows(SPEC)
    rows[2]["stamp"] = "12-03 00:00"
    rep, _ = _scan(tmp_path, rows=rows)
    assert [r["check"] for r in rep] == ["A38-live-chain-drift"]
    assert "900003.stamp prints" in rep[0]["msg"]


def test_a_chain_that_disagrees_with_the_board_is_caught(tmp_path):
    """The bundle's own chain is coherent; the board computes a different one."""
    rows = _rows(SPEC)
    board = _board(rows)
    board["cycles"][2]["cumulative"] = 1.05
    rep, _ = _scan(tmp_path, rows=rows, board=board)
    assert [r["check"] for r in rep] == ["A38-live-chain-drift"]
    assert "900003.cumulative" in rep[0]["msg"]


def test_a_cycle_the_board_forgot_is_caught(tmp_path):
    rows = _rows(SPEC)
    board = _board(rows)
    board["cycles"] = board["cycles"][:2]
    rep, _ = _scan(tmp_path, rows=rows, board=board)
    assert [r["check"] for r in rep] == ["A38-live-chain-drift"]
    assert "no row for it" in rep[0]["msg"]


UNREADABLE_CASES = [
    # either file failing to open or parse; the finding names the file that failed
    ("live-cycles-data.js is not UTF-8",
     {"js": b"/* generated */\nwindow.__CYCLES__ = \xff\xfe;\n"},
     "could not be read as UTF-8 text", "live-cycles-data.js"),
    ("dashboard.json is not JSON",
     {"board_text": "{\"cycles\": ["},
     "dashboard.json could not be read as JSON", "dashboard.json"),
    # the page's own payload surfaces
    ("no window.__CYCLES__ marker",
     {"js": "/* generated */\nvar nothing = 1;\n"},
     "no 'window.__CYCLES__' marker", "live-cycles-data.js"),
    ("a marker with no object after it",
     {"js": "window.__CYCLES__ = null;\n"},
     "no '{' after it", "live-cycles-data.js"),
    ("a body that is not JSON",
     {"js": "window.__CYCLES__ = {cycles: [};\n"},
     "is not JSON (JSONDecodeError)", "live-cycles-data.js"),
    # payloads that carry no rows
    ("a payload without a cycles list",
     {"payload": {"gate": 1.03, "cycles": {"900001": {"accepted": True}}}},
     "carries no 'cycles' list (got dict)", "live-cycles-data.js"),
    ("a cycles list of non-objects",
     {"payload": {"gate": 1.03, "cycles": ["900001", "900002"]}},
     "2 of 2 rows", "live-cycles-data.js"),
]


@pytest.mark.parametrize("label, kwargs, needle, path_tail", UNREADABLE_CASES,
                         ids=[c[0] for c in UNREADABLE_CASES])
def test_an_unreadable_subject_is_an_error_not_a_skip(
        tmp_path, label, kwargs, needle, path_tail):
    """A bundle this arm cannot read is a finding, never a counted skip.

    Six branch sites used to increment ``livechain_counts[3]`` and return, so a
    tree whose live bundle was truncated, half-written or stripped of its
    payload printed the same "0 unreadable" line as a tree that had nothing to
    publish.  Each surface now emits ``A38-live-chain-unreadable``, and the
    per-row surface is reported once as a bounded summary.
    """
    rep, counts = _scan(tmp_path, **kwargs)
    assert [r["check"] for r in rep] == ["A38-live-chain-unreadable"], rep
    assert needle in rep[0]["msg"], rep[0]["msg"]
    assert rep[0]["path"].endswith(path_tail), rep[0]["path"]
    assert counts[3] >= 1

"""A22: the machine-readable board must be a projection of the ledger.

``benchmarks/results/dashboard/dashboard.json`` is what the tooling reads --
``check_release_state.py`` takes its ``summary`` as the release's own account of
itself -- and every number in it is derived from the ledger rows by
``make_dashboard.build_model``.  Nothing re-derived them, so a board written from
a different ledger (or edited, or left behind by a failed publish) still summed
to a plausible page.

A22 matches each ``cycles[]`` row to the ledger entry naming the same ``run_id``
(by name, not position: the board's order is ``(created_at, run_id)`` and a
re-sort is not a defect) and compares ``decision``, ``perf_index``, ``b1``,
``b8`` and ``prefill_ms``.  Three summary numbers get an independent witness:
``summary.cycles`` against the ledger row count, ``summary.accepted`` against the
number of frozen bundles, and ``summary.cumulative`` against the newest bundle's
``cumulative``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402


def _row(run_id, decision="rejected", perf_index=1.0, b1=16.0, b8=80.0, prefill=900.0):
    return {
        "run_id": run_id,
        "decision": decision,
        "perf_index": perf_index,
        "metrics": {
            "decode_b1": {"candidate": {"primary_tok_s": b1}},
            "decode_b8": {"candidate": {"primary_tok_s": b8}},
            "prefill_512": {"candidate": {"ttft_p50_ms": prefill}},
        },
    }


def _board_row(run_id, decision="rejected", perf_index=1.0, b1=16.0, b8=80.0, prefill=900.0):
    return {
        "n": 1, "run_id": run_id, "created_at": "2026-12-03T00:00:00+0800",
        "decision": decision, "perf_index": perf_index, "cumulative": 1.0,
        "b1": b1, "b8": b8, "prefill_ms": prefill, "perf_ok": True,
    }


def _summary(cycles=1, accepted=1, cumulative=1.5):
    return {"cycles": cycles, "accepted": accepted, "cumulative": cumulative,
            "latest_perf_index": 1.01}


def _tree(tmp_path, rows=None, board=None, bundles=None, raw=None) -> Path:
    root = tmp_path / "benchmarks"
    ledger = root / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    rows = rows if rows is not None else [_row("900001")]
    for row in rows:
        (ledger / f"{row['run_id']}.json").write_text(json.dumps(row, indent=1))
    vroot = root / "results" / "versions"
    vroot.mkdir(parents=True, exist_ok=True)
    for name, cumulative in (bundles if bundles is not None else [("v900", 1.5)]):
        (vroot / name).mkdir(parents=True, exist_ok=True)
        (vroot / name / "manifest.json").write_text(
            json.dumps({"version": name, "cumulative": cumulative}, indent=1))
    dash = root / "results" / "dashboard"
    dash.mkdir(parents=True, exist_ok=True)
    payload = board if board is not None else {
        "summary": _summary(),
        "cycles": [_board_row("900001")],
    }
    text = raw if raw is not None else json.dumps(payload, indent=1)
    (dash / "dashboard.json").write_text(text)
    return root


def _scan(tree: Path):
    rep, counts = [], []
    ce.check_dashboard_projection(rep, [str(tree)], counts)
    return rep, counts


def test_a_board_projected_from_the_ledger_is_bound(tmp_path):
    rep, counts = _scan(_tree(tmp_path))

    assert rep == []
    assert counts == [1, 8, 8, 0]


def test_a_stale_b8_in_the_series_names_both_values(tmp_path):
    board = {"summary": _summary(), "cycles": [_board_row("900001", b8=74.5)]}

    rep, counts = _scan(_tree(tmp_path, board=board))

    assert counts[2] == 7
    assert len(rep) == 1
    assert rep[0]["check"] == "A22-dashboard-drift"
    assert "900001.b8" in rep[0]["msg"]
    assert "74.5" in rep[0]["msg"] and "80.0" in rep[0]["msg"]


def test_a_series_naming_a_cycle_the_ledger_lacks_is_a_drift(tmp_path):
    board = {"summary": _summary(), "cycles": [_board_row("900001"),
                                              _board_row("900999")]}

    rep, _ = _scan(_tree(tmp_path, board=board))

    assert len(rep) == 1
    assert "900999" in rep[0]["msg"]
    assert "does not have" in rep[0]["msg"]


def test_summary_cycles_must_equal_the_ledger_row_count(tmp_path):
    board = {"summary": _summary(cycles=2), "cycles": [_board_row("900001")]}

    rep, _ = _scan(_tree(tmp_path, board=board))

    assert len(rep) == 1
    assert "summary.cycles" in rep[0]["msg"]


def test_summary_accepted_must_equal_the_number_of_bundles(tmp_path):
    board = {"summary": _summary(accepted=2), "cycles": [_board_row("900001")]}

    rep, _ = _scan(_tree(tmp_path, board=board))

    assert len(rep) == 1
    assert "summary.accepted" in rep[0]["msg"]


def test_summary_cumulative_must_equal_the_newest_bundle(tmp_path):
    board = {"summary": _summary(cumulative=1.75), "cycles": [_board_row("900001")]}

    rep, _ = _scan(_tree(tmp_path, bundles=[("v900", 1.5)], board=board))

    assert len(rep) == 1
    assert "summary.cumulative" in rep[0]["msg"]
    assert "1.75" in rep[0]["msg"] and "1.5" in rep[0]["msg"]


def test_a_board_without_a_cycles_list_is_unreadable(tmp_path):
    rep, counts = _scan(_tree(tmp_path, board={"summary": _summary(), "cycles": {}}))

    assert len(rep) == 1
    assert rep[0]["check"] == "A22-dashboard-unreadable"
    assert "cycles[]" in rep[0]["msg"]
    assert counts[0] == 0
    assert counts[3] == 1


def test_a_truncated_board_is_unreadable_not_absent(tmp_path):
    rep, counts = _scan(_tree(tmp_path, raw='{"summary": {"cycles": 1}, "cycles": ['))

    assert len(rep) == 1
    assert rep[0]["check"] == "A22-dashboard-unreadable"
    assert "not readable JSON" in rep[0]["msg"]
    assert counts == [0, 0, 0, 1]


def test_a_board_that_is_not_an_object_is_unreadable(tmp_path):
    rep, counts = _scan(_tree(tmp_path, board=[_board_row("900001")]))

    assert len(rep) == 1
    assert rep[0]["check"] == "A22-dashboard-unreadable"
    assert "list" in rep[0]["msg"]
    assert counts[3] == 1


def test_a_cycle_row_that_is_not_an_object_is_unreadable(tmp_path):
    board = {"summary": _summary(), "cycles": [_board_row("900001"), "900001"]}

    rep, counts = _scan(_tree(tmp_path, board=board))

    assert [r["check"] for r in rep] == ["A22-dashboard-unreadable"]
    assert "cycles[1]" in rep[0]["msg"]
    assert counts[2] == 8
    assert counts[3] == 1


def test_no_board_on_disk_is_not_counted(tmp_path):
    tree = _tree(tmp_path)
    (tree / "results" / "dashboard" / "dashboard.json").unlink()

    rep, counts = _scan(tree)

    assert rep == []
    assert counts == [0, 0, 0, 0]

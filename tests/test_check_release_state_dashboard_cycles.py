"""Every cycle the dashboard draws must be the ledger row it names.

Measured: 1444 entries, every one resolves to its ledger row and agrees on all
four fields, and the 148 case readings resolve to their artifacts.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402

CREATED = "2026-12-20T05:36:48+0800"


def _row(root, run, decision="rejected", index=None, cumulative=2.5, created=CREATED):
    d = Path(root) / "benchmarks" / "ledger"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{run}.json").write_text(json.dumps(
        {"run_id": run, "created_at": created, "decision": decision,
         "perf_index": index, "cumulative": cumulative}))


def _board(root, entries):
    d = Path(root) / "benchmarks" / "results" / "dashboard"
    d.mkdir(parents=True, exist_ok=True)
    (d / "dashboard.json").write_text(json.dumps({"cycles": entries}))


def _entry(run, decision="rejected", index=None, cumulative=2.5, created=CREATED,
           b1=None, b8=None):
    return {"n": 1, "run_id": run, "created_at": created, "decision": decision,
            "perf_index": index, "cumulative": cumulative, "b1": b1, "b8": b8,
            "prefill_ms": None, "perf_ok": False}


def _comparison(root, run, b1=16.77, b8=82.73):
    d = Path(root) / "benchmarks" / "results" / "gates" / run
    d.mkdir(parents=True, exist_ok=True)
    body = {"run_id": run, "metrics": {
        "decode_b1": {"candidate": {"primary_tok_s": b1}},
        "decode_b8": {"candidate": {"primary_tok_s": b8}}}}
    (d / "comparison.json").write_text(json.dumps(body))


def test_an_entry_that_is_its_row_is_green(tmp_path):
    _row(tmp_path, "055202")
    _board(tmp_path, [_entry("055202")])
    assert crs._dashboard_cycle_unbound(tmp_path) == []


def test_a_rejected_round_plotted_as_accepted_is_red(tmp_path):
    _row(tmp_path, "055203", decision="rejected")
    _board(tmp_path, [_entry("055203", decision="accepted")])
    bad = crs._dashboard_cycle_unbound(tmp_path)
    assert len(bad) == 1 and "055203" in bad[0] and "decision" in bad[0]


def test_a_cumulative_above_the_row_is_red(tmp_path):
    _row(tmp_path, "055204", cumulative=1.4)
    _board(tmp_path, [_entry("055204", cumulative=2.9)])
    bad = crs._dashboard_cycle_unbound(tmp_path)
    assert len(bad) == 1 and "cumulative" in bad[0]


def test_a_created_at_that_differs_is_red(tmp_path):
    _row(tmp_path, "055205")
    _board(tmp_path, [_entry("055205", created="2026-12-20T05:52:00+0800")])
    bad = crs._dashboard_cycle_unbound(tmp_path)
    assert len(bad) == 1 and "created_at" in bad[0]


def test_an_index_that_differs_is_red(tmp_path):
    _row(tmp_path, "055206", index=1.02)
    _board(tmp_path, [_entry("055206", index=1.09)])
    bad = crs._dashboard_cycle_unbound(tmp_path)
    assert len(bad) == 1 and "perf_index" in bad[0]


def test_an_entry_with_no_ledger_row_is_red(tmp_path):
    _board(tmp_path, [_entry("055207")])
    bad = crs._dashboard_cycle_unbound(tmp_path)
    assert len(bad) == 1 and "no ledger row" in bad[0]


def test_a_b1_reading_that_differs_is_red(tmp_path):
    _row(tmp_path, "055208")
    _comparison(tmp_path, "055208", b1=16.77)
    _board(tmp_path, [_entry("055208", b1=20.0)])
    bad = crs._dashboard_cycle_unbound(tmp_path)
    assert any("decode_b1" in row and "20.0" in row for row in bad)


def test_a_b8_reading_that_is_absent_is_red(tmp_path):
    _row(tmp_path, "055209")
    _comparison(tmp_path, "055209", b8=82.73)
    _board(tmp_path, [_entry("055209", b1=16.77, b8=None)])
    bad = crs._dashboard_cycle_unbound(tmp_path)
    assert any("decode_b8" in row and "no b8" in row for row in bad)


def test_a_reading_that_matches_is_green(tmp_path):
    _row(tmp_path, "055210")
    _comparison(tmp_path, "055210", b1=16.77, b8=82.73)
    _board(tmp_path, [_entry("055210", b1=16.77, b8=82.73)])
    assert crs._dashboard_cycle_unbound(tmp_path) == []


def test_an_entry_without_an_artifact_is_not_judged_for_readings(tmp_path):
    _row(tmp_path, "055211")
    _board(tmp_path, [_entry("055211", b1=1.0, b8=2.0)])
    assert crs._dashboard_cycle_unbound(tmp_path) == []


def test_a_row_without_a_cumulative_is_not_judged_for_one(tmp_path):
    _row(tmp_path, "055212", cumulative=None)
    _board(tmp_path, [_entry("055212", cumulative=2.5)])
    assert crs._dashboard_cycle_unbound(tmp_path) == []


def test_a_missing_board_is_green(tmp_path):
    _row(tmp_path, "055213")
    assert crs._dashboard_cycle_unbound(tmp_path) == []


def test_every_bad_entry_is_named(tmp_path):
    _row(tmp_path, "055214", cumulative=1.0)
    _row(tmp_path, "055215", decision="rejected")
    _board(tmp_path, [_entry("055214", cumulative=2.0),
                      _entry("055215", decision="accepted")])
    bad = crs._dashboard_cycle_unbound(tmp_path)
    assert len(bad) == 2 and "055214" in bad[0] and "055215" in bad[1]


def test_an_entry_with_no_run_id_is_not_judged(tmp_path):
    _board(tmp_path, [{"n": 1, "decision": "rejected"}])
    assert crs._dashboard_cycle_unbound(tmp_path) == []


def test_the_real_board_is_green():
    assert crs._dashboard_cycle_unbound(ROOT) == []

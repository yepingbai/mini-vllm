"""The dashboard's run index must list the archive's own rows, in its own order.

Measured: 1449 listed runs against 1449 ledger rows, the list equal to the rows
sorted by created_at, count equal to the list length, the gate bar equal to the
live cycle data's and the build stamp equal to its built_at.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402

ROWS = (
    {"run_id": "010008", "created_at": "2026-11-30T01:17:36+0800"},
    {"run_id": "011820", "created_at": "2026-11-30T01:41:24+0800"},
    {"run_id": "015004", "created_at": "2026-11-30T02:09:02+0800"},
)
STAMP = "2026-12-20T07:03:42+0800"


def _index(runs=None, count=None, gate=1.03, stamp=STAMP):
    listed = runs if runs is not None else [row["run_id"] for row in ROWS]
    return {"generated_at": stamp, "gate": gate,
            "count": len(listed) if count is None else count, "runs": listed}


def _live(gate=1.03, stamp=STAMP):
    return {"built_at": stamp, "gate": gate, "ledger_dir": "benchmarks/ledger",
            "cycles": []}


def _tree(root, index=None, rows=ROWS, drop_index=False, drop_live=False, text=None):
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    for row in rows:
        (ledger / f"{row['run_id']}.json").write_text(json.dumps(row))
    base = Path(root) / "benchmarks" / "results" / "dashboard"
    base.mkdir(parents=True, exist_ok=True)
    if not drop_live:
        (base / "live-cycles-data.js").write_text(
            "/* generated */\nwindow.__CYCLES__ = " + json.dumps(_live()) + ";\n")
    if drop_index:
        return
    (base / "ledger-index.json").write_text(
        text if text is not None
        else json.dumps(index if index is not None else _index()))


def test_the_intact_index_lists_the_archive(tmp_path):
    _tree(tmp_path)
    assert crs._ledger_index_run_list_unbound(tmp_path) == []


def test_a_tree_without_the_index_is_not_judged(tmp_path):
    _tree(tmp_path, drop_index=True)
    assert crs._ledger_index_run_list_unbound(tmp_path) == []


def test_an_unreadable_index_is_red(tmp_path):
    _tree(tmp_path, text="{not json")
    assert any("unreadable" in one for one in crs._ledger_index_run_list_unbound(tmp_path))


def test_an_index_without_a_runs_list_is_red(tmp_path):
    _tree(tmp_path, text=json.dumps({"count": 0, "gate": 1.03}))
    assert any("no runs list" in one
               for one in crs._ledger_index_run_list_unbound(tmp_path))


def test_a_count_that_does_not_count_the_list_is_red(tmp_path):
    _tree(tmp_path, index=_index(count=4))
    assert any("the index counts 4 runs over the 3 it lists" in one
               for one in crs._ledger_index_run_list_unbound(tmp_path))


def test_a_list_shorter_than_the_archive_is_red(tmp_path):
    _tree(tmp_path, index=_index(runs=["010008", "011820"]))
    assert any("lists 2 runs over the archive's 3" in one
               for one in crs._ledger_index_run_list_unbound(tmp_path))


def test_a_round_listed_twice_is_red(tmp_path):
    _tree(tmp_path, index=_index(runs=["010008", "010008", "015004"]))
    assert any("lists the round twice" in one
               for one in crs._ledger_index_run_list_unbound(tmp_path))


def test_a_row_the_index_drops_is_red(tmp_path):
    _tree(tmp_path, index=_index(runs=["010008", "015004"]))
    assert any("011820: a ledger row the index does not list" in one
               for one in crs._ledger_index_run_list_unbound(tmp_path))


def test_a_run_the_archive_does_not_hold_is_red(tmp_path):
    _tree(tmp_path, index=_index(runs=["010008", "011820", "015004", "020001"]))
    assert any("020001: the index lists a run the archive does not hold" in one
               for one in crs._ledger_index_run_list_unbound(tmp_path))


def test_an_order_that_is_not_the_archive_order_is_red(tmp_path):
    _tree(tmp_path, index=_index(runs=["011820", "010008", "015004"]))
    assert any("010008: the index lists the round before 011820" in one
               for one in crs._ledger_index_run_list_unbound(tmp_path))


def test_a_gate_bar_that_differs_is_red(tmp_path):
    _tree(tmp_path, index=_index(gate=1.05))
    assert any("carries the gate bar 1.05" in one
               for one in crs._ledger_index_run_list_unbound(tmp_path))


def test_a_stamp_that_differs_is_red(tmp_path):
    _tree(tmp_path, index=_index(stamp="2026-12-20T07:08:01+0800"))
    assert any("is stamped '2026-12-20T07:08:01+0800'" in one
               for one in crs._ledger_index_run_list_unbound(tmp_path))


def test_a_tree_without_the_cycle_data_skips_the_stamp(tmp_path):
    _tree(tmp_path, drop_live=True, index=_index(stamp="2000-01-01T00:00:00+0800"))
    assert crs._ledger_index_run_list_unbound(tmp_path) == []


def test_the_index_is_judged_against_the_rows_it_names(tmp_path):
    rows = tuple(ROWS) + ({"run_id": "020001", "created_at": "2026-11-30T02:30:00+0800"},)
    _tree(tmp_path, rows=rows)
    assert any("020001: a ledger row the index does not list" in one
               for one in crs._ledger_index_run_list_unbound(tmp_path))


def test_a_row_without_a_date_does_not_break_the_order_walk(tmp_path):
    rows = ({"run_id": "010008"},
            {"run_id": "011820", "created_at": "2026-11-30T01:41:24+0800"})
    _tree(tmp_path, rows=rows, index=_index(runs=["010008", "011820"]))
    assert crs._ledger_index_run_list_unbound(tmp_path) == []

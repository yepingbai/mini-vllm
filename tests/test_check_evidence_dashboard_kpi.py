"""A21: the board's headline KPI block must restate the bundle beside it.

``dashboard.html`` opens with six numbers -- the cumulative chain, B1 decode, B8
decode, prefill 512, merged/cycles and the current prerelease sha.  All six are
regenerated from ``summary`` on every publish, and until A21 nothing re-read
them: A13 binds the per-release *version card* and the header badge, but the
block a reader meets first and quotes in a status update was free to drift from
the manifest the same page carries.

A21 compares the six cells positionally (the writer's order is fixed) at the
precision the page prints -- the board's own ``_fmt_num`` rule: 0dp at >=100,
1dp at >=10, else 2dp; the chain at 3dp -- against ``cases.<case>.candidate``,
``cumulative``, ``int(version[1:])`` with the trend's last ``n``, and
``candidate_sha``.  A wrong number is always a drift, never "a cell we could not
find"; a block that cannot be read at all -- a missing cell, or a manifest too
thin to bind -- is ``A21-kpi-unreadable``, and it is a finding, not a skip.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402

CHAINS = ["chain", "B1 decode", "B8 decode", "prefill 512", "merged / cycles", "prerelease"]


def _manifest(**over):
    manifest = {
        "run_id": "900001",
        "version": "v900",
        "candidate_sha": "deadbee",
        "cumulative": 2.8371683108159402,
        "cases": {
            "decode_b1": {"baseline": 15.1, "candidate": 15.936, "ratio": 1.05},
            "decode_b8": {"baseline": 70.0, "candidate": 78.764, "ratio": 1.12},
            "prefill_512": {"baseline": 880.0, "candidate": 901.63, "ratio": 1.02},
        },
    }
    manifest.update(over)
    return manifest


def _board(cells, labels=None):
    labels = labels or CHAINS
    parts = ["<html><body><div class=\"kpis\">"]
    for label, value in zip(labels, cells):
        parts.append(
            f'<div class="kpi"><div class="kpi-label">{label}</div>'
            f'<div class="kpi-value">{value}<span class="unit"></span></div></div>'
        )
    parts.append("</div></body></html>")
    return "".join(parts)


GOOD = ["2.837\u00d7", "15.9 tok/s", "78.8 tok/s", "902 ms", "900 / 316", "deadbee"]


def _tree(tmp_path, cells=None, manifest=None, trend=None, labels=None) -> Path:
    version = "v900"
    bundle = tmp_path / "benchmarks" / "results" / "versions" / version
    ledger = tmp_path / "benchmarks" / "ledger"
    bundle.mkdir(parents=True, exist_ok=True)
    ledger.mkdir(parents=True, exist_ok=True)
    (bundle / "manifest.json").write_text(
        json.dumps(manifest if manifest is not None else _manifest(), indent=1))
    (bundle / "dashboard.html").write_text(_board(GOOD if cells is None else cells, labels))
    if trend is None:
        trend = {"points": [{"n": 300}, {"n": 316}]}
    (bundle / "trend.json").write_text(json.dumps(trend, indent=1))
    (ledger / "900001.json").write_text(json.dumps(
        {"run_id": "900001", "version": version, "decision": "accepted"}, indent=1))
    return tmp_path / "benchmarks"


def _scan(tree: Path):
    rep, counts = [], []
    ce.check_dashboard_kpi(rep, [str(tree)], counts)
    return rep, counts


def test_a_board_that_restates_its_manifest_is_bound(tmp_path):
    rep, counts = _scan(_tree(tmp_path))

    assert rep == []
    assert counts == [1, 6, 6, 0]


def test_a_stale_b1_decode_number_names_both_values(tmp_path):
    cells = list(GOOD)
    cells[1] = "16.4 tok/s"

    rep, counts = _scan(_tree(tmp_path, cells=cells))

    assert counts[2] == 5
    assert len(rep) == 1
    assert rep[0]["level"] == "ERROR"
    assert rep[0]["check"] == "A21-kpi-drift"
    assert "B1 decode" in rep[0]["msg"]
    assert "16.4 tok/s" in rep[0]["msg"] and "15.9 tok/s" in rep[0]["msg"]


def test_a_stale_cumulative_chain_is_a_drift(tmp_path):
    cells = list(GOOD)
    cells[0] = "2.911\u00d7"

    rep, _ = _scan(_tree(tmp_path, cells=cells))

    assert len(rep) == 1
    assert "cumulative" in rep[0]["msg"]
    assert "2.911" in rep[0]["msg"] and "2.837" in rep[0]["msg"]


def test_a_merged_count_from_another_release_is_a_drift(tmp_path):
    cells = list(GOOD)
    cells[4] = "901 / 317"

    rep, _ = _scan(_tree(tmp_path, cells=cells))

    assert len(rep) == 1
    assert "merged/cycles" in rep[0]["msg"]
    assert "901 / 317" in rep[0]["msg"] and "900 / 316" in rep[0]["msg"]


def test_a_stale_prerelease_sha_is_a_drift(tmp_path):
    cells = list(GOOD)
    cells[5] = "c0ffee1"

    rep, _ = _scan(_tree(tmp_path, cells=cells))

    assert len(rep) == 1
    assert "prerelease" in rep[0]["msg"]
    assert "c0ffee1" in rep[0]["msg"] and "deadbee" in rep[0]["msg"]


def test_prefill_is_read_at_the_boards_zero_decimal_rule(tmp_path):
    # 901.63 prints as "902 ms"; a board that kept the raw two decimals is a
    # different string and therefore a drift, not a rounding coincidence.
    cells = list(GOOD)
    cells[3] = "901.63 ms"

    rep, _ = _scan(_tree(tmp_path, cells=cells))

    assert len(rep) == 1
    assert "prefill 512" in rep[0]["msg"]
    assert "901.63 ms" in rep[0]["msg"] and "902 ms" in rep[0]["msg"]


def test_a_block_missing_a_cell_is_unreadable_and_reported(tmp_path):
    # Before this was a finding the branch only bumped kpi_counts[3] and moved
    # on, so dropping a tile from the block was cheaper than forging one: a
    # forged number was an ERROR while a truncated block was a silent PASS.
    # An unreadable witness is never a skip -- it names the page it could not
    # read.
    rep, counts = _scan(_tree(tmp_path, cells=GOOD[:5]))

    assert len(rep) == 1
    assert rep[0]["level"] == "ERROR"
    assert rep[0]["check"] == "A21-kpi-unreadable"
    assert "v900" in rep[0]["msg"]
    assert "5 cell(s)" in rep[0]["msg"] and "6 manifest value(s)" in rep[0]["msg"]
    assert counts[3] == 1
    assert counts[1] == 0


def test_a_manifest_too_thin_to_bind_is_unreadable_too(tmp_path):
    # the same guard has two directions: six tiles over a manifest that carries
    # only three bindable values (chain, merged/cycles, prerelease) cannot be
    # checked either, and must not pass quietly.
    thin = {"version": "v900", "candidate_sha": "deadbee",
            "cumulative": 2.8371683108159402}

    rep, counts = _scan(_tree(tmp_path, manifest=thin))

    assert len(rep) == 1
    assert rep[0]["check"] == "A21-kpi-unreadable"
    assert "3 manifest value(s)" in rep[0]["msg"]
    assert counts[3] == 1
    assert counts[1] == 0


def test_a_renamed_chain_label_still_binds_by_position(tmp_path):
    # the label was renamed once and eight boards predate the rename; the block's
    # order is what the writer fixes, so an older label must not be accused.
    labels = ["cumulative speedup"] + CHAINS[1:]

    rep, counts = _scan(_tree(tmp_path, labels=labels))

    assert rep == []
    assert counts == [1, 6, 6, 0]


def test_a_bundle_without_a_dashboard_is_not_counted(tmp_path):
    tree = _tree(tmp_path)
    (tree / "results" / "versions" / "v900" / "dashboard.html").unlink()

    rep, counts = _scan(tree)

    assert rep == []
    assert counts == [0, 0, 0, 0]

"""A39: a frozen version's trend.json must be the archive prefix it froze.

``version_snapshot.py`` writes ``trend.json`` beside each ``manifest.json``: the
ledger as it stood at the cut, one point per cycle with a running ``cumulative``,
plus the scalars the version README quotes.  A13 binds the manifest's scalars and
the README's numbers, and its ``A13_UNOWNED_FILES`` says outright that
``trend.json`` and ``dashboard.html`` are never opened by any arm -- so the curve
a reader compares between two versions was a document nothing re-derived.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402

SPEC = [("900001", "accepted", 1.05), ("900002", "rejected", 0.99),
        ("900003", "accepted", 1.02)]


def _rows(spec=SPEC):
    rows = []
    for i, (run_id, decision, perf) in enumerate(spec):
        rows.append({"run_id": run_id, "decision": decision,
                     "perf_index": perf,
                     "created_at": f"2026-12-03T2{i}:05:00+0800"})
    return rows


def _trend(rows, cut=None):
    points, chain = [], 1.0
    for i, r in enumerate(rows):
        if r["decision"] == "accepted":
            chain *= r["perf_index"]
        points.append({"n": i + 1, "run_id": r["run_id"],
                       "created_at": r["created_at"], "decision": r["decision"],
                       "perf_index": r["perf_index"], "cumulative": chain})
    cut = len(points) if cut is None else cut
    accepted = [p for p in points if p["decision"] == "accepted"]
    return {"this_version_perf_index": accepted[-1]["perf_index"] if accepted else None,
            "cumulative": points[cut - 1]["cumulative"] if cut else 1.0,
            "gate": 1.03, "points": points[:cut]}


def _tree(tmp_path, rows=None, trend=None, manifest=None, version="v001"):
    rows = rows or _rows()
    base = tmp_path / "benchmarks"
    (base / "ledger").mkdir(parents=True)
    for r in rows:
        (base / "ledger" / f'{r["run_id"]}.json').write_text(json.dumps(r))
    vdir = base / "results" / "versions" / version
    vdir.mkdir(parents=True)
    t = trend if trend is not None else _trend(rows)
    accepted = [p for p in t["points"] if p["decision"] == "accepted"]
    man = manifest or {
        "version": version, "cycle": len(t["points"]),
        "run_id": accepted[-1]["run_id"] if accepted else None,
        "perf_index": accepted[-1]["perf_index"] if accepted else None,
        "cumulative": t["cumulative"], "gate": 1.03,
    }
    (vdir / "manifest.json").write_text(json.dumps(man))
    (vdir / "trend.json").write_text(json.dumps(t))
    gate = base / "results" / "gates" / "999999"
    gate.mkdir(parents=True)
    return base, [str(gate)]


def _scan(tmp_path, **kw):
    base, paths = _tree(tmp_path, **kw)
    rep, counts = [], []
    ce.check_version_trend(rep, paths, counts)
    return rep, counts


def test_matching_prefix_passes(tmp_path):
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 19, 19, 0]


def test_a_snapshot_that_kept_later_rows_is_caught(tmp_path):
    rows = _rows()
    trend = _trend(rows)
    manifest = {"version": "v001", "cycle": 2, "run_id": "r2",
                "perf_index": 1.05,
                "cumulative": 1.05, "gate": 1.03}
    rep, _ = _scan(tmp_path, rows=rows, trend=trend, manifest=manifest)
    assert [r["check"] for r in rep] == ["A39-version-trend-drift"]
    assert "holds 3 point(s)" in rep[0]["msg"]


def test_a_chain_accumulated_with_another_rule_is_caught(tmp_path):
    rows = _rows()
    trend = _trend(rows)
    trend["points"][2]["cumulative"] = 1.05 * 0.99 * 1.02
    rep, _ = _scan(tmp_path, rows=rows, trend=trend)
    assert [r["check"] for r in rep] == ["A39-version-trend-drift"]
    assert "cumulative is" in rep[0]["msg"]


def test_a_point_that_no_longer_matches_its_row_is_caught(tmp_path):
    rows = _rows()
    trend = _trend(rows)
    trend["points"][1]["decision"] = "accepted"
    rep, _ = _scan(tmp_path, rows=rows, trend=trend)
    assert [r["check"] for r in rep] == ["A39-version-trend-drift"]
    assert "decision is" in rep[0]["msg"]


def test_the_version_scalar_must_be_the_row_it_names(tmp_path):
    rows = _rows()
    trend = _trend(rows)
    trend["this_version_perf_index"] = 1.5
    rep, _ = _scan(tmp_path, rows=rows, trend=trend)
    assert [r["check"] for r in rep] == ["A39-version-trend-drift"]
    assert "this_version_perf_index is" in rep[0]["msg"]


def test_an_unreadable_trend_is_counted_not_passed(tmp_path):
    base, paths = _tree(tmp_path)
    (base / "results" / "versions" / "v001" / "trend.json").write_text("{not json")
    rep, counts = [], []
    ce.check_version_trend(rep, paths, counts)
    assert [r["check"] for r in rep] == ["A39-version-trend-drift"]
    assert counts[3] == 1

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

import pytest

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
    # The manifest names a row that exists: this case is about a snapshot that
    # kept later points, and an anchor the ledger does not hold would now be an
    # A39-version-trend-unreadable of its own (the old fixture relied on that
    # surface being silent, which was the defect).
    manifest = {"version": "v001", "cycle": 2, "run_id": "900003",
                "perf_index": 1.02,
                "cumulative": 1.05 * 0.99 * 1.02, "gate": 1.03}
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


# ---------------------------------------------------------------------------
# An unreadable subject is an ERROR, never a skip -- and never a drift.
#
# ``A39-version-trend-unreadable`` was promised by the docstring and emitted by no
# code path: each surface below either printed the bundle under
# ``A39-version-trend-drift`` (accusing a curve of disagreeing with an archive it
# had not been compared with) or bumped the unreadable counter and skipped the
# bundle with no finding at all.  These cases pin one surface each -- and only the
# ones this arm owns: ``trend.json`` itself and the two directory listings.  Every
# manifest-side surface belongs to A13 (its bundle inventory and scalar binding) or
# to ``check_release_state.py``, and the boundary tests below pin that silence.
# ---------------------------------------------------------------------------

UNREADABLE_CASES = [
    ("trend_not_json", "could not be read as JSON", "trend.json"),
    ("trend_is_array", "not a JSON object", "trend.json"),
    ("trend_has_no_points", "carries no 'points' list", "trend.json"),
    ("ledger_unlistable", "cannot be listed", "ledger"),
    ("versions_unlistable", "versions directory cannot be listed", "versions"),
]


@pytest.mark.parametrize("label, needle, path_tail", UNREADABLE_CASES)
def test_an_unreadable_subject_is_an_error_not_a_skip(
        tmp_path, monkeypatch, label, needle, path_tail):
    base, paths = _tree(tmp_path)
    vdir = base / "results" / "versions" / "v001"
    trend_path = vdir / "trend.json"
    man_path = vdir / "manifest.json"
    if label == "trend_not_json":
        trend_path.write_text("{not json")
    elif label == "trend_is_array":
        trend_path.write_text("[1]")
    elif label == "trend_has_no_points":
        trend_path.write_text(json.dumps({"gate": 1.03}))
    elif label in ("ledger_unlistable", "versions_unlistable"):
        real = ce.os.listdir
        target = base / "ledger" if label == "ledger_unlistable" else (
            base / "results" / "versions")

        def _listdir(path):
            if str(path) == str(target):
                raise OSError("permission denied")
            return real(path)
        monkeypatch.setattr(ce.os, "listdir", _listdir)
    else:  # pragma: no cover - a typo in the table must not pass silently
        raise AssertionError(label)

    rep, counts = [], []
    ce.check_version_trend(rep, paths, counts)
    assert [r["check"] for r in rep] == ["A39-version-trend-unreadable"]
    assert needle in rep[0]["msg"]
    assert rep[0]["path"].endswith(path_tail)
    assert counts[3] >= 1

# ---------------------------------------------------------------------------
# The surfaces that must stay SILENT, because the file is another arm's subject.
#
# The line is whose file it is, not how broken it looks: a manifest that is
# absent, unparsable, not an object, states no cycle, or names a run this ledger
# keeps no row for is A13's finding or check_release_state.py's, and a point this
# ledger cannot bind is the normal shape of a partial copy (a bundle frozen at
# cycle N carries N points; a one-row mini archive cannot bind the other N-1).
# tests/test_check_evidence_ledger.py pins all of them as a PASS (T1/T6/T7), so an
# emission here would redden seven tests in a neighbour file and report one defect
# under two ids.  The unreadable counter still moves, so the line stays honest.
# ---------------------------------------------------------------------------

SILENT_CASES = [
    ("manifest_missing", "manifest.json"),
    ("manifest_not_json", "manifest.json"),
    ("manifest_is_array", "manifest.json"),
    ("manifest_has_no_cycle", "manifest.json"),
    ("manifest_names_absent_run", "manifest.json"),
    ("a_point_names_an_absent_run", "trend.json"),
]


@pytest.mark.parametrize("label, path_tail", SILENT_CASES)
def test_a_subject_another_arm_owns_is_counted_not_reported(tmp_path, label, path_tail):
    base, paths = _tree(tmp_path)
    vdir = base / "results" / "versions" / "v001"
    man_path = vdir / "manifest.json"
    if label == "manifest_missing":
        man_path.unlink()
    elif label == "manifest_not_json":
        man_path.write_text("{not json")
    elif label == "manifest_is_array":
        man_path.write_text("[1]")
    elif label == "manifest_has_no_cycle":
        man_path.write_text(json.dumps({"version": "v001", "run_id": "900003"}))
    elif label == "manifest_names_absent_run":
        man = json.loads(man_path.read_text())
        man["run_id"] = "999999"
        man_path.write_text(json.dumps(man))
    elif label == "a_point_names_an_absent_run":
        (base / "ledger" / "900002.json").unlink()
    else:  # pragma: no cover
        raise AssertionError(label)

    rep, counts = [], []
    ce.check_version_trend(rep, paths, counts)
    assert rep == [], [r["check"] for r in rep]
    assert counts[3] == 1

"""A97: a frozen bundle's trend.json must still be the archive's own curve."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

ROWS = [
    {"run_id": "001", "created_at": "2026-11-30T00:00:01+0800", "decision": "accepted",
     "perf_index": 1.0969167441521719},
    {"run_id": "002", "created_at": "2026-11-30T00:10:00+0800", "decision": "inconclusive",
     "perf_index": 1.0913108129196412},
    {"run_id": "003", "created_at": "2026-11-30T00:20:00+0800", "decision": "accepted",
     "perf_index": 1.130756377762904},
]


def _point(row, n):
    return {"n": n, "run_id": row["run_id"], "created_at": row["created_at"],
            "decision": row["decision"], "perf_index": row["perf_index"], "cumulative": 1.0}


def _trend(points, own=1.130756377762904):
    return {"this_version_perf_index": own, "cumulative": 1.24, "gate": 1.03, "points": points}


def _repo(tmp_path, bundles, rows=ROWS):
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    for row in rows:
        (ledger / f"{row['run_id']}.json").write_text(json.dumps(row), encoding="utf-8")
    versions = repo / "benchmarks" / "results" / "versions"
    versions.mkdir(parents=True)
    for name, (trend, manifest) in bundles.items():
        bundle = versions / name
        bundle.mkdir()
        if trend is not None:
            text = trend if isinstance(trend, str) else json.dumps(trend)
            (bundle / "trend.json").write_text(text, encoding="utf-8")
        if manifest is not None:
            (bundle / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_bundle_trend(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_curve_that_is_the_archive_prefix_is_clean(tmp_path):
    repo = _repo(tmp_path, {"v003": (_trend([_point(r, i) for i, r in enumerate(ROWS, 1)]),
                                     {"run_id": "003", "perf_index": 1.130756377762904})})
    rep, counts = _scan(repo)
    assert rep == []
    assert counts[0] == 1 and counts[1] == 6 and counts[2] == 0


def test_a_curve_that_stops_short_of_its_own_run_is_flagged(tmp_path):
    repo = _repo(tmp_path, {"v003": (_trend([_point(ROWS[0], 1)]),
                                     {"run_id": "003", "perf_index": 1.130756377762904})})
    rep, _ = _scan(repo)
    assert len(rep) == 1 and "plots 1 point(s)" in rep[0]["msg"]


def test_a_point_that_repeats_the_wrong_row_is_flagged(tmp_path):
    points = [_point(ROWS[0], 1), _point(ROWS[2], 2), _point(ROWS[2], 3)]
    repo = _repo(tmp_path, {"v003": (_trend(points), {"run_id": "003", "perf_index": 1.130756377762904})})
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert "run_id '003' != '002'" in rep[0]["msg"]
    assert counts[2] == 1


def test_a_drifted_perf_index_is_flagged(tmp_path):
    points = [_point(r, i) for i, r in enumerate(ROWS, 1)]
    points[1] = dict(points[1], perf_index=0.5)
    repo = _repo(tmp_path, {"v003": (_trend(points), {"run_id": "003", "perf_index": 1.130756377762904})})
    rep, _ = _scan(repo)
    assert len(rep) == 1 and "perf_index 0.5" in rep[0]["msg"]


def test_a_bundle_that_misstates_its_own_cycle_is_flagged(tmp_path):
    points = [_point(r, i) for i, r in enumerate(ROWS, 1)]
    repo = _repo(tmp_path, {"v003": (_trend(points, own=1.5), {"run_id": "003", "perf_index": 1.25})})
    rep, counts = _scan(repo)
    assert len(rep) == 1 and "calls its own cycle" in rep[0]["msg"]
    assert counts[2] == 1


def test_a_bundle_citing_a_missing_run_is_flagged(tmp_path):
    repo = _repo(tmp_path, {"v009": (_trend([], own=1.0), {"run_id": "999", "perf_index": 1.0})})
    rep, _ = _scan(repo)
    assert len(rep) == 1 and "no benchmarks/ledger row holds" in rep[0]["msg"]


def test_a_bundle_without_a_manifest_or_a_ledger_is_silent(tmp_path):
    repo = _repo(tmp_path, {"v003": (_trend([_point(ROWS[0], 1)]), None)})
    assert _scan(repo) == ([], [0, 0, 0])
    (repo / "benchmarks" / "ledger").rename(repo / "benchmarks" / "gone")
    assert _scan(repo) == ([], [0, 0, 0])

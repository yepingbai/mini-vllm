"""The board's published-version list must be the bundles' own manifests.

Measured: 11 entries, each agreeing with its own manifest on run id, created_at,
perf_index, cumulative product and candidate sha, in the bundles' own order.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402

BUNDLES = (
    ("v001", "20261130-004831", "2026-11-30T00:55:53+0800", 1.0969167441521719, "d99e4405"),
    ("v002", "011820", "2026-11-30T01:41:24+0800", 1.130756377762904, "8a3f11c2"),
)


def _entry(name, run, created, perf, sha, cumulative=None):
    return {"version": name, "run_id": run, "created_at": created, "perf_index": perf,
            "cumulative": perf if cumulative is None else cumulative, "candidate_sha": sha}


def _entries(bundles=BUNDLES):
    product = 1.0
    out = []
    for name, run, created, perf, sha in bundles:
        product *= perf
        out.append(_entry(name, run, created, perf, sha, cumulative=product))
    return out


def _tree(root, entries=None, bundles=BUNDLES, drop_board=False, board=None):
    versions = Path(root) / "benchmarks" / "results" / "versions"
    versions.mkdir(parents=True, exist_ok=True)
    cumulative = 1.0
    for name, run, created, perf, sha in bundles:
        bundle = versions / name
        bundle.mkdir(parents=True, exist_ok=True)
        cumulative *= perf
        (bundle / "manifest.json").write_text(json.dumps(
            {"version": name, "run_id": run, "created_at": created, "perf_index": perf,
             "cumulative": cumulative, "candidate_sha": sha}))
    base = Path(root) / "benchmarks" / "results" / "dashboard"
    base.mkdir(parents=True, exist_ok=True)
    if drop_board:
        return
    listed = entries if entries is not None else _entries(bundles)
    (base / "dashboard.json").write_text(
        board if board is not None else json.dumps({"versions": listed, "cycles": []}))


def test_the_intact_list_is_the_bundles(tmp_path):
    _tree(tmp_path)
    assert crs._dashboard_version_list_unbound(tmp_path) == []


def test_a_tree_without_a_board_is_not_judged(tmp_path):
    _tree(tmp_path, drop_board=True)
    assert crs._dashboard_version_list_unbound(tmp_path) == []


def test_a_tree_without_bundles_is_not_judged(tmp_path):
    _tree(tmp_path, bundles=(), entries=[])
    assert crs._dashboard_version_list_unbound(tmp_path) == []


def test_a_run_id_over_the_manifest_is_a_problem(tmp_path):
    _tree(tmp_path)
    entries = _entries()
    entries[1]["run_id"] = "999999"
    _tree(tmp_path, entries=entries)
    bad = crs._dashboard_version_list_unbound(tmp_path)
    assert any("v002: the board states run_id '999999'" in msg for msg in bad), bad


def test_a_candidate_sha_over_the_manifest_is_a_problem(tmp_path):
    _tree(tmp_path)
    entries = _entries()
    entries[0]["candidate_sha"] = "deadbeef"
    _tree(tmp_path, entries=entries)
    bad = crs._dashboard_version_list_unbound(tmp_path)
    assert any("v001: the board states candidate_sha 'deadbeef'" in msg for msg in bad), bad


def test_a_perf_index_over_the_manifest_is_a_problem(tmp_path):
    _tree(tmp_path)
    entries = _entries()
    entries[1]["perf_index"] = 1.2
    _tree(tmp_path, entries=entries)
    bad = crs._dashboard_version_list_unbound(tmp_path)
    assert any("v002: the board states perf_index 1.2" in msg for msg in bad), bad


def test_a_cumulative_over_the_manifest_is_a_problem(tmp_path):
    _tree(tmp_path)
    entries = _entries()
    entries[1]["cumulative"] = 9.9
    _tree(tmp_path, entries=entries)
    bad = crs._dashboard_version_list_unbound(tmp_path)
    assert any("v002: the board states cumulative 9.9" in msg for msg in bad), bad


def test_a_created_at_over_the_manifest_is_a_problem(tmp_path):
    _tree(tmp_path)
    entries = _entries()
    entries[0]["created_at"] = "2026-12-01T00:00:00+0800"
    _tree(tmp_path, entries=entries)
    bad = crs._dashboard_version_list_unbound(tmp_path)
    assert any("v001: the board states created_at" in msg for msg in bad), bad


def test_a_version_listed_twice_is_a_problem(tmp_path):
    _tree(tmp_path)
    entries = _entries()
    entries.append(dict(entries[0]))
    _tree(tmp_path, entries=entries)
    bad = crs._dashboard_version_list_unbound(tmp_path)
    assert any("lists v001 twice" in msg for msg in bad), bad


def test_bundles_wound_back_in_time_are_a_problem(tmp_path):
    _tree(tmp_path)
    entries = _entries()
    entries.reverse()
    _tree(tmp_path, entries=entries)
    bad = crs._dashboard_version_list_unbound(tmp_path)
    assert any("before v002" in msg for msg in bad), bad


def test_an_entry_with_no_bundle_is_not_judged(tmp_path):
    _tree(tmp_path)
    entries = _entries()
    entries.append(_entry("v009", "999999", "2026-12-09T00:00:00+0800", 1.01, "cafebabe"))
    _tree(tmp_path, entries=entries)
    assert crs._dashboard_version_list_unbound(tmp_path) == []


def test_a_field_the_board_omits_states_no_number(tmp_path):
    _tree(tmp_path)
    entries = [{"version": name} for name, *_rest in BUNDLES]
    _tree(tmp_path, entries=entries)
    assert crs._dashboard_version_list_unbound(tmp_path) == []


def test_a_board_without_a_versions_list_is_not_judged(tmp_path):
    _tree(tmp_path, board=json.dumps({"cycles": [], "summary": {"accepted": 0}}))
    assert crs._dashboard_version_list_unbound(tmp_path) == []


def test_a_float_within_the_tolerance_is_not_a_problem(tmp_path):
    _tree(tmp_path)
    entries = _entries()
    entries[0]["perf_index"] = BUNDLES[0][3] + 1e-12
    _tree(tmp_path, entries=entries)
    assert crs._dashboard_version_list_unbound(tmp_path) == []

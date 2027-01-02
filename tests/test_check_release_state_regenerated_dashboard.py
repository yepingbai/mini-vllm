"""Tests for the dashboard reader in ``check_release_state``.

The arm judged here is
``_regenerated_artifacts_include_the_dashboard_bundle_unbound``: a record that
says publish regenerated files must name the five files the dashboard bundle is
built from, because ``prelease_publish.py`` rebuilds that page on every run.
"""

import json
import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

DASHBOARD = (
    "benchmarks/results/dashboard/dashboard.json",
    "benchmarks/results/dashboard/index.html",
    "benchmarks/results/dashboard/ledger-index.json",
    "benchmarks/results/dashboard/live-cycles-data.js",
    "benchmarks/results/dashboard/live.html",
)


def _load_checker():
    spec = spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = module_from_spec(spec)
    sys.modules["check_release_state"] = module
    spec.loader.exec_module(module)
    return module


checker = _load_checker()


def _write(root, named=None, names=("no_gate",), field=True):
    for name in names:
        target = Path(root) / "benchmarks/results/gates/120000" / f"{name}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {"kind": "gate_no_gate", "decision": "rejected"}
        if field:
            payload["regenerated_artifacts_by_publish"] = (
                list(DASHBOARD) if named is None else list(named)
            )
        target.write_text(json.dumps(payload), encoding="utf-8")


def _arm(root):
    return checker._regenerated_artifacts_include_the_dashboard_bundle_unbound(root)


def test_a_list_naming_the_whole_bundle_passes(tmp_path):
    _write(tmp_path)
    assert _arm(tmp_path) == []


def test_the_dashboard_json_is_required(tmp_path):
    _write(tmp_path, named=[p for p in DASHBOARD if not p.endswith("dashboard.json")])
    bad = _arm(tmp_path)
    assert len(bad) == 1
    assert "dashboard.json" in bad[0]


def test_the_live_page_is_required(tmp_path):
    _write(tmp_path, named=[p for p in DASHBOARD if not p.endswith("live.html")])
    bad = _arm(tmp_path)
    assert len(bad) == 1
    assert "live.html" in bad[0]


def test_the_cycles_data_file_is_required(tmp_path):
    _write(tmp_path, named=[p for p in DASHBOARD if not p.endswith("live-cycles-data.js")])
    bad = _arm(tmp_path)
    assert len(bad) == 1
    assert "live-cycles-data.js" in bad[0]


def test_the_ledger_index_is_required(tmp_path):
    _write(tmp_path, named=[p for p in DASHBOARD if not p.endswith("ledger-index.json")])
    bad = _arm(tmp_path)
    assert len(bad) == 1
    assert "ledger-index.json" in bad[0]


def test_the_index_page_is_required(tmp_path):
    _write(tmp_path, named=[p for p in DASHBOARD if not p.endswith("index.html")])
    bad = _arm(tmp_path)
    assert len(bad) == 1
    assert "index.html" in bad[0]


def test_a_list_of_only_unrelated_artifacts_names_five_missing(tmp_path):
    _write(tmp_path, named=["benchmarks/results/GATE_REGISTRY.md"])
    bad = _arm(tmp_path)
    assert len(bad) == 1
    assert "names 5 fewer dashboard files" in bad[0]


def test_a_record_without_the_field_is_not_judged(tmp_path):
    _write(tmp_path, field=False)
    assert _arm(tmp_path) == []


def test_an_empty_list_is_not_a_claim(tmp_path):
    _write(tmp_path, named=[])
    assert _arm(tmp_path) == []


def test_a_gate_record_is_read_as_well(tmp_path):
    _write(tmp_path, names=("gate",), named=[])
    _write(tmp_path, names=("no_gate",))
    _write(tmp_path, names=("gate",), named=["benchmarks/results/PERF_TREND.md"])
    bad = _arm(tmp_path)
    assert len(bad) == 1
    assert "gate.json" in bad[0]


def test_a_path_with_a_dot_prefix_still_counts(tmp_path):
    _write(tmp_path, named=["./" + p for p in DASHBOARD])
    assert _arm(tmp_path) == []


def test_a_dashboard_file_in_another_directory_does_not_count(tmp_path):
    _write(
        tmp_path,
        named=[
            path
            for path in DASHBOARD
            if not path.endswith("index.html")
        ]
        + ["benchmarks/results/figs/index.html"],
    )
    bad = _arm(tmp_path)
    assert len(bad) == 1
    assert "index.html" in bad[0]


def test_the_real_archive_still_passes(tmp_path):
    assert _arm(ROOT) == []

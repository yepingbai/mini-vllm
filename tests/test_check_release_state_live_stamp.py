"""Tests for the stamp reader in ``check_release_state``.

The arm judged here is
``_live_cycle_stamp_is_the_minute_its_timestamp_names_unbound``: the short clock
label a plotted cycle prints must be the minute its own ``created_at`` names.
"""

import json
import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_checker():
    spec = spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = module_from_spec(spec)
    sys.modules["check_release_state"] = module
    spec.loader.exec_module(module)
    return module


checker = _load_checker()

CYCLE = {
    "n": 1,
    "run_id": "000001",
    "created_at": "2026-11-30T00:55:53+0800",
    "stamp": "11-30 00:55",
    "decision": "accepted",
}


def _write(root, cycles=None):
    payload = {"cycles": cycles if cycles is not None else [dict(CYCLE)]}
    target = Path(root) / "benchmarks/results/dashboard/live-cycles-data.js"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("window.__LIVE__ = " + json.dumps(payload) + ";\n", encoding="utf-8")


def _arm(root):
    return checker._live_cycle_stamp_is_the_minute_its_timestamp_names_unbound(root)


def test_the_matching_minute_passes(tmp_path):
    _write(tmp_path)
    assert _arm(tmp_path) == []


def test_a_stamp_one_minute_off_is_reported(tmp_path):
    cycle = dict(CYCLE, stamp="11-30 00:56")
    _write(tmp_path, [cycle])
    bad = _arm(tmp_path)
    assert len(bad) == 1
    assert "000001" in bad[0]


def test_a_stamp_with_the_wrong_day_is_reported(tmp_path):
    cycle = dict(CYCLE, stamp="11-29 00:55")
    _write(tmp_path, [cycle])
    assert len(_arm(tmp_path)) == 1


def test_a_stamp_in_iso_form_is_reported(tmp_path):
    cycle = dict(CYCLE, stamp="2026-11-30T00:55:53")
    _write(tmp_path, [cycle])
    assert len(_arm(tmp_path)) == 1


def test_a_missing_dashboard_file_is_not_judged(tmp_path):
    assert _arm(tmp_path) == []


def test_a_cycle_without_a_stamp_is_not_judged(tmp_path):
    cycle = dict(CYCLE)
    cycle.pop("stamp")
    _write(tmp_path, [cycle])
    assert _arm(tmp_path) == []


def test_a_cycle_without_a_timestamp_is_not_judged(tmp_path):
    cycle = dict(CYCLE)
    cycle.pop("created_at")
    _write(tmp_path, [cycle])
    assert _arm(tmp_path) == []


def test_a_non_string_stamp_is_not_judged(tmp_path):
    _write(tmp_path, [dict(CYCLE, stamp=11300055)])
    assert _arm(tmp_path) == []


def test_an_unreadable_timestamp_is_reported(tmp_path):
    _write(tmp_path, [dict(CYCLE, created_at="yesterday")])
    bad = _arm(tmp_path)
    assert len(bad) == 1
    assert "not a timestamp" in bad[0]


def test_an_offset_less_timestamp_still_names_its_minute(tmp_path):
    _write(tmp_path, [dict(CYCLE, created_at="2026-11-30T00:55:53")])
    assert _arm(tmp_path) == []


def test_surrounding_space_in_the_stamp_is_ignored(tmp_path):
    _write(tmp_path, [dict(CYCLE, stamp=" 11-30 00:55 ")])
    assert _arm(tmp_path) == []


def test_a_document_without_a_cycles_list_is_reported(tmp_path):
    target = Path(tmp_path) / "benchmarks/results/dashboard/live-cycles-data.js"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("window.__LIVE__ = {};\n", encoding="utf-8")
    bad = _arm(tmp_path)
    assert len(bad) == 1
    assert "no cycles list" in bad[0]


def test_the_real_archive_still_passes(tmp_path):
    assert _arm(ROOT) == []

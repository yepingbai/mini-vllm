"""Tests for the dashboard headline arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _dashboard_summary_names_the_latest_release_unbound as arm  # noqa: E402


def _write(root: Path, summary, versions, latest="v011", count=None) -> None:
    d = root / "benchmarks" / "results" / "dashboard"
    d.mkdir(parents=True, exist_ok=True)
    (d / "dashboard.json").write_text(json.dumps({"summary": summary}), encoding="utf-8")
    v = root / "benchmarks" / "results" / "versions"
    v.mkdir(parents=True, exist_ok=True)
    doc = {"versions": versions, "latest": latest}
    if count is not None:
        doc["count"] = count
    (v / "index.json").write_text(json.dumps(doc), encoding="utf-8")


def _version(name="v011", run="033005", cumulative=2.83):
    return {"version": name, "run_id": run, "perf_index": 1.1, "cumulative": cumulative}


def _summary(accepted=1, cumulative=2.83, cycle="033005"):
    return {"accepted": accepted, "cumulative": cumulative, "latest_cycle": cycle}


def test_no_dashboard_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_matching_headline_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, _summary(), [_version()], count=1)
    assert arm(tmp_path) == []


def test_a_cumulative_that_differs_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, _summary(cumulative=2.5), [_version()], count=1)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "cumulative" in rows[0]


def test_a_latest_cycle_that_differs_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, _summary(cycle="999999"), [_version()], count=1)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "latest_cycle" in rows[0]


def test_an_accepted_count_that_differs_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, _summary(accepted=2), [_version()], count=1)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "accepted" in rows[0]


def test_the_count_falls_back_to_the_listed_length(tmp_path: Path) -> None:
    _write(tmp_path, _summary(accepted=1), [_version()])
    assert arm(tmp_path) == []


def test_the_newest_row_is_the_one_compared_not_the_first(tmp_path: Path) -> None:
    _write(
        tmp_path,
        _summary(accepted=2, cumulative=1.1),
        [_version(name="v010", run="000001", cumulative=1.1), _version()],
        count=2,
    )
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v011" in rows[0]


def test_a_missing_cumulative_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, {"accepted": 1, "latest_cycle": "033005"}, [_version()], count=1)
    assert arm(tmp_path) == []


def test_a_missing_latest_cycle_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, {"accepted": 1, "cumulative": 2.83}, [_version()], count=1)
    assert arm(tmp_path) == []


def test_a_missing_accepted_count_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, {"cumulative": 2.83, "latest_cycle": "033005"}, [_version()], count=1)
    assert arm(tmp_path) == []


def test_a_boolean_cumulative_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, _summary(cumulative=True), [_version()], count=1)
    assert arm(tmp_path) == []


def test_an_unreadable_dashboard_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "dashboard"
    d.mkdir(parents=True)
    (d / "dashboard.json").write_text("{", encoding="utf-8")
    v = tmp_path / "benchmarks" / "results" / "versions"
    v.mkdir(parents=True)
    (v / "index.json").write_text(json.dumps({"versions": [_version()], "latest": "v011"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_empty_version_list_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, _summary(), [], count=0)
    assert arm(tmp_path) == []


def test_each_wrong_field_is_reported_separately(tmp_path: Path) -> None:
    _write(tmp_path, _summary(accepted=9, cumulative=1.0, cycle="x"), [_version()], count=1)
    assert len(arm(tmp_path)) == 3


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_dashboard_summary_names_the_latest_release_unbound(root)" in text
    assert "bad_dashboard_summary_names_the_latest_release" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "the dashboard headline does not name the newest release in the index" in text

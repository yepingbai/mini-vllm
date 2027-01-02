"""Tests for the dashboard-summary-reads-its-bundle arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _dashboard_summary_reads_the_bundle_it_names_unbound as arm,
)

SUMMARY = {
    "latest_perf_index": 1.0995477010754384,
    "b1": 15.93615381587703,
    "b8": 78.7643590802359,
    "prefill_ms": 901.6266828402877,
}
CASES = {
    "decode_b1": {"candidate": 15.93615381587703},
    "decode_b8": {"candidate": 78.7643590802359},
    "prefill_512": {"candidate": 901.6266828402877},
}


def _write(
    root: Path,
    summary: object = SUMMARY,
    cases: object = CASES,
    perf_index: object = 1.0995477010754384,
    latest: object = "v011",
    bundle: str = "v011",
    index: bool = True,
    board: bool = True,
    manifest: bool = True,
) -> None:
    versions = root / "benchmarks" / "results" / "versions"
    versions.mkdir(parents=True, exist_ok=True)
    if index:
        (versions / "index.json").write_text(json.dumps({"latest": latest}), encoding="utf-8")
    d = versions / bundle
    d.mkdir(parents=True, exist_ok=True)
    if manifest:
        (d / "manifest.json").write_text(
            json.dumps({"version": bundle, "cases": cases, "perf_index": perf_index}),
            encoding="utf-8",
        )
    dash = root / "benchmarks" / "results" / "dashboard"
    dash.mkdir(parents=True, exist_ok=True)
    if board:
        (dash / "dashboard.json").write_text(json.dumps({"summary": summary}), encoding="utf-8")


def test_no_board_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_board_that_reads_its_bundle_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_a_b1_from_another_release_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, summary={**SUMMARY, "b1": 10.727062550501124})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "b1" in rows[0]


def test_a_b8_from_another_release_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, summary={**SUMMARY, "b8": 29.69353691994182})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "b8" in rows[0]


def test_a_prefill_ttft_from_another_release_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, summary={**SUMMARY, "prefill_ms": 1409.4080701470375})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "prefill_ms" in rows[0]


def test_an_index_from_another_release_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, summary={**SUMMARY, "latest_perf_index": 1.1659242746272722})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "latest_perf_index" in rows[0]


def test_a_drifted_throughput_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, summary={**SUMMARY, "b8": 78.8})
    assert len(arm(tmp_path)) == 1


def test_the_bundle_the_index_names_is_the_one_read(tmp_path: Path) -> None:
    _write(tmp_path, latest="v010", bundle="v010",
           cases={"decode_b1": {"candidate": 10.727062550501124},
                  "decode_b8": {"candidate": 61.6218024253069},
                  "prefill_512": {"candidate": 1327.821041457355}},
           perf_index=1.0462)
    rows = arm(tmp_path)
    assert len(rows) == 4
    assert all("v010" in row for row in rows)


def test_a_board_without_a_summary_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, summary={})
    assert arm(tmp_path) == []


def test_a_summary_without_readings_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, summary={"cycles": 1538}, perf_index=None)
    assert arm(tmp_path) == []


def test_an_index_without_a_latest_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, latest=None)
    assert arm(tmp_path) == []


def test_an_index_that_is_not_a_mapping_is_out_of_scope(tmp_path: Path) -> None:
    versions = tmp_path / "benchmarks" / "results" / "versions"
    versions.mkdir(parents=True)
    (versions / "index.json").write_text(json.dumps([1, 2]), encoding="utf-8")
    dash = tmp_path / "benchmarks" / "results" / "dashboard"
    dash.mkdir(parents=True)
    (dash / "dashboard.json").write_text(json.dumps({"summary": SUMMARY}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_bundle_without_cases_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, cases={})
    assert arm(tmp_path) == []


def test_a_case_without_a_candidate_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, cases={"decode_b1": {"baseline": 15.0}}, perf_index=None)
    assert arm(tmp_path) == []


def test_a_missing_manifest_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, manifest=False)
    assert arm(tmp_path) == []


def test_a_missing_index_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, index=False)
    assert arm(tmp_path) == []


def test_a_boolean_reading_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, summary={**SUMMARY, "b1": True})
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_dashboard_summary_reads_the_bundle_it_names_unbound(root)" in text
    assert "bad_dashboard_summary_reads_the_bundle_it_names" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "the board prints a headline its own latest bundle does not hold" in text

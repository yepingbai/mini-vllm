"""Tests for the arm that holds a results row's counts to its traces."""

from __future__ import annotations

import csv
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_results_row_counts_are_the_numbers_its_traces_state_unbound"

COLUMNS = ["scenario", "batch", "prompt_len", "output_len", "threads",
           "n_requests", "preemptions", "kv_usage_peak", "peak_rss_mb", "cpu_util"]

S1 = {"scenario": "S1", "batch": 8, "prompt_len": 128, "output_len": 32, "threads": 8,
      "n_requests": 8, "preemptions": 0, "kv_usage_peak": 0.312, "peak_rss_mb": 4296.1,
      "cpu_util": 0.343}


def _module():
    spec = importlib.util.spec_from_file_location(
        "release_state_under_test", ROOT / "scripts" / "check_release_state.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def arm():
    return getattr(_module(), ARM)


def _root(tmp_path: Path, rows: list[dict] | None = None,
          raws: list[dict] | None = None) -> Path:
    results = tmp_path / "benchmarks" / "results"
    raw = results / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    table_rows = rows if rows is not None else [dict(S1)]
    with (results / "summary.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for row in table_rows:
            writer.writerow(row)
    entries = raws if raws is not None else [dict(S1, type="summary")]
    for index, entry in enumerate(entries):
        (raw / f"S1_B8_L128_out32_T8_r{index}.jsonl").write_text(
            json.dumps(entry) + "\n", encoding="utf-8")
    return tmp_path


def test_counts_matching_the_trace_are_silent(arm, tmp_path):
    assert arm(_root(tmp_path)) == []


def test_a_request_count_below_the_trace_breaks(arm, tmp_path):
    rows = [dict(S1, n_requests=1)]
    assert len(arm(_root(tmp_path, rows=rows))) == 1


def test_a_preemption_count_above_the_trace_breaks(arm, tmp_path):
    rows = [dict(S1, preemptions=3)]
    assert len(arm(_root(tmp_path, rows=rows))) == 1


def test_a_cache_occupancy_from_another_run_breaks(arm, tmp_path):
    rows = [dict(S1, kv_usage_peak=0.039)]
    assert len(arm(_root(tmp_path, rows=rows))) == 1


def test_a_peak_rss_from_another_run_breaks(arm, tmp_path):
    rows = [dict(S1, peak_rss_mb=3999.0)]
    assert len(arm(_root(tmp_path, rows=rows))) == 1


def test_every_repeat_must_agree(arm, tmp_path):
    raws = [dict(S1, type="summary"),
            dict(S1, type="summary", preemptions=2)]
    assert len(arm(_root(tmp_path, raws=raws))) == 1


def test_the_break_names_the_configuration(arm, tmp_path):
    rows = [dict(S1, preemptions=3)]
    assert "S1 B8 L128 out32 T8" in arm(_root(tmp_path, rows=rows))[0]


def test_the_break_names_the_column_and_both_values(arm, tmp_path):
    rows = [dict(S1, preemptions=3)]
    message = arm(_root(tmp_path, rows=rows))[0]
    assert "preemptions=3.0" in message and "preemptions=0.0" in message


def test_a_cell_the_row_leaves_empty_is_skipped(arm, tmp_path):
    rows = [dict(S1, preemptions="")]
    assert arm(_root(tmp_path, rows=rows)) == []


def test_a_cell_that_is_not_a_number_is_skipped(arm, tmp_path):
    rows = [dict(S1, peak_rss_mb="lots")]
    assert arm(_root(tmp_path, rows=rows)) == []


def test_a_column_the_trace_does_not_state_is_skipped(arm, tmp_path):
    raws = [dict(S1, type="summary", preemptions=None)]
    rows = [dict(S1, preemptions=9)]
    assert arm(_root(tmp_path, rows=rows, raws=raws)) == []


def test_a_row_without_an_archived_run_is_skipped(arm, tmp_path):
    rows = [dict(S1, preemptions=9)]
    raws = [dict(S1, type="summary", scenario="S9", batch=1)]
    assert arm(_root(tmp_path, rows=rows, raws=raws)) == []


def test_a_row_with_an_unparsable_configuration_is_skipped(arm, tmp_path):
    rows = [dict(S1, batch="eight", preemptions=9)]
    assert arm(_root(tmp_path, rows=rows)) == []


def test_cpu_util_is_not_read(arm, tmp_path):
    rows = [dict(S1, cpu_util=0.999)]
    raws = [dict(S1, type="summary", cpu_util=0.29)]
    assert arm(_root(tmp_path, rows=rows, raws=raws)) == []


def test_a_missing_archive_is_silent(arm, tmp_path):
    results = tmp_path / "benchmarks" / "results"
    results.mkdir(parents=True, exist_ok=True)
    (results / "summary.csv").write_text("scenario,batch\nS1,8\n", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_missing_table_is_silent(arm, tmp_path):
    (tmp_path / "benchmarks" / "results" / "raw").mkdir(parents=True, exist_ok=True)
    assert arm(tmp_path) == []


def test_the_archive_agrees_with_itself_and_the_arm_is_wired(arm):
    assert arm(ROOT) == []
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_results_row_counts_are_the_numbers_its_traces_state = "
        "_results_row_counts_are_the_numbers_its_traces_state_unbound(root)\n"
    ) in source
    assert "a results row reports a count its own trace does not record: " in source

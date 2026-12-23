"""Tests for the arm that holds a results row to the run its columns describe."""

from __future__ import annotations

import csv
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_summary_row_is_one_run_its_columns_describe_unbound"

COLUMNS = [
    "scenario", "batch", "n_requests", "ttft_p50_ms", "ttft_p99_ms",
    "itl_p50_ms", "itl_p99_ms", "tpot_p50_ms", "e2e_p50_ms", "e2e_p99_ms",
]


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


def _row(**overrides) -> dict:
    row = {
        "scenario": "S1", "batch": 8, "n_requests": 8,
        "ttft_p50_ms": 100.0, "ttft_p99_ms": 120.0,
        "itl_p50_ms": 60.0, "itl_p99_ms": 70.0,
        "tpot_p50_ms": 60.0, "e2e_p50_ms": 2300.0, "e2e_p99_ms": 2400.0,
    }
    row.update(overrides)
    return row


def _table(tmp_path: Path, rows: list[dict] | None = None,
           name: str = "summary.csv") -> Path:
    out = tmp_path / "benchmarks" / "results"
    out.mkdir(parents=True, exist_ok=True)
    with (out / name).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for row in rows if rows is not None else [_row()]:
            writer.writerow(row)
    return tmp_path


def test_a_row_describing_one_run_is_silent(arm, tmp_path):
    assert arm(_table(tmp_path)) == []


def test_a_ttft_p99_below_its_p50_breaks(arm, tmp_path):
    assert len(arm(_table(tmp_path, [_row(ttft_p99_ms=90.0)]))) == 1


def test_an_itl_p99_below_its_p50_breaks(arm, tmp_path):
    assert len(arm(_table(tmp_path, [_row(itl_p99_ms=55.0)]))) == 1


def test_an_e2e_p99_below_its_p50_breaks(arm, tmp_path):
    assert len(arm(_table(tmp_path, [_row(e2e_p99_ms=2200.0)]))) == 1


def test_a_percentile_equal_to_its_p50_is_silent(arm, tmp_path):
    assert arm(_table(tmp_path, [_row(ttft_p99_ms=100.0)])) == []


def test_a_per_token_latency_above_the_request_latency_breaks(arm, tmp_path):
    assert len(arm(_table(tmp_path, [_row(tpot_p50_ms=2400.0)]))) == 1


def test_a_per_token_latency_equal_to_the_request_latency_is_silent(arm, tmp_path):
    assert arm(_table(tmp_path, [_row(tpot_p50_ms=2300.0, e2e_p50_ms=2300.0)])) == []


def test_a_request_count_below_its_batch_breaks(arm, tmp_path):
    assert len(arm(_table(tmp_path, [_row(n_requests=1)]))) == 1


def test_the_break_names_the_row(arm, tmp_path):
    message = arm(_table(tmp_path, [_row(batch=32, n_requests=8)]))[0]
    assert "S1 B32" in message


def test_the_break_names_the_columns_it_paired(arm, tmp_path):
    message = arm(_table(tmp_path, [_row(itl_p99_ms=55.0)]))[0]
    assert "itl_p99_ms" in message and "itl_p50_ms" in message


def test_an_empty_cell_is_skipped(arm, tmp_path):
    assert arm(_table(tmp_path, [_row(itl_p50_ms="", itl_p99_ms="")])) == []


def test_a_cell_that_is_not_a_number_is_skipped(arm, tmp_path):
    assert arm(_table(tmp_path, [_row(ttft_p50_ms="", ttft_p99_ms="slow")])) == []


def test_a_header_without_rows_is_silent(arm, tmp_path):
    assert arm(_table(tmp_path, [])) == []


def test_only_the_row_that_breaks_is_reported(arm, tmp_path):
    rows = [_row(), _row(scenario="S9", n_requests=4, batch=8), _row()]
    assert len(arm(_table(tmp_path, rows))) == 1


def test_a_missing_table_is_silent(arm, tmp_path):
    (tmp_path / "benchmarks" / "results").mkdir(parents=True, exist_ok=True)
    assert arm(tmp_path) == []


def test_another_directory_is_not_read(arm, tmp_path):
    _table(tmp_path)
    other = tmp_path / "benchmarks" / "results" / "figs"
    other.mkdir(parents=True, exist_ok=True)
    (other / "summary.csv").write_text("scenario,batch\nS1,8\n", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_archive_agrees_with_itself_and_the_arm_is_wired(arm):
    assert arm(ROOT) == []
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_summary_row_is_one_run_its_columns_describe = "
        "_summary_row_is_one_run_its_columns_describe_unbound(root)\n"
    ) in source
    assert "a summary row does not describe one run: " in source

"""Tests for the arm that holds the results page to its own table."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_results_page_table_is_the_row_it_prints_unbound"

HEADER = ("| 批 | TTFT p50 (ms) | ITL p50 (ms) | TPOT p50 (ms) | 输出 tok/s | "
          "总 tok/s | CPU | KV |")
RULE = "| --- | --- | --- | --- | --- | --- | --- | --- |"
COLUMNS = ["scenario", "threads", "batch", "prompt_len", "output_len",
           "ttft_p50_ms", "itl_p50_ms", "tpot_p50_ms", "out_tok_s",
           "total_tok_s", "cpu_util", "kv_usage_peak"]

B8 = {"scenario": "S2", "threads": 16, "batch": 8, "prompt_len": 128,
      "output_len": 32, "ttft_p50_ms": 2133.365, "itl_p50_ms": 89.57,
      "tpot_p50_ms": 89.9, "out_tok_s": 52.033, "total_tok_s": 260.163,
      "cpu_util": 0.498, "kv_usage_peak": 0.312}
B1 = dict(B8, batch=1, ttft_p50_ms=331.815, itl_p50_ms=71.7, tpot_p50_ms=70.05,
          out_tok_s=12.785, total_tok_s=63.923, cpu_util=0.496, kv_usage_peak=0.039)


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


def _root(tmp_path: Path, page_rows: list[str] | None = None,
          rows: list[dict] | None = None) -> Path:
    results = tmp_path / "benchmarks" / "results"
    results.mkdir(parents=True, exist_ok=True)
    table = rows if rows is not None else [dict(B1), dict(B8)]
    with (results / "summary.csv").open("w", encoding="utf-8", newline="") as handle:
        handle.write(",".join(COLUMNS) + "\n")
        for row in table:
            handle.write(",".join(str(row.get(name, "")) for name in COLUMNS) + "\n")
    body = page_rows if page_rows is not None else [
        "| 1 | 331.81 | 71.7 | 70.05 | 12.79 | 63.92 | 0.5 | 0.04 |",
        "| 8 | 2,133.36 | 89.57 | 89.9 | 52.03 | 260.16 | 0.5 | 0.31 |",
    ]
    page = ["# 结果", "", "## 5. S2 批大小扫描（decode 吞吐）", "", HEADER, RULE]
    page.extend(body)
    (results / "RESULTS.md").write_text("\n".join(page) + "\n", encoding="utf-8")
    return tmp_path


def test_a_page_that_prints_its_rows_is_silent(arm, tmp_path):
    assert arm(_root(tmp_path)) == []


def test_a_throughput_from_another_batch_breaks(arm, tmp_path):
    rows = ["| 1 | 331.81 | 71.7 | 70.05 | 52.03 | 63.92 | 0.5 | 0.04 |"]
    assert len(arm(_root(tmp_path, page_rows=rows))) == 1


def test_a_latency_that_drifted_breaks(arm, tmp_path):
    rows = ["| 1 | 400.0 | 71.7 | 70.05 | 12.79 | 63.92 | 0.5 | 0.04 |"]
    assert len(arm(_root(tmp_path, page_rows=rows))) == 1


def test_thousands_separators_are_read_as_digits(arm, tmp_path):
    rows = ["| 8 | 2133.36 | 89.57 | 89.9 | 52.03 | 260.16 | 0.5 | 0.31 |"]
    assert arm(_root(tmp_path, page_rows=rows)) == []


def test_the_last_printed_digit_is_not_a_break(arm, tmp_path):
    rows = ["| 8 | 2133.37 | 89.57 | 89.9 | 52.03 | 260.16 | 0.5 | 0.31 |"]
    assert arm(_root(tmp_path, page_rows=rows)) == []


def test_a_drift_wider_than_the_printed_digit_breaks(arm, tmp_path):
    rows = ["| 8 | 2133.4 | 89.57 | 89.9 | 52.03 | 260.16 | 0.5 | 0.31 |"]
    assert len(arm(_root(tmp_path, page_rows=rows))) == 1


def test_cpu_use_is_read_at_its_printed_precision(arm, tmp_path):
    rows = ["| 8 | 2,133.36 | 89.57 | 89.9 | 52.03 | 260.16 | 0.47 | 0.31 |"]
    assert len(arm(_root(tmp_path, page_rows=rows))) == 1


def test_cache_occupancy_is_read_at_its_printed_precision(arm, tmp_path):
    rows = ["| 8 | 2,133.36 | 89.57 | 89.9 | 52.03 | 260.16 | 0.5 | 0.99 |"]
    assert len(arm(_root(tmp_path, page_rows=rows))) == 1


def test_the_break_names_the_batch(arm, tmp_path):
    rows = ["| 1 | 331.81 | 71.7 | 70.05 | 52.03 | 63.92 | 0.5 | 0.04 |"]
    assert "B=1" in arm(_root(tmp_path, page_rows=rows))[0]


def test_the_break_names_the_printed_cell(arm, tmp_path):
    rows = ["| 1 | 331.81 | 71.7 | 70.05 | 52.03 | 63.92 | 0.5 | 0.04 |"]
    assert "52.03" in arm(_root(tmp_path, page_rows=rows))[0]


def test_the_break_names_the_archived_value(arm, tmp_path):
    rows = ["| 1 | 331.81 | 71.7 | 70.05 | 52.03 | 63.92 | 0.5 | 0.04 |"]
    assert "12.785" in arm(_root(tmp_path, page_rows=rows))[0]


def test_a_batch_the_archive_does_not_hold_is_skipped(arm, tmp_path):
    rows = ["| 32 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |"]
    assert arm(_root(tmp_path, page_rows=rows)) == []


def test_a_cell_that_is_not_a_number_is_skipped(arm, tmp_path):
    rows = ["| 1 | n/a | 71.7 | 70.05 | 12.79 | 63.92 | 0.5 | 0.04 |"]
    assert arm(_root(tmp_path, page_rows=rows)) == []


def test_a_column_the_page_does_not_print_is_skipped(arm, tmp_path):
    assert arm(_root(tmp_path)) == []


def test_a_page_without_the_table_is_silent(arm, tmp_path):
    root = _root(tmp_path)
    (root / "benchmarks" / "results" / "RESULTS.md").write_text(
        "# 结果\n\n没有表。\n", encoding="utf-8")
    assert arm(root) == []


def test_a_page_without_the_table_beside_it_is_silent(arm, tmp_path):
    root = _root(tmp_path)
    (root / "benchmarks" / "results" / "summary.csv").unlink()
    assert arm(root) == []


def test_the_page_prints_its_own_rows_and_the_arm_is_wired(arm):
    assert arm(ROOT) == []
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_results_page_table_is_the_row_it_prints = "
        "_results_page_table_is_the_row_it_prints_unbound(root)\n"
    ) in source
    assert "a results page prints a number its own table does not hold: " in source

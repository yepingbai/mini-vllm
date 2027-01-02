"""Tests for the arm that a published thread-scan row averages its traces.

``RESULTS.md`` publishes one row per (threads, batch) of the S1 scan while the
scan ran two reps per cell.  The arm under test joins every row back to the
archived summaries it stands for: the timing and CPU columns must be the mean of
those traces, and throughput must be the scan's tokens over its seconds.
"""

import importlib.util
import json
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "check_release_state.py"
ARM = "_scan_rows_average_the_traces_they_stand_for_unbound"

PAGE = """# 结果

## 4. 线程数扫描

| 线程 | 批 | TTFT p50 (ms) | ITL p50 (ms) | 输出 tok/s | CPU 利用率 |
|---|---|---|---|---|---|
| 8 | 1 | 376.19 | 62.37 | 13.77 | 0.29 |
| 16 | 1 | 331.07 | 59.38 | 14.68 | 0.50 |

## 5. 下一节

| 线程 | 批 | TTFT p50 (ms) | ITL p50 (ms) | 输出 tok/s | CPU 利用率 |
|---|---|---|---|---|---|
| 8 | 1 | 1.00 | 2.00 | 3.00 | 0.10 |
"""


def _module():
    spec = importlib.util.spec_from_file_location("check_release_state_scan_rows", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def arm(root) -> list[str]:
    return getattr(_module(), ARM)(Path(root))


def _page(root, text=PAGE):
    page = Path(root) / "benchmarks" / "results" / "RESULTS.md"
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(text, encoding="utf-8")
    return page


def _summary(**overrides):
    entry = {
        "type": "summary",
        "scenario": "S1",
        "n_requests": 1,
        "output_len": 32,
        "wall_s": 2.0,
        "ttft_p50_ms": 300.0,
        "itl_p50_ms": 60.0,
        "cpu_util": 0.5,
    }
    entry.update(overrides)
    return entry


def _raw(root, name, summary):
    directory = Path(root) / "benchmarks" / "results" / "raw"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / name).write_text(json.dumps(summary) + "\n", encoding="utf-8")
    return directory


def _scan_page(tmp_path, ttft="301.00", itl="61.00", through="16.00", cpu="0.50"):
    row = "| 16 | 1 | %s | %s | %s | %s |\n" % (ttft, itl, through, cpu)
    return _page(tmp_path, "# 结果\n\n## 4. 线程数扫描\n\n| 线程 | 批 | TTFT p50 (ms) | ITL p50 (ms) | 输出 tok/s | CPU 利用率 |\n|---|---|---|---|---|---|\n" + row)


def _pair(tmp_path):
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _summary(ttft_p50_ms=300.0, itl_p50_ms=60.0, wall_s=2.0))
    _raw(tmp_path, "S1_B1_L128_out32_T16_r1.jsonl", _summary(ttft_p50_ms=302.0, itl_p50_ms=62.0, wall_s=2.0))


def test_an_archive_with_no_page_is_left_alone(tmp_path):
    assert arm(tmp_path) == []


def test_a_page_without_a_scan_section_is_left_alone(tmp_path):
    _page(tmp_path, "# 结果\n\n## 3. 批大小扫描\n\n| 线程 | 批 |\n|---|---|\n")
    _pair(tmp_path)
    assert arm(tmp_path) == []


def test_a_scan_section_without_rows_is_left_alone(tmp_path):
    _page(tmp_path, "# 结果\n\n## 4. 线程数扫描\n\n![线程数扫描](figs/s1_threads.svg)\n")
    _pair(tmp_path)
    assert arm(tmp_path) == []


def test_an_archive_with_no_raw_directory_is_left_alone(tmp_path):
    _page(tmp_path)
    assert arm(tmp_path) == []


def test_one_trace_has_nothing_to_average(tmp_path):
    _scan_page(tmp_path)
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _summary(ttft_p50_ms=0.0, itl_p50_ms=0.0, wall_s=1.0))
    assert arm(tmp_path) == []


def test_a_row_that_averages_its_two_reps_is_left_alone(tmp_path):
    _scan_page(tmp_path)
    _pair(tmp_path)
    assert arm(tmp_path) == []


def test_a_row_that_quotes_the_first_rep_is_named(tmp_path):
    _scan_page(tmp_path, ttft="300.00")
    _pair(tmp_path)
    messages = arm(tmp_path)
    assert len(messages) == 1
    assert "TTFT p50 300.00 ms" in messages[0]
    assert "average TTFT p50 301.00 ms" in messages[0]


def test_a_row_that_quotes_the_second_rep_is_named(tmp_path):
    _scan_page(tmp_path, itl="62.00")
    _pair(tmp_path)
    messages = arm(tmp_path)
    assert len(messages) == 1
    assert "ITL p50 62.00 ms" in messages[0]


def test_throughput_is_tokens_over_seconds_not_the_mean_of_rates(tmp_path):
    _scan_page(tmp_path, ttft="300.00", itl="60.00", through="10.67")
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _summary(wall_s=2.0))
    _raw(tmp_path, "S1_B1_L128_out32_T16_r1.jsonl", _summary(wall_s=4.0))
    assert arm(tmp_path) == []


def test_a_page_that_averages_the_per_trace_rates_is_named(tmp_path):
    _scan_page(tmp_path, ttft="300.00", itl="60.00", through="12.00")
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _summary(wall_s=2.0))
    _raw(tmp_path, "S1_B1_L128_out32_T16_r1.jsonl", _summary(wall_s=4.0))
    messages = arm(tmp_path)
    assert len(messages) == 1
    assert "12.00 tok/s" in messages[0]
    assert "average 10.67 tok/s" in messages[0]


def test_the_cpu_column_is_the_mean_of_the_reps(tmp_path):
    _scan_page(tmp_path, cpu="0.20")
    _pair(tmp_path)
    messages = arm(tmp_path)
    assert len(messages) == 1
    assert "CPU 0.20" in messages[0]
    assert "average CPU 0.50" in messages[0]


def test_a_row_inside_display_rounding_is_left_alone(tmp_path):
    _scan_page(tmp_path, ttft="300.99")
    _pair(tmp_path)
    assert arm(tmp_path) == []


def test_a_row_outside_display_rounding_is_named(tmp_path):
    _scan_page(tmp_path, ttft="302.00")
    _pair(tmp_path)
    assert len(arm(tmp_path)) == 1


def test_each_cell_is_compared_to_its_own_traces(tmp_path):
    _page(
        tmp_path,
        "# 结果\n\n## 4. 线程数扫描\n\n| 线程 | 批 | TTFT p50 (ms) | ITL p50 (ms) | 输出 tok/s | CPU 利用率 |\n"
        "|---|---|---|---|---|---|\n"
        "| 8 | 1 | 301.00 | 61.00 | 16.00 | 0.50 |\n"
        "| 16 | 1 | 101.00 | 21.00 | 16.00 | 0.50 |\n",
    )
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _summary(ttft_p50_ms=300.0, itl_p50_ms=60.0))
    _raw(tmp_path, "S1_B1_L128_out32_T16_r1.jsonl", _summary(ttft_p50_ms=302.0, itl_p50_ms=62.0))
    _raw(tmp_path, "S1_B1_L128_out32_T8_r0.jsonl", _summary(ttft_p50_ms=100.0, itl_p50_ms=20.0))
    _raw(tmp_path, "S1_B1_L128_out32_T8_r1.jsonl", _summary(ttft_p50_ms=102.0, itl_p50_ms=22.0))
    messages = arm(tmp_path)
    assert len(messages) == 4
    assert sum("at 8 threads" in message for message in messages) == 2
    assert sum("at 16 threads" in message for message in messages) == 2


def test_a_row_without_archived_traces_is_left_alone(tmp_path):
    _scan_page(tmp_path)
    _raw(tmp_path, "S1_B8_L128_out32_T16_r0.jsonl", _summary())
    _raw(tmp_path, "S1_B8_L128_out32_T16_r1.jsonl", _summary())
    assert arm(tmp_path) == []


def test_a_trace_without_a_summary_record_is_skipped(tmp_path):
    _scan_page(tmp_path)
    directory = _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _summary(ttft_p50_ms=300.0))
    (directory / "S1_B1_L128_out32_T16_r1.jsonl").write_text('{"type": "request"}\n', encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unparsable_line_does_not_stop_the_file(tmp_path):
    _scan_page(tmp_path)
    directory = _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _summary(ttft_p50_ms=300.0, itl_p50_ms=60.0))
    (directory / "S1_B1_L128_out32_T16_r1.jsonl").write_text(
        "{not json\n" + json.dumps(_summary(ttft_p50_ms=302.0, itl_p50_ms=62.0)) + "\n",
        encoding="utf-8",
    )
    assert arm(tmp_path) == []


def test_traces_of_another_scan_are_ignored(tmp_path):
    _scan_page(tmp_path)
    _raw(tmp_path, "S2_B1_L128_out32_T16_r0.jsonl", _summary(ttft_p50_ms=0.0))
    _raw(tmp_path, "S2_B1_L128_out32_T16_r1.jsonl", _summary(ttft_p50_ms=0.0))
    _pair(tmp_path)
    assert arm(tmp_path) == []


def test_throughput_counts_every_request_of_every_rep(tmp_path):
    _scan_page(tmp_path, ttft="300.00", itl="60.00", through="24.00")
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _summary(n_requests=1, wall_s=2.0))
    _raw(tmp_path, "S1_B1_L128_out32_T16_r1.jsonl", _summary(n_requests=2, wall_s=2.0))
    assert arm(tmp_path) == []


def test_a_trace_with_no_seconds_is_skipped(tmp_path):
    _scan_page(tmp_path)
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _summary(wall_s=0.0))
    _raw(tmp_path, "S1_B1_L128_out32_T16_r1.jsonl", _summary(wall_s=0.0))
    assert arm(tmp_path) == []


def test_the_checked_in_page_averages_its_traces(tmp_path):
    assert arm(MODULE_PATH.parents[1]) == []


def test_the_check_is_wired_into_the_problem_list(tmp_path):
    text = MODULE_PATH.read_text(encoding="utf-8")
    wiring = (
        "    bad_scan_rows_average_their_traces = "
        "_scan_rows_average_the_traces_they_stand_for_unbound(root)"
    )
    assert text.count(wiring) == 1
    message = (
        "        (not bad_scan_rows_average_their_traces,\n"
        '         "a published thread-scan row is not the average of the traces it stands for: "\n'
        "         + \"; \".join(bad_scan_rows_average_their_traces)),"
    )
    assert text.count(message) == 1

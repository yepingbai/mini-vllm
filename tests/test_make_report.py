"""Unit tests for ``benchmarks/make_report.py``.

No model, no torch, no network: every test builds tiny synthetic result sets.
"""

from __future__ import annotations

import csv
import json
import os
import re

import pytest

from benchmarks import make_report as mr


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def row(**overrides) -> dict:
    """A complete summary row with plausible defaults."""
    base = {
        "scenario": "S2",
        "status": "ok",
        "dtype": "float32",
        "threads": 16,
        "batch": 1,
        "prompt_len": 128,
        "output_len": 32,
        "ttft_p50_ms": 100.0,
        "ttft_p90_ms": 110.0,
        "ttft_p99_ms": 120.0,
        "itl_p50_ms": 250.0,
        "itl_p90_ms": 260.0,
        "itl_p99_ms": 270.0,
        "tpot_p50_ms": 240.0,
        "e2e_p50_ms": 8000.0,
        "e2e_p99_ms": 8500.0,
        "out_tok_s": 4.0,
        "total_tok_s": 20.0,
        "req_s": 0.125,
        "cpu_util": 12.5,
        "peak_rss_mb": 3000.0,
        "kv_usage_peak": 0.05,
        "preemptions": 0,
    }
    base.update(overrides)
    return base


ENV = {
    "timestamp": "2026-01-01T00:00:00Z",
    "git_commit": "deadbeef",
    "cpu_model": "AMD EPYC TEST",
    "cpus": {"physical": 16, "logical": 32},
    "torch": "2.15.0+cpu",
    "transformers": "5.17.0",
    "python": "3.11.6",
    "kernel": "6.6.0",
    "threads": {"torch": 16, "interop": 1, "OMP_NUM_THREADS": "16"},
    "model": {
        "path": "/models/tiny",
        "params_est": 600_000_000,
        "num_hidden_layers": 28,
        "num_attention_heads": 16,
        "num_key_value_heads": 8,
        "hidden_size": 1024,
    },
}

HW = {"memcpy_gbs": 20.0, "read_gbs": 15.0, "matmul_gflops_fp32": 100.0, "matmul_gflops_bf16": 200.0}


# --------------------------------------------------------------------------- #
# Numeric helpers
# --------------------------------------------------------------------------- #


def test_nice_ticks_cover_range_and_are_monotonic():
    ticks = mr._nice_ticks(0.0, 100.0, 5)
    assert ticks == sorted(ticks)
    assert len(ticks) >= 3
    assert ticks[0] >= -1e-9
    assert ticks[-1] >= 50.0  # spans a good part of the range


def test_nice_ticks_survives_degenerate_range():
    ticks = mr._nice_ticks(5.0, 5.0, 4)
    assert len(ticks) >= 1


@pytest.mark.parametrize(
    "value,expected",
    [(0, "0"), (1000, "1k"), (2500, "2.5k"), (5, "5"), (0.5, "0.5")],
)
def test_fmt_tick(value, expected):
    assert mr._fmt_tick(value) == expected


def test_esc_escapes_markup():
    assert mr._esc("<b>&\"") == "&lt;b&gt;&amp;&quot;"


# --------------------------------------------------------------------------- #
# Charts
# --------------------------------------------------------------------------- #


def test_line_chart_emits_svg_with_every_point():
    svg = mr.line_chart(
        [{"name": "a", "points": [(1, 10.0), (2, 20.0), (4, 40.0)]}],
        xlabel="x",
        ylabel="y",
        title="T",
    )
    assert svg.startswith("<svg")
    assert svg.endswith("</svg>")
    assert svg.count("<circle") == 3
    assert ">T<" in svg


def test_line_chart_multiple_series_get_distinct_colors():
    svg = mr.line_chart(
        [
            {"name": "one", "points": [(1, 1.0), (2, 2.0)]},
            {"name": "two", "points": [(1, 3.0), (2, 4.0)]},
        ]
    )
    colors = set(re.findall(r'stroke="(#[0-9a-f]{6})" stroke-width="2.2"', svg))
    assert len(colors) == 2


def test_line_chart_skips_none_points():
    svg = mr.line_chart([{"name": "a", "points": [(1, 1.0), (2, None), (3, 3.0)]}])
    assert svg.count("<circle") == 2


def test_line_chart_empty_input_is_still_valid_svg():
    svg = mr.line_chart([])
    assert svg.startswith("<svg") and svg.endswith("</svg>")


def test_line_chart_single_point_does_not_divide_by_zero():
    svg = mr.line_chart([{"name": "a", "points": [(5, 7.0)]}])
    assert svg.count("<circle") == 1


def test_bar_chart_labels_and_values():
    svg = mr.bar_chart(["甲", "乙"], [3.0, 7.0], title="bars", ylabel="v")
    assert svg.count("<rect") == 3  # background + 2 bars
    assert "甲" in svg and "乙" in svg
    assert ">3<" in svg and ">7<" in svg


def test_bar_chart_tolerates_all_none():
    assert mr.bar_chart(["a"], [None]).startswith("<svg")


def test_bar_rows_chart_wraps_pairs():
    svg = mr.bar_rows_chart([("a", 1.0), ("b", 2.0)])
    assert svg.count("fill=") >= 2


# --------------------------------------------------------------------------- #
# Roofline
# --------------------------------------------------------------------------- #


def test_roofline_decode_ceiling_is_bandwidth_over_weights():
    bounds = mr.roofline_bounds(HW, 600_000_000, dtype="float32", kv_bytes_per_token=0)
    assert bounds["weight_bytes"] == 2_400_000_000
    assert bounds["decode_tok_s"] == pytest.approx(15.0e9 / 2.4e9, rel=1e-6)


def test_roofline_counts_kv_bytes_per_step():
    base = mr.roofline_bounds(HW, 600_000_000, kv_bytes_per_token=0, batch=1)
    with_kv = mr.roofline_bounds(HW, 600_000_000, kv_bytes_per_token=229_376, context_len=128, batch=8)
    assert with_kv["decode_bytes_per_step"] > base["decode_bytes_per_step"]
    # batching multiplies the KV term but not the weight term -> more tok/s overall
    assert with_kv["decode_tok_s"] > base["decode_tok_s"]


def test_roofline_prefill_is_compute_bound():
    bounds = mr.roofline_bounds(HW, 600_000_000)
    assert bounds["prefill_tok_s"] == pytest.approx(100.0e9 / 1.2e9, rel=1e-6)


def test_roofline_without_hw_returns_none_ceilings():
    bounds = mr.roofline_bounds({}, 600_000_000)
    assert bounds["decode_tok_s"] is None
    assert bounds["prefill_tok_s"] is None


def test_roofline_bf16_halves_weight_bytes():
    fp32 = mr.roofline_bounds(HW, 600_000_000, dtype="float32")
    bf16 = mr.roofline_bounds(HW, 600_000_000, dtype="bfloat16")
    assert bf16["weight_bytes"] == fp32["weight_bytes"] // 2


def test_utilization_guards_none():
    assert mr.utilization(2.0, 4.0) == 0.5
    assert mr.utilization(None, 4.0) is None
    assert mr.utilization(2.0, None) is None
    assert mr.utilization(2.0, 0.0) is None


# --------------------------------------------------------------------------- #
# Loading
# --------------------------------------------------------------------------- #


def test_load_summary_coerces_numbers(tmp_path):
    path = tmp_path / "summary.csv"
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(row().keys()))
        writer.writeheader()
        writer.writerow(row())
    rows = mr.load_summary(path)
    assert len(rows) == 1
    assert rows[0]["batch"] == 1 and isinstance(rows[0]["batch"], int)
    assert isinstance(rows[0]["ttft_p50_ms"], float)
    assert rows[0]["scenario"] == "S2"


def test_load_summary_missing_file_is_empty(tmp_path):
    assert mr.load_summary(tmp_path / "nope.csv") == []


def test_load_summary_blank_cell_becomes_none(tmp_path):
    path = tmp_path / "summary.csv"
    path.write_text("scenario,batch,out_tok_s\nS2,1,\n")
    assert mr.load_summary(path)[0]["out_tok_s"] is None


# --------------------------------------------------------------------------- #
# Non-finite refusal (fail closed)
# --------------------------------------------------------------------------- #

#: Every spelling ``float()`` accepts for a non-finite number, plus an
#: overflowing literal -- ``float("1e400")`` is ``inf`` without raising.
NON_FINITE_LITERALS = ["nan", "NaN", "-nan", "inf", "Infinity", "-inf", "1e400"]


@pytest.mark.parametrize("literal", NON_FINITE_LITERALS)
def test_coerce_rejects_non_finite(literal):
    with pytest.raises(ValueError, match="non-finite"):
        mr._coerce("out_tok_s", literal)


def test_coerce_keeps_finite_numbers_and_plain_strings():
    # Regression guard: the refusal must not swallow ordinary cells.  A string
    # that merely *contains* "nan"/"inf" is not a number and must survive.
    assert mr._coerce("batch", "8") == 8
    assert mr._coerce("out_tok_s", "42.25") == 42.25
    assert mr._coerce("out_tok_s", "") is None
    assert mr._coerce("status", "failed: nan divergence") == "failed: nan divergence"
    assert mr._coerce("scenario", "S2") == "S2"
    # The refusal is deliberately *column-blind*: a whole cell of "nan"/"inf"
    # is refused even in a text column.  None of the six text columns of the
    # 26-field contract (scenario/tier/model/dtype/device/status) ever holds a
    # bare non-finite literal, and staying column-blind keeps this choke point
    # free of a second copy of the schema.
    with pytest.raises(ValueError, match="non-finite"):
        mr._coerce("scenario", "nan")


def test_load_summary_rejects_non_finite_cell(tmp_path):
    path = tmp_path / "summary.csv"
    path.write_text("scenario,batch,out_tok_s\nS2,1,nan\n")
    with pytest.raises(ValueError, match="out_tok_s: non-finite"):
        mr.load_summary(path)


def test_main_refuses_non_finite_and_writes_nothing(tmp_path, capsys):
    """The whole point: a refused run must produce zero artifacts.

    ``build_figures`` writes before ``render_report`` in ``main``, so a refusal
    that happened any later would already have clobbered ``figs/``.
    """
    with (tmp_path / "summary.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(row().keys()))
        writer.writeheader()
        writer.writerow(row(scenario="S2", out_tok_s="nan"))
    (tmp_path / "hw.json").write_text(json.dumps(HW))
    (tmp_path / "env.json").write_text(json.dumps(ENV))

    with pytest.raises(SystemExit) as excinfo:
        mr.main(["--results", str(tmp_path)])
    message = str(excinfo.value)
    assert "refusing to build" in message
    assert "non-finite" in message and "nan" in message
    assert not (tmp_path / "RESULTS.md").exists()
    assert not (tmp_path / "figs").exists()
    assert capsys.readouterr().out == ""


def test_main_refusal_leaves_previous_artifacts_untouched(tmp_path):
    """A stale RESULTS.md/figs from the last good run must survive byte-identical."""
    with (tmp_path / "summary.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(row().keys()))
        writer.writeheader()
        writer.writerow(row(scenario="S2"))
    (tmp_path / "hw.json").write_text(json.dumps(HW))
    (tmp_path / "env.json").write_text(json.dumps(ENV))
    assert mr.main(["--results", str(tmp_path)]) == 0
    stale_md = (tmp_path / "RESULTS.md").read_bytes()
    stale_figs = {p.name: p.read_bytes() for p in (tmp_path / "figs").glob("*")}

    # Now the same tree receives a poisoned row.
    with (tmp_path / "summary.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(row().keys()))
        writer.writeheader()
        writer.writerow(row(scenario="S2", out_tok_s="-inf"))
    with pytest.raises(SystemExit):
        mr.main(["--results", str(tmp_path)])

    assert (tmp_path / "RESULTS.md").read_bytes() == stale_md
    assert {p.name: p.read_bytes() for p in (tmp_path / "figs").glob("*")} == stale_figs


def test_load_hw_and_env_roundtrip(tmp_path):
    (tmp_path / "hw.json").write_text(json.dumps(HW))
    (tmp_path / "env.json").write_text(json.dumps(ENV))
    assert mr.load_hw(tmp_path / "hw.json")["read_gbs"] == 15.0
    assert mr.load_env(tmp_path / "env.json")["cpus"]["logical"] == 32
    assert mr.load_hw(tmp_path / "missing.json") == {}


def test_load_raw_dir_collects_steps_and_skips_garbage(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "a.jsonl").write_text(
        "\n".join(
            [
                json.dumps({"type": "params", "batch": 1}),
                json.dumps({"type": "steps", "steps": [{"step_ms": 1.0, "is_prefill": True}]}),
                "{not json",
            ]
        )
    )
    (raw / "b.jsonl").write_text(
        json.dumps({"type": "steps", "steps": [{"step_ms": 2.0, "is_prefill": False}]})
    )
    steps = mr.load_raw_dir(raw)
    assert len(steps) == 2
    assert {s["step_ms"] for s in steps} == {1.0, 2.0}


def test_load_raw_dir_missing_is_empty(tmp_path):
    assert mr.load_raw_dir(tmp_path / "nope") == []


# --------------------------------------------------------------------------- #
# Report rendering
# --------------------------------------------------------------------------- #


def test_render_report_contains_headings_and_environment():
    report = mr.render_report([row()], hw=HW, env=ENV)
    assert report.startswith("# mini-vllm CPU 压测结果")
    assert "## 1. 结论摘要" in report
    assert "## 2. 环境与复现" in report
    assert "AMD EPYC TEST" in report
    assert "deadbeef" in report


def test_render_report_with_no_rows_does_not_crash():
    report = mr.render_report([], hw={}, env={})
    assert "## 1. 结论摘要" in report
    assert "暂无" in report or "未采集" in report


def test_render_report_reports_peak_throughput_and_roofline():
    rows = [
        row(scenario="S2", batch=1, out_tok_s=4.0),
        row(scenario="S2", batch=8, out_tok_s=3.3),
        row(scenario="S2", batch=16, out_tok_s=3.0),
    ]
    report = mr.render_report(rows, hw=HW, env=ENV)
    assert "decode 吞吐上限（实测）" in report
    assert "单流实测 vs roofline" in report
    # 15 GB/s / 2.4 GB = 6.25 tok/s
    assert "6.25" in report or "6.2" in report
    assert "批量吞吐 vs 同工况上界" in report

    # The divisor printed beside the ceiling must be the divisor that produced
    # it: `÷ A GB 每步读取 = B GB 权重 + C GB KV`.  Both sites used to quote B
    # alone, so a reader who divided the printed bandwidth by the printed 2.38
    # got 28.6 tok/s while the same line published 28.1 -- a self-contradiction
    # no assertion covered (shipped fixed in 175602, guarded here).  Each of the
    # three is printed at 2 dp, so the largest honest residual is 3 * 0.005.
    bullet = next(l for l in report.splitlines() if "单流实测 vs roofline" in l)
    parts = re.search(
        r"÷ ([\d.]+) GB 每步读取 = ([\d.]+) GB 权重 \+ ([\d.]+) GB KV", bullet
    )
    assert parts, bullet
    divisor, weights, kv = (float(group) for group in parts.groups())
    assert abs(divisor - (weights + kv)) <= 0.015, bullet


def test_render_report_uses_head_dim_from_env_for_kv_size():
    """head_dim is not always hidden/heads (Qwen3 uses 128 with hidden 1024)."""
    env = json.loads(json.dumps(ENV))
    env["model"]["head_dim"] = 128
    with_head_dim = mr.render_report([row()], hw=HW, env=env)
    without = mr.render_report([row()], hw=HW, env=json.loads(json.dumps(ENV)))
    assert "224 KB" in with_head_dim  # 2*28*8*128*4 bytes
    assert "112 KB" in without       # falls back to hidden/heads = 64



def test_headline_itl_is_the_minimum_batch1_row():
    """The 最快 bullet must be the extreme of the rows it names, not row 0.

    ``summary.csv`` order is an accident of which scenarios ran, so publishing
    ``best_itl[0]`` overstated the headline on the same page whose R1 detail
    derives ``min(itls)``.  Two assertions: the printed number is the minimum
    (slow row first, the case the old selector could not pass) and the bullet is
    invariant under row order.
    """
    slow = row(scenario="S2", batch=1, itl_p50_ms=71.7)
    fast = row(scenario="S3", batch=1, itl_p50_ms=56.365)
    report = mr.render_report([slow, fast], hw=HW, env=ENV)
    bullet = next(l for l in report.splitlines() if "单流 ITL p50" in l)
    assert "56.37" in bullet, bullet
    assert "71.70" not in bullet, bullet

    reversed_report = mr.render_report([fast, slow], hw=HW, env=ENV)
    reversed_bullet = next(l for l in reversed_report.splitlines() if "单流 ITL p50" in l)
    assert reversed_bullet == bullet

    # And it must agree with the R1 derivation on the same page.
    findings = mr.measured_findings([slow, fast], hw=HW, env=ENV)
    assert "56 ms" in findings["R1"], findings["R1"]

    # ...and a reader must be able to recompute it from a cell on the page.
    # The bullet is the number the page leads with, but until now the scenario
    # table that produced it (S3) printed no ITL column, so the nearest checked
    # value was a different scenario's 59.38 ms -- 5.1% away, and nothing failed.
    # Pin the table cell equal to the headline.
    section = report.split("S3 输入长度扫描", 1)[1].split("\n## ", 1)[0]
    lines = section.splitlines()
    header = next(i for i, l in enumerate(lines) if l.startswith("| L_in |"))
    cols = [c.strip() for c in lines[header].strip("|").split("|")]
    assert "ITL p50 (ms)" in cols, lines[header]
    itl_col, len_col = cols.index("ITL p50 (ms)"), cols.index("L_in")
    published = None
    for line in lines[header + 2:]:
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if cells[len_col] == str(fast["prompt_len"]):
            published = float(cells[itl_col].replace(",", ""))
            break
    assert published is not None, "no S3 row for L_in=%s" % fast["prompt_len"]
    headline = float(re.search(r"`([\d,.]+) ms`", bullet).group(1).replace(",", ""))
    assert abs(published - headline) <= 0.01, (published, headline, bullet)

    # A cell alone is not enough: without naming the row, the same number is
    # printed by three S3 rows of different L_in and the reader still cannot
    # tell which one 最快 refers to.
    assert "S3 / L=128 / 16 线程" in bullet, bullet


def test_render_report_includes_scenario_tables():
    rows = [
        row(scenario="S1", threads=8, batch=1, out_tok_s=2.0),
        row(scenario="S1", threads=16, batch=1, out_tok_s=4.0),
        row(scenario="S2", batch=1, out_tok_s=4.0),
        row(scenario="S3", prompt_len=128, ttft_p50_ms=90.0, total_tok_s=100.0),
        row(scenario="S3", prompt_len=2048, ttft_p50_ms=9000.0, total_tok_s=200.0),
    ]
    report = mr.render_report(rows, hw=HW, env=ENV)
    assert "S1 线程数扫描" in report
    assert "S2 批大小扫描" in report
    assert "S3 输入长度扫描" in report
    assert "最优线程数 **16**" in report
    assert "![线程数扫描](figs/s1_threads.svg)" in report


def test_render_report_omits_missing_scenarios():
    report = mr.render_report([row(scenario="S2")], hw=HW, env=ENV)
    assert "S1 线程数扫描" not in report
    assert "S8 容量上限" not in report


def test_render_report_computes_l2_l1_ratio():
    rows = [
        row(scenario="S2", batch=8, out_tok_s=4.0),
        row(scenario="S9", batch=8, out_tok_s=3.0),
    ]
    report = mr.render_report(rows, hw=HW, env=ENV)
    assert "L2/L1 吞吐比 = `0.75`" in report


def test_render_report_phase_breakdown_from_steps():
    steps = [
        {"schedule_ms": 1.0, "forward_ms": 9.0, "postprocess_ms": 0.0, "step_ms": 10.0, "is_prefill": True},
        {"schedule_ms": 0.5, "forward_ms": 4.5, "postprocess_ms": 0.0, "step_ms": 5.0, "is_prefill": False},
        {"schedule_ms": 0.5, "forward_ms": 4.5, "postprocess_ms": 0.0, "step_ms": 5.0, "is_prefill": False},
    ]
    report = mr.render_report([row()], hw=HW, env=ENV, steps=steps)
    assert "分层耗时（S10" in report
    # The label must say which runs feed the table: make_report pools every
    # {"type":"steps"} record in raw/, not just S2 as BENCHMARK.md's S10 row says.
    assert "数据来自 raw/ 全部 run 的 steps" in report
    assert "90.0%" in report  # forward dominates both paths
    # The header must name the cells the loop writes: shares first, then the
    # accumulated milliseconds, with the step counts in the label.  Pinning the
    # header here is the point -- the previous header said 步数/占比 over
    # percentage/millisecond cells and nothing caught it.
    assert "| 阶段 | prefill 占比 | decode 占比 | prefill 耗时 | decode 耗时 |" in report
    assert "| **合计（1 / 2 步）** | 100.0% | 100.0% | 10 ms | 10 ms |" in report


def test_render_report_no_phase_section_without_steps():
    report = mr.render_report([row()], hw=HW, env=ENV, steps=[])
    assert "分层耗时（S10" not in report


def test_render_report_slo_section_reports_no_compliant_config():
    rows = [row(scenario="S2", itl_p99_ms=900.0)]
    report = mr.render_report(rows, hw=HW, env=ENV, itl_slo_ms=50.0)
    assert "SLO 视角" in report
    assert "没有任何配置" in report


def test_render_report_slo_section_picks_best_compliant():
    rows = [
        row(scenario="S2", batch=1, itl_p99_ms=30.0, out_tok_s=4.0),
        row(scenario="S2", batch=4, itl_p99_ms=40.0, out_tok_s=3.5),
        row(scenario="S2", batch=16, itl_p99_ms=300.0, out_tok_s=3.0),
    ]
    report = mr.render_report(rows, hw=HW, env=ENV, itl_slo_ms=50.0)
    assert "达标配置数：2 / 3" in report
    assert "B=1" in report


def test_render_report_skips_failed_rows_when_picking_peak():
    rows = [
        row(scenario="S2", batch=32, out_tok_s=None, status="oom"),
        row(scenario="S2", batch=8, out_tok_s=3.5),
    ]
    report = mr.render_report(rows, hw=HW, env=ENV)
    assert "`3.5 tok/s`" in report


def test_cell_formats_numbers_readably():
    assert mr._cell(None) == "—"
    assert mr._cell("x") == "x"
    assert mr._cell(1.5) == "1.5"
    assert mr._cell(2.0) == "2"
    assert mr._cell(12345.0) == "12,345"


def test_table_renders_header_and_dashes():
    text = mr._table([{"threads": 8, "out_tok_s": 2.5}], [("线程", "threads"), ("tok/s", "out_tok_s")])
    assert "| 线程 | tok/s |" in text
    assert "| 8 | 2.5 |" in text


# --------------------------------------------------------------------------- #
# Figures + CLI
# --------------------------------------------------------------------------- #


def test_build_figures_writes_only_available_scenarios(tmp_path):
    rows = [
        row(scenario="S1", threads=8, batch=1),
        row(scenario="S1", threads=16, batch=1),
    ]
    written = mr.build_figures(rows, tmp_path / "figs")
    names = {p.name for p in written}
    assert names == {"s1_threads.svg"}
    for path in written:
        assert path.read_text().startswith("<svg")
    assert not (tmp_path / "figs" / "s2_batch.svg").exists()


def test_build_figures_writes_all_three_when_present(tmp_path):
    rows = [
        row(scenario="S1", threads=16, batch=1),
        row(scenario="S2", batch=1),
        row(scenario="S2", batch=8),
        row(scenario="S3", prompt_len=128),
        row(scenario="S3", prompt_len=2048),
    ]
    written = mr.build_figures(rows, tmp_path / "figs")
    assert {p.name for p in written} == {"s1_threads.svg", "s2_batch.svg", "s3_prompt.svg"}


def test_main_end_to_end(tmp_path, capsys):
    with (tmp_path / "summary.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(row().keys()))
        writer.writeheader()
        writer.writerow(row(scenario="S2"))
        writer.writerow(row(scenario="S2", batch=8, out_tok_s=3.5))
    (tmp_path / "hw.json").write_text(json.dumps(HW))
    (tmp_path / "env.json").write_text(json.dumps(ENV))

    assert mr.main(["--results", str(tmp_path)]) == 0
    report = (tmp_path / "RESULTS.md").read_text()
    assert "# mini-vllm CPU 压测结果" in report
    assert "3.5" in report
    assert (tmp_path / "figs" / "s2_batch.svg").exists()
    assert "wrote" in capsys.readouterr().out


def test_main_without_summary_exits(tmp_path):
    with pytest.raises(SystemExit):
        mr.main(["--results", str(tmp_path)])


def test_report_is_markdown_link_consistent():
    """Every figure referenced in the report must be one build_figures can write."""
    rows = [
        row(scenario="S1", threads=16, batch=1),
        row(scenario="S2", batch=1),
        row(scenario="S3", prompt_len=128),
    ]
    report = mr.render_report(rows, hw=HW, env=ENV)
    referenced = set(re.findall(r"\((figs/[a-z0-9_]+\.svg)\)", report))
    assert referenced <= {"figs/s1_threads.svg", "figs/s2_batch.svg", "figs/s3_prompt.svg"}
    assert referenced  # at least one


def test_report_relative_links_resolve_from_results_dir():
    """The report lands in <results>/, so ../BENCHMARK.md must be reachable from there."""
    report = mr.render_report([row(scenario="S2", batch=1)], hw=HW, env=ENV)
    targets = re.findall(r"\[[^\]]*\]\(([^)#][^)]*)\)", report)
    relative = [t for t in targets if not t.startswith(("http://", "https://", "mailto:", "figs/"))]
    assert relative, "expected at least one non-figure relative link"
    results_dir = os.path.dirname(mr.__file__) + "/results"
    for target in relative:
        resolved = os.path.normpath(os.path.join(results_dir, target))
        assert os.path.exists(resolved), f"{target} does not exist from {results_dir}"


@pytest.mark.parametrize(
    "label,expected",
    [("S1", "S1"), ("S2", "S2"), ("S6on", "S6"), ("S6off", "S6"), (None, ""), ("weird", "weird")],
)
def test_scenario_id_normalizes_labels(label, expected):
    assert mr.scenario_id(label) == expected


def test_by_groups_on_prefix_variants():
    rows = [row(scenario="S6on"), row(scenario="S6off"), row(scenario="S2")]
    assert len(mr._by(rows, "S6")) == 2
    assert len(mr._by(rows, "S2")) == 1
    assert mr._by(rows, "S7") == []


# --------------------------------------------------------------------------- #
# Bottleneck section (12)
# --------------------------------------------------------------------------- #


def test_render_report_mfu_section_uses_measured_throughput():
    rows = [
        row(scenario="S2", batch=1, itl_p50_ms=185.0, out_tok_s=5.4),
        row(scenario="S2", batch=16, itl_p50_ms=363.0, out_tok_s=43.2),
    ]
    report = mr.render_report(rows, hw=HW, env=ENV)
    assert "算力利用率" in report
    # 2 * 0.6e9 * 43.2 tok/s = 51.8 GFLOPS -> 51.8/100 = 51.8 % of the 100 GFLOPS peak
    assert "| S2 | 16 | 43.20 | 52 | 100 | 51.8% |" in report
    # using ITL would have claimed 53 GFLOPS regardless of how many tokens were emitted
    assert "363" not in report.split("算力利用率")[1].split("###")[0].replace("| 43.20 |", "")


def test_render_report_mfu_skipped_without_hw():
    rows = [row(scenario="S2", batch=1, itl_p50_ms=185.0)]
    report = mr.render_report(rows, hw={}, env=ENV)
    assert "算力利用率" not in report


def test_render_report_thread_efficiency_table():
    rows = [
        row(scenario="S1", threads=8, batch=1, out_tok_s=5.47),
        row(scenario="S1", threads=16, batch=1, out_tok_s=5.38),
        row(scenario="S1", threads=32, batch=1, out_tok_s=4.10),
    ]
    report = mr.render_report(rows, hw=HW, env=ENV)
    assert "线程扩展效率" in report
    # 16 threads vs 8: 5.38 / (2 * 5.47) = 0.49
    assert "| 16 | 5.4 | 0.49 |" in report


def test_render_report_always_has_recommendations():
    report = mr.render_report([row()], hw=HW, env=ENV)
    assert "建议清单" in report
    for tag in ("R1", "R2", "R3", "R4", "R5"):
        assert f"| {tag} |" in report
    assert "只测不改" in report


def test_render_report_section_numbers_are_unique():
    steps = [{"step_ms": 1.0, "is_prefill": True, "schedule_ms": 0.1, "forward_ms": 0.9,
              "postprocess_ms": 0.0}]
    report = mr.render_report([row(scenario="S2", itl_p50_ms=100.0)], hw=HW, env=ENV, steps=steps)
    numbers = re.findall(r"^## (\d+)\.", report, flags=re.M)
    assert len(numbers) == len(set(numbers))
    assert numbers == [str(i) for i in range(1, len(numbers) + 1)]


def test_render_report_recommendations_survive_empty_hw():
    report = mr.render_report([row()], hw={}, env={})
    assert "建议清单" in report


# --------------------------------------------------------------------------- #
# Provenance gate: hw.json and env.json are required to publish
# --------------------------------------------------------------------------- #


def _write_rows(path, rows):
    with (path / "summary.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(row().keys()))
        writer.writeheader()
        for item in rows:
            writer.writerow(item)


def _good_tree(tmp_path, *, hw=True, env=True):
    _write_rows(tmp_path, [row(scenario="S2"), row(scenario="S2", batch=8)])
    if hw:
        (tmp_path / "hw.json").write_text(json.dumps(HW))
    if env:
        (tmp_path / "env.json").write_text(json.dumps(ENV))


def test_missing_provenance_lists_each_absent_file(tmp_path):
    assert mr.missing_provenance(tmp_path) == ["hw.json", "env.json"]
    (tmp_path / "hw.json").write_text(json.dumps(HW))
    assert mr.missing_provenance(tmp_path) == ["env.json"]
    (tmp_path / "env.json").write_text(json.dumps(ENV))
    assert mr.missing_provenance(tmp_path) == []


def test_main_refuses_when_hw_json_absent(tmp_path, capsys):
    """Without hw.json the old code exited 0 and claimed the probe never ran."""
    _good_tree(tmp_path, hw=False)

    with pytest.raises(SystemExit) as excinfo:
        mr.main(["--results", str(tmp_path)])
    message = str(excinfo.value)
    assert "refusing to build" in message and "hw.json" in message
    # Refusal must precede build_figures(), not just the RESULTS.md write.
    assert not (tmp_path / "RESULTS.md").exists()
    assert not (tmp_path / "figs").exists()
    assert capsys.readouterr().out == ""


def test_main_refuses_when_env_json_absent(tmp_path, capsys):
    """Without env.json the old code published 0.00 GB weights / 0 KB KV / 0.0% MFU."""
    _good_tree(tmp_path, env=False)

    with pytest.raises(SystemExit) as excinfo:
        mr.main(["--results", str(tmp_path)])
    message = str(excinfo.value)
    assert "refusing to build" in message and "env.json" in message
    assert not (tmp_path / "RESULTS.md").exists()
    assert not (tmp_path / "figs").exists()
    assert capsys.readouterr().out == ""


def test_provenance_refusal_leaves_previous_artifacts_untouched(tmp_path):
    """A truncated run must not be able to rewrite the last good report."""
    _good_tree(tmp_path)
    assert mr.main(["--results", str(tmp_path)]) == 0
    stale_md = (tmp_path / "RESULTS.md").read_bytes()
    stale_figs = {p.name: p.read_bytes() for p in (tmp_path / "figs").glob("*")}

    (tmp_path / "env.json").unlink()
    with pytest.raises(SystemExit):
        mr.main(["--results", str(tmp_path)])

    assert (tmp_path / "RESULTS.md").read_bytes() == stale_md
    assert {p.name: p.read_bytes() for p in (tmp_path / "figs").glob("*")} == stale_figs


def test_loaders_stay_tolerant_so_render_still_works_without_files(tmp_path):
    """The gate lives in main(); the loaders must stay partial-dict friendly."""
    assert mr.load_hw(tmp_path / "absent.json") == {}
    assert mr.load_env(tmp_path / "absent.json") == {}
    assert "建议清单" in mr.render_report([row()], hw={}, env={})


def test_main_publishes_when_both_files_present(tmp_path):
    """The gate must not demand more than the existing happy path provides."""
    _good_tree(tmp_path)
    assert mr.main(["--results", str(tmp_path)]) == 0
    report = (tmp_path / "RESULTS.md").read_text()
    assert "硬件探针与 roofline" in report
    assert "0.00 GB" not in report
    assert "每 token KV 读取约 0 KB" not in report


# --------------------------------------------------------------------------- #
# Recommendation prose must be read off *this* run, never hard-coded
# --------------------------------------------------------------------------- #


def test_r1_symptom_reports_this_runs_mfu_and_itl():
    """R1 used to assert "MFU single-digit, ITL ~200 ms" whatever the ledger said."""
    rows = [
        row(scenario="S2", batch=1, out_tok_s=10.0, itl_p50_ms=90.0),
        row(scenario="S8", batch=8, out_tok_s=10.0, itl_p50_ms=95.0, kv_usage_peak=0.2),
    ]
    report = mr.render_report(rows, hw=HW, env=ENV)
    assert "12.0%" in report  # 2 * 6e8 * 10 / 1e9 / 100
    assert "90 ms" in report
    assert "个位数百分比" not in report
    assert "近 200 ms" not in report


def test_r2_symptom_follows_measured_thread_scaling():
    """R2 used to assert "32 threads are 20-40% slower" even when 32 was fastest."""
    rows = [
        row(scenario="S1", threads=8, batch=1, out_tok_s=40.0, cpu_util=12.0),
        row(scenario="S1", threads=16, batch=1, out_tok_s=41.0, cpu_util=20.0),
        row(scenario="S1", threads=32, batch=1, out_tok_s=50.0, cpu_util=22.0),
    ]
    report = mr.render_report(rows, hw=HW, env=ENV)
    assert "不慢反快 22%" in report
    assert "慢 20–40%" not in report
    assert "0.46" not in report


def test_r3_symptom_is_explicitly_unverified_when_kv_never_saturates():
    """R3 used to assert "128 blocks, saturated at concurrency 8, TTFT 37 s"."""
    rows = [row(scenario="S8", batch=8, out_tok_s=60.0, kv_usage_peak=0.3)]
    report = mr.render_report(rows, hw=HW, env=ENV)
    assert "37 s" not in report
    assert "kv_usage_peak` 打满" in report


def test_r3_symptom_reports_measured_ttft_and_drop():
    rows = [
        row(scenario="S8", batch=8, out_tok_s=60.0, kv_usage_peak=0.99),
        row(scenario="S8", batch=32, out_tok_s=13.0, ttft_p50_ms=3000.0, kv_usage_peak=1.0),
    ]
    report = mr.render_report(rows, hw=HW, env=ENV)
    assert "并发 32 时 TTFT 涨到 3.0 s" in report
    assert "60 tok/s 掉到 13 tok/s" in report
    assert "37 s" not in report


def test_r5_symptom_reports_measured_prefill_ttft():
    """R5 used to assert "L_in=2048 takes 4 s, L_in=128 also 0.35 s"."""
    rows = [
        row(scenario="S3", prompt_len=128, ttft_p50_ms=120.0),
        row(scenario="S3", prompt_len=2048, ttft_p50_ms=3100.0),
    ]
    report = mr.render_report(rows, hw=HW, env=ENV)
    assert "0.12 s" in report
    assert "3.10 s" in report
    assert "要 4 s" not in report


def test_findings_degrade_to_unverified_without_the_rows_they_cite():
    """Fail closed: absent inputs must never be rendered as measurements."""
    found = mr.measured_findings([row()], hw={}, env={})
    assert set(found) == {"R1", "R2", "R3", "R5"}
    assert all(text.startswith("未验证") for text in found.values())


def test_r4_does_not_invent_an_on_off_gap_from_the_warmup_ratio():
    """R4's "on/off only differ by 1%" is about same-batch duplicates, not S6's 8x."""
    rows = [
        row(scenario="S6off", batch=4, ttft_p50_ms=3848.94, kv_usage_peak=0.531),
        row(scenario="S6on", batch=4, ttft_p50_ms=466.72, kv_usage_peak=0.18),
    ]
    report = mr.render_report(rows, hw=HW, env=ENV)
    assert "只差 1%" not in report
    assert "只差 725%" not in report
    assert "未验证" in report


def test_r4_back_reference_ratio_is_derived_from_the_same_rows():
    """R4's "上面的 8.2×" must name the ratio its own cell just printed.

    The R4 evidence cell prints the S6 on/off TTFT ratio derived from the rows
    (``speedup``, ``benchmarks/make_report.py:937``) and then, ten characters
    later, referred back to it with a hard-coded literal that came from an older
    dataset.  On the committed archive that literal is no longer the measured
    ratio, so the published page says two different things in one cell: the same
    ``RESULTS.md`` line reads "TTFT 4,241 → 490 ms（8.7×）… 上面的 8.2× 是预热后的"
    (``summary.csv`` rows S6off 4241.09 / S6on 490.13 = 8.653).  The literal is
    therefore not a caption but a fossil: it must be the same ``speedup`` value,
    formatted the same way, so the two numbers cannot drift apart again.
    """
    rows = [
        row(scenario="S6off", batch=4, ttft_p50_ms=3000.0, kv_usage_peak=0.531),
        row(scenario="S6on", batch=4, ttft_p50_ms=500.0, kv_usage_peak=0.18),
    ]
    report = mr.render_report(rows, hw=HW, env=ENV)
    assert "（6.0×）" in report
    assert "上面的 6.0× 是预热后的" in report, (
        "the back-reference names a ratio the rows did not produce: "
        + repr([line for line in report.splitlines() if "上面的" in line])
    )
    # No second ratio may survive anywhere on the page for this comparison.
    assert "8.2×" not in report


def test_s6_setup_note_is_derived_or_explicitly_unverified():
    """The setup note used to hard-code "the first S6 run differed by only 1%"."""
    with_rows = [
        row(scenario="S6off", batch=4, ttft_p50_ms=3848.94, kv_usage_peak=0.531),
        row(scenario="S6on", batch=4, ttft_p50_ms=466.72, kv_usage_peak=0.18),
    ]
    report = mr.render_report(with_rows, hw=HW, env=ENV)
    assert "on/off TTFT 为 8.2×" in report
    without = mr.render_report([row()], hw=HW, env=ENV)
    assert "只差 1%" not in without
    assert "未验证" in without

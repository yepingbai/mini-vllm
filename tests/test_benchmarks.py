"""Unit tests for the CPU benchmark harness (``benchmarks/bench_cpu.py``).

The harness must be trustworthy before its numbers are: these tests pin down the
metric math, the workload generator, the CSV/JSONL contract, the ``/proc``
sampling and the engine's ``trace`` hook.
"""

import json
import time

import pytest

from benchmarks import bench_cpu as B

# The tiny test tokenizer collapses every character to one id, so prompts are
# legitimately indistinguishable; that is expected here, not a harness bug.
pytestmark = pytest.mark.filterwarnings("ignore:prompts are not distinct:RuntimeWarning")
from benchmarks.bench_cpu import (
    SUMMARY_COLUMNS,
    ProcSampler,
    RequestRecord,
    RunResult,
    build_prompts,
    capture_env,
    csv_row,
    drive,
    estimate_params,
    median_row,
    percentile,
    phase_totals,
    resolve_scenarios,
    summarize,
    write_raw,
    write_summary,
)


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


class FakeTokenizer:
    """Deterministic, non-degenerate token stream (one token per character)."""

    def __init__(self, vocab_size=1000):
        self.vocab_size = vocab_size

    def encode(self, text):
        return [((ord(ch) * 31 + i) % (self.vocab_size - 1)) + 1 for i, ch in enumerate(text)]


def engine_for(model, **overrides):
    from mini_vllm import LLMEngine

    kwargs = dict(
        device="cpu",
        dtype="float32",
        max_model_len=128,
        max_num_seqs=4,
        max_num_batched_tokens=128,
        kvcache_block_size=4,
        num_kvcache_blocks=64,
        enforce_eager=True,
    )
    kwargs.update(overrides)
    return LLMEngine(model, **kwargs)


def params_for(max_tokens):
    from mini_vllm import SamplingParams

    return SamplingParams(temperature=0.0, max_tokens=max_tokens, ignore_eos=True)


# --------------------------------------------------------------------------- #
# Contract: columns
# --------------------------------------------------------------------------- #


def test_summary_columns_are_unique():
    assert len(SUMMARY_COLUMNS) == len(set(SUMMARY_COLUMNS))


def test_csv_row_follows_column_order():
    row = {"scenario": "S2", "batch": 8, "out_tok_s": 12.5}
    values = csv_row(row)
    assert len(values) == len(SUMMARY_COLUMNS)
    assert values[SUMMARY_COLUMNS.index("scenario")] == "S2"
    assert values[SUMMARY_COLUMNS.index("batch")] == "8"
    assert values[SUMMARY_COLUMNS.index("ttft_p50_ms")] == ""  # missing -> empty


# --------------------------------------------------------------------------- #
# Metrics
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "values,q,expected",
    [
        ([1, 2, 3, 4, 5], 50, 3),
        ([1, 2, 3, 4], 50, 2),  # nearest-rank, not interpolated
        ([1, 2, 3, 4], 99, 4),
        ([5], 0, 5),
        ([5], 100, 5),
        ([3, 1, 2], 0, 1),
        ([1] * 10, 90, 1),
    ],
)
def test_percentile_nearest_rank(values, q, expected):
    assert percentile(values, q) == expected


def test_percentile_ignores_none_and_handles_empty():
    assert percentile([None, None], 50) is None
    assert percentile([], 99) is None
    assert percentile([None, 4, 2], 50) == 2


def test_percentile_p99_of_hundred():
    values = list(range(100))
    assert percentile(values, 50) == 49
    assert percentile(values, 99) == 98
    assert percentile(values, 100) == 99


def test_tpot_formula():
    record = RequestRecord(req_id=0, prompt_len=8, out_tokens=5, ttft_ms=100.0, e2e_ms=500.0)
    assert record.tpot_ms() == pytest.approx((500.0 - 100.0) / 4)


def test_tpot_needs_two_tokens():
    assert RequestRecord(req_id=0, prompt_len=8, out_tokens=1, ttft_ms=1.0, e2e_ms=2.0).tpot_ms() is None


def test_summarize_throughput_math():
    result = RunResult(wall_s=2.0)
    result.requests = [
        RequestRecord(req_id=0, prompt_len=10, out_tokens=10, ttft_ms=100.0, e2e_ms=1000.0,
                      itl_ms=[90.0] * 9),
        RequestRecord(req_id=1, prompt_len=10, out_tokens=10, ttft_ms=200.0, e2e_ms=2000.0,
                      itl_ms=[180.0] * 9),
    ]
    sampler = ProcSampler(cpu_seconds=4.0, wall_s=2.0, peak_rss_mb=1234.5)
    row = summarize(
        result, scenario="S2", batch=2, prompt_len=10, output_len=10,
        sampler=sampler, kv_usage_peak=0.5, preemptions=3,
    )
    assert row["out_tok_s"] == pytest.approx(20 / 2.0)
    assert row["total_tok_s"] == pytest.approx(40 / 2.0)
    assert row["req_s"] == pytest.approx(1.0)
    assert row["ttft_p50_ms"] == 100.0  # nearest-rank over 2 samples -> lower
    assert row["e2e_p99_ms"] == 2000.0
    assert row["itl_p50_ms"] == 90.0
    assert row["cpu_util"] == pytest.approx(4.0 / 2.0 / (B.os.cpu_count() or 1), abs=1e-3)
    assert row["peak_rss_mb"] == 1234.5
    assert row["kv_usage_peak"] == 0.5
    assert row["preemptions"] == 3
    assert row["status"] == "ok"


def test_summarize_divides_by_the_wall_it_prints():
    """The rate columns must divide the *printed* wall, not the raw clock.

    ``wall_s`` reaches ``summary.csv`` at 3 dp, and every arm that re-derives a rate
    reads that column: A319's credential recomputes ``n_requests*output_len/wall_s``
    and A185 re-derives each cell from the raw trace.  A 0.08% gap (0.5004 -> 0.5) is
    invisible to the eye and still decides whether the published cell closes its own
    identity -- 64/0.5004 is 127.90 while 64/0.5 is 128.0, i.e. past half a printed
    unit on a rate printed to 2 dp.
    """
    result = RunResult(wall_s=0.5004)
    result.requests = [
        RequestRecord(req_id=i, prompt_len=8, out_tokens=16, ttft_ms=50.0, e2e_ms=400.0,
                      itl_ms=[20.0] * 15)
        for i in range(4)
    ]
    row = summarize(result, scenario="S2", batch=4, prompt_len=8, output_len=16)
    assert row["wall_s"] == 0.5
    assert row["out_tok_s"] == 128.0
    assert row["total_tok_s"] == 192.0
    assert row["req_s"] == 8.0
    # Not vacuous: the unrounded clock would have printed 127.90 / 191.85 / 7.99.
    assert round(64 / 0.5004, 2) == 127.9
    assert round(96 / 0.5004, 2) == 191.85


def test_single_repetition_row_still_closes_the_table_identity():
    """``--reps 1`` reaches ``median_row``'s early return and gets no recompute.

    ``median_row`` rebuilds the three rate columns from the median wall only when
    there is more than one repetition; a single-repetition point is published as
    ``summarize`` wrote it.  So the writer is the only thing standing between a
    ``--reps 1`` run and a table row that contradicts its own ``wall_s``.
    """
    result = RunResult(wall_s=0.5004)
    result.requests = [
        RequestRecord(req_id=i, prompt_len=8, out_tokens=16, ttft_ms=50.0, e2e_ms=400.0,
                      itl_ms=[20.0] * 15)
        for i in range(4)
    ]
    row = summarize(result, scenario="S2", batch=4, prompt_len=8, output_len=16)
    published = median_row([row])
    assert published == row
    assert abs(published["out_tok_s"]
               - published["n_requests"] * published["output_len"] / published["wall_s"]) <= 0.005
    assert abs(published["total_tok_s"]
               - published["n_requests"] * (published["prompt_len"] + published["output_len"])
               / published["wall_s"]) <= 0.005


def test_summarize_records_failures():
    result = RunResult(wall_s=0.5, error="RuntimeError: KV cache is too small")
    row = summarize(result, scenario="S8", batch=32)
    assert row["status"].startswith("failed:")
    assert row["n_requests"] == 0
    assert row["out_tok_s"] == 0.0


def test_median_row_takes_medians_but_keeps_labels():
    rows = [
        {"scenario": "S2", "batch": 8, "status": "ok", "out_tok_s": 10.0, "ttft_p50_ms": 100.0},
        {"scenario": "S2", "batch": 8, "status": "ok", "out_tok_s": 30.0, "ttft_p50_ms": 300.0},
        {"scenario": "S2", "batch": 8, "status": "ok", "out_tok_s": 20.0, "ttft_p50_ms": 200.0},
    ]
    median = median_row(rows)
    assert median["out_tok_s"] == 20.0
    assert median["ttft_p50_ms"] == 200.0
    assert median["scenario"] == "S2"
    assert median["status"] == "ok"


def test_phase_totals_splits_by_step_kind():
    steps = [
        {"is_prefill": True, "schedule_ms": 1.0, "forward_ms": 10.0, "postprocess_ms": 0.5, "step_ms": 11.5},
        {"is_prefill": False, "schedule_ms": 0.2, "forward_ms": 5.0, "postprocess_ms": 0.1, "step_ms": 5.3},
        {"is_prefill": False, "schedule_ms": 0.2, "forward_ms": 6.0, "postprocess_ms": 0.1, "step_ms": 6.3},
    ]
    totals = phase_totals(steps)
    assert totals["steps"] == {"prefill": 1, "decode": 2}
    assert totals["totals"]["prefill"]["forward_ms"] == 10.0
    assert totals["totals"]["decode"]["forward_ms"] == 11.0
    assert totals["totals"]["decode"]["step_ms"] == pytest.approx(11.6)


# --------------------------------------------------------------------------- #
# Workload
# --------------------------------------------------------------------------- #


def test_build_prompts_exact_length_and_deterministic():
    tokenizer = FakeTokenizer()
    first = build_prompts(tokenizer, 32, 4)
    second = build_prompts(tokenizer, 32, 4)
    assert [len(p) for p in first] == [32, 32, 32, 32]
    assert first == second
    assert len({tuple(p) for p in first}) == 4  # distinct slices -> no accidental cache hits


def test_build_prompts_prefix_share_makes_identical_prompts():
    tokenizer = FakeTokenizer()
    prompts = build_prompts(tokenizer, 16, 4, prefix_share=1.0)
    assert len({tuple(p) for p in prompts}) == 1
    half = build_prompts(tokenizer, 16, 4, prefix_share=0.5)
    assert len({tuple(p) for p in half}) == 3  # 2 identical + 2 distinct (one may collide)


def test_build_prompts_rejects_bad_arguments():
    tokenizer = FakeTokenizer()
    with pytest.raises(ValueError):
        build_prompts(tokenizer, 0, 1)
    with pytest.raises(ValueError):
        build_prompts(tokenizer, 8, 0)
    with pytest.raises(ValueError):
        build_prompts(tokenizer, 8, 1, prefix_share=1.5)


def test_build_prompts_warns_on_degenerate_tokenizer():
    class ConstantTokenizer:
        def encode(self, text):
            return [2] * len(text)

    with pytest.warns(RuntimeWarning):
        build_prompts(ConstantTokenizer(), 16, 3)


def test_estimate_params_matches_qwen3_0_6b_scale():
    cfg = {
        "hidden_size": 1024,
        "num_hidden_layers": 28,
        "num_attention_heads": 16,
        "num_key_value_heads": 8,
        "head_dim": 128,
        "intermediate_size": 3072,
        "vocab_size": 151936,
    }
    params = estimate_params(cfg)
    assert 0.55e9 < params < 0.65e9  # 0.6B model, sanity band


def test_estimate_params_handles_missing_fields():
    assert estimate_params({}) == 0


# --------------------------------------------------------------------------- #
# Environment + /proc
# --------------------------------------------------------------------------- #


def test_capture_env_has_required_keys(tiny_model):
    env = capture_env(tiny_model)
    for key in ("timestamp", "torch", "transformers", "cpu_model", "cpus", "threads", "model", "git_commit"):
        assert key in env, key
    assert env["model"]["num_hidden_layers"] > 0
    assert env["model"]["params_est"] > 0
    # head_dim is not always hidden/heads (Qwen3-0.6B: 1024/16 = 64 but actually 128),
    # so it must be captured explicitly for the KV-size math in the report.
    assert isinstance(env["model"]["head_dim"], int)
    assert env["model"]["head_dim"] > 0
    assert env["cpus"]["logical"] >= 1
    assert env["threads"]["torch"] >= 1


def test_proc_sampler_measures_window():
    sampler = ProcSampler().start()
    deadline = time.perf_counter() + 0.05
    while time.perf_counter() < deadline:  # burn CPU so cpu_seconds grows
        pass
    sampler.stop()
    assert sampler.wall_s > 0
    assert sampler.cpu_seconds > 0
    assert sampler.cpu_util > 0
    assert sampler.peak_rss_mb > 0


def test_proc_sampler_zero_window_is_safe():
    sampler = ProcSampler()
    assert sampler.cpu_util == 0.0


# --------------------------------------------------------------------------- #
# Writers
# --------------------------------------------------------------------------- #


def test_write_summary_writes_header_once(tmp_path):
    import csv

    path = tmp_path / "summary.csv"
    write_summary(path, [{"scenario": "S1", "batch": 1}])
    write_summary(path, [{"scenario": "S2", "batch": 2}])
    rows = list(csv.reader(path.open()))
    assert rows[0] == SUMMARY_COLUMNS
    assert len(rows) == 3
    assert rows[1][0] == "S1"
    assert rows[2][0] == "S2"


def test_write_summary_fresh_truncates(tmp_path):
    path = tmp_path / "summary.csv"
    write_summary(path, [{"scenario": "S1"}])
    write_summary(path, [{"scenario": "S9"}], append=False)
    lines = path.read_text().strip().splitlines()
    assert len(lines) == 2  # header + one row


def test_write_raw_roundtrip(tmp_path):
    result = RunResult(wall_s=1.0)
    result.requests = [
        RequestRecord(req_id=0, prompt_len=8, out_tokens=2, ttft_ms=10.0, e2e_ms=20.0, itl_ms=[5.0])
    ]
    result.steps = [{"is_prefill": True, "step_ms": 1.0}]
    path = tmp_path / "raw" / "S2_r0.jsonl"
    write_raw(path, [{"scenario": "S2"}], result)
    lines = [json.loads(line) for line in path.read_text().strip().splitlines()]
    assert lines[0]["type"] == "summary"
    assert lines[1]["type"] == "request"
    assert lines[1]["itl_ms"] == [5.0]
    assert lines[2]["type"] == "steps"
    assert lines[2]["steps"][0]["is_prefill"] is True


# --------------------------------------------------------------------------- #
# CLI surface
# --------------------------------------------------------------------------- #


def test_resolve_scenarios():
    assert resolve_scenarios("smoke") == B.TIERS["smoke"]
    assert resolve_scenarios("core") == B.TIERS["core"]
    assert resolve_scenarios("all") == list(B.SCENARIOS)
    assert resolve_scenarios("S1,S2") == ["S1", "S2"]
    assert resolve_scenarios(" S0 , S9 ") == ["S0", "S9"]
    with pytest.raises(SystemExit):
        resolve_scenarios("S99")


def test_every_scenario_is_callable_and_documented():
    for name, fn in B.SCENARIOS.items():
        assert callable(fn), name
        assert fn.__doc__, f"{name} needs a docstring (it is printed in the run log)"


def test_tiers_only_reference_known_scenarios():
    for tier, names in B.TIERS.items():
        assert names, tier
        assert set(names) <= set(B.SCENARIOS), tier


# --------------------------------------------------------------------------- #
# Engine integration: driving, trace hook, stats
# --------------------------------------------------------------------------- #


def test_drive_records_ttft_itl_and_steps(tiny_model):
    engine = engine_for(tiny_model)
    try:
        prompts = build_prompts(engine.tokenizer, 8, 1)
        result = drive(engine, prompts, params_for(4))
    finally:
        engine.exit()

    assert result.error is None
    assert result.wall_s > 0
    record = result.requests[0]
    assert record.out_tokens == 4  # ignore_eos -> exact count
    assert record.finish_reason == "length"
    assert record.ttft_ms and record.ttft_ms > 0
    assert record.e2e_ms > record.ttft_ms
    assert len(record.itl_ms) == 3  # one gap per extra token
    assert record.prefill_ms > 0
    # the prefill step already emits the first token: 1 + (out_tokens - 1) steps
    assert len(result.steps) == 1 + (record.out_tokens - 1)
    assert result.steps[0]["is_prefill"] is True
    assert all(step["is_prefill"] is False for step in result.steps[1:])
    assert engine.trace is None  # the driver always detaches its collector


def test_drive_measures_phases_per_step(tiny_model):
    engine = engine_for(tiny_model)
    try:
        result = drive(engine, build_prompts(engine.tokenizer, 8, 1), params_for(2))
    finally:
        engine.exit()

    for step in result.steps:
        assert {"schedule_ms", "forward_ms", "postprocess_ms", "step_ms"} <= set(step)
        parts = step["schedule_ms"] + step["forward_ms"] + step["postprocess_ms"]
        assert parts == pytest.approx(step["step_ms"], abs=1e-3)
        assert step["n_seqs"] >= 1
        assert "kv_usage" in step


def test_drive_handles_batched_requests(tiny_model):
    engine = engine_for(tiny_model)
    try:
        prompts = build_prompts(engine.tokenizer, 6, 3)
        result = drive(engine, prompts, params_for(3))
    finally:
        engine.exit()

    assert result.error is None
    assert len(result.requests) == 3
    assert all(r.out_tokens == 3 for r in result.requests)
    assert all(len(r.itl_ms) == 2 for r in result.requests)


def test_engine_without_trace_is_untouched(tiny_model):
    engine = engine_for(tiny_model)
    try:
        assert engine.trace is None
        engine.add_request(build_prompts(engine.tokenizer, 4, 1)[0], params_for(1))
        outputs, num_tokens = engine.step()
        assert num_tokens > 0
        assert outputs
    finally:
        engine.exit()


def test_trace_hook_receives_phase_dict(tiny_model):
    seen = []
    engine = engine_for(tiny_model)
    engine.trace = seen.append
    try:
        engine.add_request(build_prompts(engine.tokenizer, 4, 1)[0], params_for(1))
        engine.step()
    finally:
        engine.trace = None
        engine.exit()

    assert len(seen) == 1
    assert seen[0]["is_prefill"] is True
    assert seen[0]["n_tokens"] > 0
    assert seen[0]["step_ms"] >= seen[0]["forward_ms"]


def test_stats_reports_preemptions(tiny_model):
    engine = engine_for(tiny_model)
    try:
        assert engine.stats()["preemptions"] == 0
        seq = engine.add_request(build_prompts(engine.tokenizer, 4, 1)[0], params_for(4))
        engine.scheduler.preempt(seq)
        assert engine.stats()["preemptions"] == 1
    finally:
        engine.exit()


def test_point_writes_median_summary_row(tiny_model, tmp_path):
    """End-to-end: one scenario point -> one median row + per-rep raw files."""
    import csv

    from transformers import AutoTokenizer

    ctx = B.Ctx(model=tiny_model, model_name="tiny", reps=2, tier="core", out_dir=tmp_path, quiet=True)
    tokenizer = AutoTokenizer.from_pretrained(tiny_model)
    engine = ctx.engine()
    try:
        rows = B._point(ctx, engine, tokenizer, scenario="S2", batch=2, prompt_len=8,
                        output_len=2, reps=2)
    finally:
        engine.exit()

    assert len(rows) == 2  # the raw repetitions
    assert rows[0]["batch"] == 2  # integer labels survive the median step
    summary = list(csv.reader((tmp_path / "summary.csv").open()))
    assert summary[0] == SUMMARY_COLUMNS
    assert len(summary) == 2  # header + one median row
    assert summary[1][0] == "S2"
    assert summary[1][SUMMARY_COLUMNS.index("batch")] == "2"
    assert len(list((tmp_path / "raw").glob("S2_*.jsonl"))) == 2


def test_repetitions_are_independent_samples(tiny_model, tmp_path):
    """Rep N+1 must not replay rep N's cached prefix.

    The harness builds one engine per scenario and drives it ``reps`` times with
    the same prompts, so prefix caching would make every rep after the first a
    different (much cheaper) experiment than the first: with it on, a 64-token
    prompt's second rep prefills only the 32 uncached tokens. Independence is a
    property of the trace, not of the clock, so this test asserts the token
    counts and never times anything.
    """
    import csv
    from transformers import AutoTokenizer

    ctx = B.Ctx(model=tiny_model, model_name="tiny", reps=2, tier="core", out_dir=tmp_path, quiet=True)
    assert ctx.enable_prefix_caching is False  # default regime: cold reps
    tokenizer = AutoTokenizer.from_pretrained(tiny_model)
    engine = ctx.engine()
    try:
        assert engine.scheduler.block_manager.enable_prefix_caching is False
        B._point(ctx, engine, tokenizer, scenario="S3", batch=1, prompt_len=64,
                 output_len=2, reps=2)
    finally:
        engine.exit()

    prefilled = []
    for path in sorted((tmp_path / "raw").glob("S3_B1_L64_out2_T*_r*.jsonl")):
        tokens = 0
        for line in path.read_text().splitlines():
            record = json.loads(line)
            if record.get("type") == "steps":
                tokens = sum(int(s.get("n_tokens", 0)) for s in record["steps"] if s.get("is_prefill"))
        prefilled.append(tokens)
    assert prefilled == [64, 64], prefilled

    summary = list(csv.reader((tmp_path / "summary.csv").open()))
    assert len(summary) == 2  # header + exactly one median row for the point


def test_median_row_averages_the_two_middle_samples():
    """Two reps must not report the larger one as their 'median'."""
    rows = [
        {"scenario": "S3", "batch": 1, "status": "ok", "out_tok_s": 10.0, "wall_s": 9.0},
        {"scenario": "S3", "batch": 1, "status": "ok", "out_tok_s": 30.0, "wall_s": 5.0},
    ]
    median = median_row(rows)
    assert median["out_tok_s"] == 20.0
    assert median["wall_s"] == 7.0


def test_median_row_recomputes_rates_so_the_table_identity_closes():
    """A published row must satisfy ``out_tok_s == n_requests*output_len/wall_s``.

    ``out_tok_s`` is a ratio, so averaging two reps' rates does not equal the rate
    implied by their averaged wall: 32/10.0 and 32/6.0 average to 4.267 tok/s
    while 32/8.0 is 4.0, a 6.7% gap.  The published table is what the A319
    measurement-only credential recomputes, so the row has to close its own
    identity instead of carrying a mean of ratios.
    """
    base = {"scenario": "S3", "batch": 1, "status": "ok", "n_requests": 1,
            "output_len": 32, "prompt_len": 512}
    rows = [dict(base, wall_s=10.0, out_tok_s=3.2, total_tok_s=54.4, req_s=0.1),
            dict(base, wall_s=6.0, out_tok_s=5.333, total_tok_s=90.667, req_s=0.167)]
    median = median_row(rows)
    assert median["wall_s"] == 8.0
    assert median["out_tok_s"] == 4.0
    assert median["total_tok_s"] == 68.0
    assert median["req_s"] == 0.125
    assert abs(median["out_tok_s"] - median["n_requests"] * median["output_len"] / median["wall_s"]) <= 1e-9


# --------------------------------------------------------------------------- #
# Output lifecycle: --fresh must not leave stale artefacts behind
# --------------------------------------------------------------------------- #


def test_reset_outputs_removes_every_artefact(tmp_path):
    (tmp_path / "raw").mkdir()
    (tmp_path / "figs").mkdir()
    files = [
        tmp_path / "summary.csv",
        tmp_path / "RESULTS.md",
        tmp_path / "hw.json",
        tmp_path / "env.json",
        tmp_path / "raw" / "S2_B1_L128_out32_T16_r0.jsonl",
        tmp_path / "figs" / "s2_batch.svg",
    ]
    for path in files:
        path.write_text("x")
    keep = tmp_path / "raw" / "notes.txt"  # not ours, must survive
    keep.write_text("keep")

    removed = B.reset_outputs(tmp_path)

    assert set(removed) == set(files)
    assert not any(path.exists() for path in files)
    assert keep.exists()


def test_reset_outputs_on_empty_dir_is_a_noop(tmp_path):
    assert B.reset_outputs(tmp_path) == []


def test_main_with_fresh_still_writes_env_json(tiny_model, tmp_path, monkeypatch):
    """--fresh wipes the previous run, not the env it just computed.

    Regression: reset_outputs used to run after env.json was written, so a fresh
    run left no env.json behind (and CI asserted on it).
    """
    out = tmp_path / "results"
    monkeypatch.setitem(B.SCENARIOS, "SX", lambda ctx: [])
    rc = B.main(["--scenario", "SX", "--model", tiny_model, "--out", str(out), "--fresh", "--quiet"])

    assert rc == 0
    assert (out / "env.json").exists()
    env = json.loads((out / "env.json").read_text())
    assert env["extra"]["kvcache"]["num_blocks"] == 128

    # a second --fresh run must also leave exactly one env.json behind
    assert B.main(["--scenario", "SX", "--model", tiny_model, "--out", str(out), "--fresh", "--quiet"]) == 0
    assert (out / "env.json").exists()
    assert not (out / "summary.csv").exists()  # SX wrote no rows


def test_build_ctx_records_threads_and_kv_budget(tiny_model, tmp_path):
    class Args:
        model = tiny_model
        dtype = "float32"
        device = "cpu"
        reps = 3
        scenario = "core"
        out = str(tmp_path)
        max_model_len = 2304
        kvcache_block_size = 32
        num_kvcache_blocks = 128
        max_num_seqs = 32
        max_num_batched_tokens = 4096
        quiet = True
        threads = 4

    ctx = B.build_ctx(Args)
    assert ctx.threads == 4
    assert ctx.env["extra"]["reps"] == 3
    assert ctx.env["extra"]["kvcache"]["tokens_capacity"] == 32 * 128
    assert ctx.env["extra"]["max_num_batched_tokens"] == 4096
    assert ctx.raw_dir == tmp_path / "raw"


def test_build_ctx_defaults_threads_to_torch(tiny_model, tmp_path):
    import torch

    class Args:
        model = tiny_model
        dtype = "float32"
        device = "cpu"
        reps = 2
        scenario = "smoke"
        out = str(tmp_path)
        max_model_len = 2304
        kvcache_block_size = 32
        num_kvcache_blocks = 128
        max_num_seqs = 32
        max_num_batched_tokens = 4096
        quiet = True
        threads = 0

    ctx = B.build_ctx(Args)
    assert ctx.threads == torch.get_num_threads() > 0

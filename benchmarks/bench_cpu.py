"""Benchmark harness for mini-vllm on CPU (see ``BENCHMARK.md`` for the contract).

Design constraints, in priority order:

1. **No extra dependencies** — torch + transformers + this repo only. Memory and
   CPU numbers come from ``/proc``; figures are hand-written SVG.
2. **Pure functions where possible** — ``summarize`` / ``percentile`` /
   ``build_prompts`` / ``csv_row`` are side-effect free so they can be unit
   tested without a model.
3. **Per-step instrumentation** — the engine exposes an optional ``trace`` hook
   (``None`` by default), so phase timings are measured by the engine itself
   instead of being inferred from wall clock.

Usage::

    python benchmarks/bench_cpu.py --scenario smoke --model /path/to/Qwen3-0.6B
    python benchmarks/bench_cpu.py --scenario core  --model /path/to/Qwen3-0.6B
    python benchmarks/bench_cpu.py --scenario all   --model /path/to/Qwen3-0.6B
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import platform
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import warnings
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:  # allow `python benchmarks/bench_cpu.py`
    sys.path.insert(0, str(REPO_ROOT))

#: Documented in BENCHMARK.md 10: the model comes from --model or from
#: MINI_VLLM_BENCH_MODEL.  The fallback stays empty so that an unset knob fails here
#: the way run_gate.py, check_accuracy.py and bench_gate.py already fail, instead of
#: silently reading one developer's checkout of the weights.
DEFAULT_MODEL = os.environ.get("MINI_VLLM_BENCH_MODEL", "")
RESULTS_DIR = REPO_ROOT / "benchmarks" / "results"

#: Fixed column order of ``summary.csv`` — the reported contract in BENCHMARK.md §9.
SUMMARY_COLUMNS = [
    "scenario",
    "tier",
    "model",
    "dtype",
    "device",
    "threads",
    "batch",
    "prompt_len",
    "output_len",
    "n_requests",
    "wall_s",
    "ttft_p50_ms",
    "ttft_p99_ms",
    "itl_p50_ms",
    "itl_p99_ms",
    "tpot_p50_ms",
    "e2e_p50_ms",
    "e2e_p99_ms",
    "out_tok_s",
    "total_tok_s",
    "req_s",
    "cpu_util",
    "peak_rss_mb",
    "kv_usage_peak",
    "preemptions",
    "status",
]


# --------------------------------------------------------------------------- #
# /proc helpers
# --------------------------------------------------------------------------- #


def _read_text(path: str | Path, default: str = "") -> str:
    try:
        return Path(path).read_text()
    except OSError:
        return default


def cpu_model() -> str:
    for line in _read_text("/proc/cpuinfo").splitlines():
        if line.startswith("model name"):
            return line.split(":", 1)[1].strip()
    return platform.processor() or "unknown"


def physical_cores() -> int:
    """Distinct (socket, core) pairs in /proc/cpuinfo, i.e. SMT-aware core count."""
    pairs = set()
    phys = core = None
    for line in _read_text("/proc/cpuinfo").splitlines():
        if line.startswith("physical id"):
            phys = line.split(":")[1].strip()
        elif line.startswith("core id"):
            core = line.split(":")[1].strip()
        elif not line.strip() and phys is not None:
            pairs.add((phys, core))
            phys = core = None
    return len(pairs) or (os.cpu_count() or 1)


def _clock_ticks_per_second() -> int:
    return os.sysconf("SC_CLK_TCK")


def read_self_cpu_seconds() -> float:
    """Cumulative CPU time (user + system) of this process, in seconds."""
    fields = _read_text("/proc/self/stat").split()
    if len(fields) < 15:  # pragma: no cover - /proc always has it on Linux
        return 0.0
    utime, stime = int(fields[13]), int(fields[14])
    return (utime + stime) / _clock_ticks_per_second()


def read_rss_mb() -> float:
    for line in _read_text("/proc/self/status").splitlines():
        if line.startswith("VmRSS:"):
            return int(line.split()[1]) / 1024.0
    return 0.0


def read_peak_rss_mb() -> float:
    for line in _read_text("/proc/self/status").splitlines():
        if line.startswith("VmHWM:"):
            return int(line.split()[1]) / 1024.0
    return read_rss_mb()


def mem_available_gb() -> float:
    for line in _read_text("/proc/meminfo").splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) / 1024.0 / 1024.0
    return 0.0


@dataclass
class ProcSampler:
    """Coarse process-level CPU utilisation + peak RSS for one measured window."""

    interval_s: float = 0.05
    cpu_seconds: float = 0.0
    wall_s: float = 0.0
    peak_rss_mb: float = 0.0
    _start_cpu: float = 0.0
    _start_wall: float = 0.0
    _samples: list[float] = field(default_factory=list)

    def start(self) -> "ProcSampler":
        self._start_cpu = read_self_cpu_seconds()
        self._start_wall = time.perf_counter()
        self._samples = [read_rss_mb()]
        return self

    def stop(self) -> "ProcSampler":
        self.wall_s = max(time.perf_counter() - self._start_wall, 1e-9)
        self.cpu_seconds = max(read_self_cpu_seconds() - self._start_cpu, 0.0)
        self.peak_rss_mb = max([read_peak_rss_mb(), *self._samples])
        return self

    @property
    def cpu_util(self) -> float:
        """Fraction of *all* logical CPUs used (1.0 == machine saturated)."""
        if self.wall_s <= 0:
            return 0.0
        return self.cpu_seconds / self.wall_s / (os.cpu_count() or 1)


# --------------------------------------------------------------------------- #
# Environment snapshot
# --------------------------------------------------------------------------- #


def _git_commit() -> str:
    try:
        out = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        return out.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):  # pragma: no cover
        return "unknown"


def estimate_params(cfg: dict) -> int:
    """Parameter count of a Llama-family config (good enough for roofline math)."""
    h = int(cfg.get("hidden_size", 0))
    layers = int(cfg.get("num_hidden_layers", 0))
    heads = int(cfg.get("num_attention_heads", 0))
    kv_heads = int(cfg.get("num_key_value_heads", heads) or heads)
    head_dim = int(cfg.get("head_dim") or (h // max(heads, 1)))
    inter = int(cfg.get("intermediate_size", 0))
    vocab = int(cfg.get("vocab_size", 0))
    qk_norm = 2 * head_dim  # q_norm + k_norm weights per layer
    attn = h * (heads * head_dim) + h * (2 * kv_heads * head_dim) + (heads * head_dim) * h + qk_norm
    mlp = 3 * h * inter
    norms = 2 * h
    per_layer = attn + mlp + norms
    return vocab * h + layers * per_layer + h


def capture_env(model_path: str, extra: dict | None = None) -> dict:
    """Everything needed to make a result comparable (see BENCHMARK.md §2)."""
    import torch
    import transformers

    cfg_path = Path(model_path) / "config.json"
    cfg = json.loads(cfg_path.read_text()) if cfg_path.exists() else {}
    env = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "host": socket.gethostname(),
        "kernel": platform.release(),
        "python": sys.version.split()[0],
        "torch": torch.__version__,
        "transformers": transformers.__version__,
        "cpu_model": cpu_model(),
        "cpus": {
            "logical": os.cpu_count(),
            "affinity": len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None,
            "physical": physical_cores(),
        },
        "threads": {
            "torch": torch.get_num_threads(),
            "interop": torch.get_num_interop_threads(),
            "OMP_NUM_THREADS": os.environ.get("OMP_NUM_THREADS"),
            "MKL_NUM_THREADS": os.environ.get("MKL_NUM_THREADS"),
        },
        "mem_available_gb": round(mem_available_gb(), 1),
        "cgroup_cpu_max": _read_text("/sys/fs/cgroup/cpu.max").strip() or None,
        "model": {
            "path": str(model_path),
            "architectures": cfg.get("architectures"),
            "num_hidden_layers": cfg.get("num_hidden_layers"),
            "hidden_size": cfg.get("hidden_size"),
            "num_attention_heads": cfg.get("num_attention_heads"),
            "num_key_value_heads": cfg.get("num_key_value_heads"),
            "head_dim": cfg.get("head_dim")
            or (
                cfg.get("hidden_size") // cfg["num_attention_heads"]
                if cfg.get("hidden_size") and cfg.get("num_attention_heads")
                else None
            ),
            "vocab_size": cfg.get("vocab_size"),
            "torch_dtype": cfg.get("torch_dtype"),
            "params_est": estimate_params(cfg) if cfg else None,
        },
        "git_commit": _git_commit(),
    }
    if extra:
        env["extra"] = extra
    return env


# --------------------------------------------------------------------------- #
# Workload
# --------------------------------------------------------------------------- #


def load_corpus() -> str:
    """Deterministic English/markdown corpus baked into the repo."""
    parts = []
    for name in ("README.md", "LICENSE", "examples/api_client.py"):
        path = REPO_ROOT / name
        if path.exists():
            parts.append(path.read_text())
    return "\n\n".join(parts) or "the quick brown fox jumps over the lazy dog " * 500


def build_prompts(
    tokenizer,
    prompt_len: int,
    count: int,
    *,
    prefix_share: float = 0.0,
    corpus: str | None = None,
) -> list[list[int]]:
    """``count`` prompts of *exactly* ``prompt_len`` tokens.

    ``prefix_share`` is the fraction of prompts that are byte-identical (used by
    the prefix-caching scenario). At 0.0 every prompt is a different slice of the
    corpus, so the block hash never collides.
    """
    if prompt_len < 1:
        raise ValueError("prompt_len must be >= 1")
    if count < 1:
        raise ValueError("count must be >= 1")
    if not 0.0 <= prefix_share <= 1.0:
        raise ValueError("prefix_share must be in [0, 1]")

    text = corpus if corpus is not None else load_corpus()
    stream = tokenizer.encode(text)
    if not stream:
        raise ValueError("tokenizer produced no tokens for the corpus")
    while len(stream) < prompt_len * (count + 1):
        stream = stream + tokenizer.encode("\n" + text)

    shared = stream[:prompt_len]
    num_shared = int(round(prefix_share * count))
    prompts = []
    for i in range(count):
        if i < num_shared:
            prompts.append(list(shared))
        else:
            # Different (block-aligned) slice per prompt, so block hashes never
            # collide and prefix caching cannot help.
            span = max(len(stream) - prompt_len, 1)
            start = ((i * prompt_len) % span) // prompt_len * prompt_len
            prompts.append(list(stream[start : start + prompt_len]))
    if prefix_share < 1.0 and len({tuple(p) for p in prompts}) < len(prompts):
        warnings.warn(
            "prompts are not distinct: this tokenizer/corpus is degenerate, so the "
            "run will benefit from prefix caching unintentionally",
            RuntimeWarning,
            stacklevel=2,
        )
    return prompts


# --------------------------------------------------------------------------- #
# Driving the engine
# --------------------------------------------------------------------------- #


@dataclass
class RequestRecord:
    req_id: int
    prompt_len: int
    out_tokens: int = 0
    ttft_ms: float | None = None
    e2e_ms: float | None = None
    prefill_ms: float = 0.0
    itl_ms: list[float] = field(default_factory=list)
    finish_reason: str | None = None
    #: perf_counter() of the last emitted token, used to derive ITL
    last_emit: float = 0.0

    def tpot_ms(self) -> float | None:
        if self.ttft_ms is None or self.e2e_ms is None or self.out_tokens < 2:
            return None
        return (self.e2e_ms - self.ttft_ms) / (self.out_tokens - 1)


@dataclass
class RunResult:
    requests: list[RequestRecord] = field(default_factory=list)
    steps: list[dict] = field(default_factory=list)
    wall_s: float = 0.0
    error: str | None = None


def drive(engine, prompts: list[list[int]], params) -> RunResult:
    """Run one batch to completion, recording TTFT / ITL / per-step timings."""
    result = RunResult()
    states: dict[int, RequestRecord] = {}
    try:
        result.steps = trace_steps(engine, result.steps)
        for prompt in prompts:
            seq = engine.add_request(prompt, params)
            states[seq.seq_id] = RequestRecord(req_id=seq.seq_id, prompt_len=len(prompt))
        result.requests = list(states.values())
        submit = time.perf_counter()

        while not engine.is_finished():
            step_start = time.perf_counter()
            outputs, num_tokens = engine.step()
            step_ms = (time.perf_counter() - step_start) * 1e3
            now = time.perf_counter()
            is_prefill = num_tokens > 0
            if result.steps:
                result.steps[-1]["kv_usage"] = engine.stats().get("kv_cache_usage", 0.0)
            for output in outputs:
                state = states[output.seq.seq_id]
                if is_prefill:
                    state.prefill_ms += step_ms
                if output.token_id is None:  # a prefill chunk, no token yet
                    continue
                if state.ttft_ms is None:
                    state.ttft_ms = (now - submit) * 1e3
                else:
                    state.itl_ms.append((now - state.last_emit) * 1e3)
                state.last_emit = now
                if output.finished:
                    state.e2e_ms = (now - submit) * 1e3
                    state.out_tokens = len(output.seq.completion_token_ids)
                    state.finish_reason = output.finish_reason
        result.wall_s = time.perf_counter() - submit
    except Exception as exc:  # benchmark failures are data, not crashes
        result.error = f"{type(exc).__name__}: {exc}"
        result.wall_s = result.wall_s or 0.0
    finally:
        engine.trace = None
    return result


def trace_steps(engine, steps: list[dict]) -> list[dict]:
    """Attach a collector that appends one record per engine step."""

    def collect(info: dict) -> None:
        steps.append(dict(info))

    engine.trace = collect
    return steps



# --------------------------------------------------------------------------- #
# Metrics
# --------------------------------------------------------------------------- #


def percentile(values, q: float) -> float | None:
    """Nearest-rank percentile (``q`` in [0, 100]); ``None`` for empty input."""
    data = sorted(v for v in values if v is not None)
    if not data:
        return None
    if q <= 0:
        return data[0]
    if q >= 100:
        return data[-1]
    rank = math.ceil(q / 100.0 * len(data)) - 1
    return data[max(0, min(rank, len(data) - 1))]


def _round(value, digits: int = 2):
    return None if value is None else round(float(value), digits)


def summarize(
    result: RunResult,
    *,
    scenario: str,
    tier: str = "core",
    model: str = "",
    dtype: str = "",
    device: str = "",
    threads: int = 0,
    batch: int = 0,
    prompt_len: int = 0,
    output_len: int = 0,
    sampler: ProcSampler | None = None,
    kv_usage_peak: float = 0.0,
    preemptions: int = 0,
) -> dict:
    """Turn one run into a ``summary.csv`` row (all values already rounded)."""
    requests = [r for r in result.requests if r.e2e_ms is not None]
    ttfts = [r.ttft_ms for r in requests if r.ttft_ms is not None]
    e2es = [r.e2e_ms for r in requests]
    itls = [v for r in requests for v in r.itl_ms]
    tpots = [r.tpot_ms() for r in requests if r.tpot_ms() is not None]
    prompt_tokens = sum(r.prompt_len for r in result.requests)
    out_tokens = sum(r.out_tokens for r in requests)
    # Round the wall *once*, then derive every rate column from that printed value.
    # ``wall_s`` reaches the table at 3 dp, so dividing the raw clock by it publishes a
    # row whose own identity (``out_tok_s == n_requests*output_len/wall_s``, the one A319
    # recomputes and A185 re-derives per cell) does not close -- the residual is up to
    # half a printed unit, which is past the tolerance those arms use.  A
    # single-repetition point reaches ``median_row``'s early return, so it gets no second
    # chance to recompute: the writer has to be consistent at the source.
    wall = _round(result.wall_s or 0.0, 3)
    return {
        "scenario": scenario,
        "tier": tier,
        "model": model,
        "dtype": dtype,
        "device": device,
        "threads": threads,
        "batch": batch,
        "prompt_len": prompt_len,
        "output_len": output_len,
        "n_requests": len(result.requests),
        "wall_s": _round(wall, 3),
        "ttft_p50_ms": _round(percentile(ttfts, 50)),
        "ttft_p99_ms": _round(percentile(ttfts, 99)),
        "itl_p50_ms": _round(percentile(itls, 50)),
        "itl_p99_ms": _round(percentile(itls, 99)),
        "tpot_p50_ms": _round(percentile(tpots, 50)),
        "e2e_p50_ms": _round(percentile(e2es, 50)),
        "e2e_p99_ms": _round(percentile(e2es, 99)),
        "out_tok_s": _round(out_tokens / wall) if wall else None,
        "total_tok_s": _round((prompt_tokens + out_tokens) / wall) if wall else None,
        "req_s": _round(len(requests) / wall) if wall else None,
        "cpu_util": _round(sampler.cpu_util, 3) if sampler else None,
        "peak_rss_mb": _round(sampler.peak_rss_mb, 1) if sampler else None,
        "kv_usage_peak": _round(kv_usage_peak, 3),
        "preemptions": preemptions,
        "status": "ok" if result.error is None else f"failed: {result.error}",
    }


def csv_row(row: dict) -> list[str]:
    """Order a summary row into ``SUMMARY_COLUMNS`` (missing keys -> empty)."""
    out = []
    for key in SUMMARY_COLUMNS:
        value = row.get(key)
        out.append("" if value is None else str(value))
    return out


def write_summary(path: Path, rows: list[dict], append: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    exists = path.exists() and path.stat().st_size > 0
    mode = "a" if append and exists else "w"
    with path.open(mode, newline="") as handle:
        writer = csv.writer(handle)
        if mode == "w":
            writer.writerow(SUMMARY_COLUMNS)
        for row in rows:
            writer.writerow(csv_row(row))


def write_raw(path: Path, rows: list[dict], result: RunResult) -> None:
    """One JSONL file per scenario point: per-request samples + the step trace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as handle:
        for row in rows:
            handle.write(json.dumps({"type": "summary", **row}) + "\n")
        for record in result.requests:
            handle.write(
                json.dumps(
                    {
                        "type": "request",
                        "req_id": record.req_id,
                        "prompt_len": record.prompt_len,
                        "out_tokens": record.out_tokens,
                        "ttft_ms": _round(record.ttft_ms, 3),
                        "e2e_ms": _round(record.e2e_ms, 3),
                        "prefill_ms": _round(record.prefill_ms, 3),
                        "finish_reason": record.finish_reason,
                        "itl_ms": [_round(v, 3) for v in record.itl_ms],
                    }
                )
                + "\n"
            )
        handle.write(json.dumps({"type": "steps", "steps": result.steps}) + "\n")


def phase_totals(steps: list[dict]) -> dict:
    """Sum ``*_ms`` step phases, split by prefill/decode."""
    totals: dict[str, dict[str, float]] = {
        "prefill": {"schedule_ms": 0.0, "forward_ms": 0.0, "postprocess_ms": 0.0, "step_ms": 0.0},
        "decode": {"schedule_ms": 0.0, "forward_ms": 0.0, "postprocess_ms": 0.0, "step_ms": 0.0},
    }
    counts = {"prefill": 0, "decode": 0}
    for step in steps:
        kind = "prefill" if step.get("is_prefill") else "decode"
        counts[kind] += 1
        for key in totals[kind]:
            totals[kind][key] += float(step.get(key, 0.0))
    return {"totals": totals, "steps": counts}


# --------------------------------------------------------------------------- #
# Engine construction
# --------------------------------------------------------------------------- #


@dataclass
class Ctx:
    """Everything a scenario needs, resolved once from the CLI."""

    model: str
    model_name: str = ""
    dtype: str = "float32"
    device: str = "cpu"
    reps: int = 2
    threads: int = 0
    tier: str = "core"
    out_dir: Path = RESULTS_DIR
    max_model_len: int = 2304
    kvcache_block_size: int = 32
    num_kvcache_blocks: int = 128
    max_num_seqs: int = 32
    max_num_batched_tokens: int = 4096
    #: Off by default: the engine is built once per scenario and reused for every
    #: rep, so a cached prefix makes rep N+1 a different experiment than rep N
    #: (BENCHMARK.md §3.2). S6 opts in explicitly; --enable-prefix-cache does too.
    enable_prefix_caching: bool = False
    quiet: bool = False
    dtype_override: str | None = None

    @property
    def raw_dir(self) -> Path:
        return self.out_dir / "raw"

    def engine(self, **overrides):
        from mini_vllm import LLMEngine

        kwargs = dict(
            device=self.device,
            dtype=overrides.pop("dtype", self.dtype),
            enforce_eager=True,
            max_model_len=self.max_model_len,
            kvcache_block_size=self.kvcache_block_size,
            num_kvcache_blocks=self.num_kvcache_blocks,
            max_num_seqs=self.max_num_seqs,
            max_num_batched_tokens=self.max_num_batched_tokens,
            enable_prefix_caching=self.enable_prefix_caching,
            seed=0,
        )
        kwargs.update(overrides)
        return LLMEngine(self.model, **kwargs)

    def params(self, max_tokens: int):
        from mini_vllm import SamplingParams

        # Greedy + ignore_eos fixes the token count so throughput is comparable
        # across runs (BENCHMARK.md §4).
        return SamplingParams(temperature=0.0, max_tokens=max_tokens, ignore_eos=True)


#: Columns that describe the experiment, not the measurement: never averaged.
LABEL_COLUMNS = frozenset(
    {
        "scenario", "tier", "model", "dtype", "device", "status",
        "threads", "batch", "prompt_len", "output_len", "n_requests", "preemptions",
    }
)


#: Throughput columns are ratios (tokens / wall); ``median_row`` recomputes them from the
#: median wall instead of averaging them, because the mean of ratios is not the ratio of
#: the means and the published table must satisfy its own identity (BENCHMARK.md §6.2).
RATE_COLUMNS = ("out_tok_s", "total_tok_s", "req_s")


def median_row(rows: list[dict]) -> dict:
    """Median across repetitions, per measured column; labels come from row 0."""
    if len(rows) == 1:
        return dict(rows[0])
    out = dict(rows[0])
    for key, value in rows[0].items():
        if key in LABEL_COLUMNS or not isinstance(value, (int, float)):
            continue
        values = sorted(r[key] for r in rows if isinstance(r.get(key), (int, float)))
        if values:
            mid = len(values) // 2
            if len(values) % 2:
                point = float(values[mid])
            else:
                point = 0.5 * (float(values[mid - 1]) + float(values[mid]))
            out[key] = round(point, 3)
    wall = out.get("wall_s")
    n_requests = out.get("n_requests")
    if isinstance(wall, (int, float)) and wall and isinstance(n_requests, int):
        out_tokens = n_requests * out.get("output_len", 0)
        prompt_tokens = n_requests * out.get("prompt_len", 0)
        out["out_tok_s"] = round(out_tokens / wall, 3)
        out["total_tok_s"] = round((prompt_tokens + out_tokens) / wall, 3)
        out["req_s"] = round(n_requests / wall, 3)
    return out


def _slug(row: dict, rep: int) -> str:
    tag = f"{row['scenario']}_B{row['batch']}_L{row['prompt_len']}_out{row['output_len']}_T{row['threads']}"
    return f"{tag}_r{rep}"


def _point(
    ctx: Ctx,
    engine,
    tokenizer,
    *,
    scenario: str,
    batch: int,
    prompt_len: int,
    output_len: int,
    reps: int,
    prefix_share: float = 0.0,
) -> list[dict]:
    """Measure one scenario point: N repetitions, one median row in summary.csv."""
    import torch

    prompts = build_prompts(tokenizer, prompt_len, batch, prefix_share=prefix_share)
    params = ctx.params(output_len)
    rows: list[dict] = []
    for rep in range(reps):
        # ``stats()['preemptions']`` is a lifetime counter on the engine
        # (scheduler.py increments it, nothing resets it), so a rep after the
        # first would otherwise inherit the previous rep's preemptions and every
        # raw row would claim work that happened outside its own window.
        preemptions_before = engine.stats().get("preemptions", 0)
        sampler = ProcSampler().start()
        result = drive(engine, prompts, params)
        sampler.stop()
        stats = engine.stats()
        kv_peak = max([s.get("kv_usage", 0.0) for s in result.steps] + [stats.get("kv_cache_usage", 0.0)])
        row = summarize(
            result,
            scenario=scenario,
            tier=ctx.tier,
            model=ctx.model_name,
            dtype=ctx.dtype_override or ctx.dtype,
            device=ctx.device,
            threads=torch.get_num_threads(),
            batch=batch,
            prompt_len=prompt_len,
            output_len=output_len,
            sampler=sampler,
            kv_usage_peak=kv_peak,
            preemptions=stats.get("preemptions", 0) - preemptions_before,
        )
        rows.append(row)
        write_raw(ctx.raw_dir / f"{_slug(row, rep)}.jsonl", [dict(row, reps=reps)], result)
    median = median_row(rows)
    write_summary(ctx.out_dir / "summary.csv", [median], append=True)
    if not ctx.quiet:
        spread = ""
        if len(rows) > 1:
            speeds = [r["out_tok_s"] for r in rows if r.get("out_tok_s")]
            if speeds:
                spread = f" Δ{100 * (max(speeds) - min(speeds)) / max(max(speeds), 1e-9):.0f}%"
        print(
            f"  {scenario:<6} B={batch:<3} L_in={prompt_len:<5} out={output_len:<4} "
            f"T={median['threads']:<3} ttft={_fmt(median['ttft_p50_ms'])}ms "
            f"itl={_fmt(median['itl_p50_ms'])}ms out={_fmt(median['out_tok_s'])}tok/s"
            f"{spread} cpu={median['cpu_util']} kv={median['kv_usage_peak']} {median['status']}"
        )
        sys.stdout.flush()
    return rows


def _fmt(value) -> str:
    return "-" if value is None else f"{value:g}"


# --------------------------------------------------------------------------- #
# S0 — hardware probe (roofline denominators)
# --------------------------------------------------------------------------- #

# A GEMM this wide takes ~20 ms on a normal core, but ~1 minute when torch has to
# emulate the dtype in fp32 (no native BF16).  Budgeting by projected time keeps
# the probe honest: it still reports GFLOPS for the dtype, just at a smaller size.
_FP32_GEMM_SIZE = 2048
_BF16_GEMM_SIZES = (2048, 1024, 512, 256)
_BF16_GEMM_BUDGET_S = 3.0


def gemm_seconds(gflops: float, size: int) -> float:
    """Wall time implied by ``gflops`` measured on a ``size`` x ``size`` GEMM."""
    return 2 * size**3 / max(gflops, 1e-9) / 1e9


def pick_gemm_size(gflops_at_probe: float, probe_size: int, budget_s: float = _BF16_GEMM_BUDGET_S,
                   candidates: tuple[int, ...] = _BF16_GEMM_SIZES) -> int:
    """Largest candidate whose projected runtime fits ``budget_s``.

    Scaling is cubic in the matrix side, so a 4x smaller matrix is 64x cheaper;
    that is the difference between a 60 s probe and a 1 s one on emulated bf16.
    """
    t = gemm_seconds(gflops_at_probe, probe_size)
    for size in candidates:
        if t * (size / probe_size) ** 3 <= budget_s:
            return size
    return min(candidates)


def _gflops(torch, dtype, size: int, best, n: int = 3, budget_s: float = 3.0) -> float:
    a = torch.randn(size, size, dtype=dtype)
    b = torch.randn(size, size, dtype=dtype)
    try:
        return 2 * size**3 / best(lambda: a @ b, n=n, budget_s=budget_s) / 1e9
    finally:
        del a, b


def scenario_hw(ctx: Ctx, quiet: bool = False) -> list[dict]:
    """S0: hardware probe — memory bandwidth and GEMM TFLOPS for the roofline."""
    import torch

    def samples(fn, n: int = 15, warm: int = 2, budget_s: float = 3.0) -> list:
        """Timed repetitions, stopping early so a slow op cannot blow the budget."""
        for _ in range(warm):
            fn()
        times = []
        deadline = time.perf_counter() + budget_s
        for _ in range(n):
            start = time.perf_counter()
            fn()
            times.append(time.perf_counter() - start)
            if time.perf_counter() > deadline:
                break
        return times

    def best(fn, n: int = 15, warm: int = 2, budget_s: float = 3.0) -> float:
        return min(samples(fn, n=n, warm=warm, budget_s=budget_s))

    def spread(fn, n: int = 15, warm: int = 2, budget_s: float = 3.0) -> float:
        """max/min of the samples — how noisy the box is right now."""
        times = samples(fn, n=n, warm=warm, budget_s=budget_s)
        return max(times) / max(min(times), 1e-9)

    numel = 32 * 1024 * 1024  # 128 MB per buffer
    x = torch.randn(numel)
    y = torch.empty_like(x)
    hw = {
        "logical_cpus": os.cpu_count(),
        "torch_threads": torch.get_num_threads(),
        "memcpy_gbs": round(2 * numel * 4 / best(lambda: y.copy_(x)) / 1e9, 1),
        "read_gbs": round(numel * 4 / best(lambda: torch.dot(x, x)) / 1e9, 1),
    }
    del x, y

    a = torch.randn(_FP32_GEMM_SIZE, _FP32_GEMM_SIZE)
    b = torch.randn(_FP32_GEMM_SIZE, _FP32_GEMM_SIZE)
    hw["matmul_gflops_fp32"] = round(
        2 * _FP32_GEMM_SIZE**3 / best(lambda: a @ b) / 1e9, 1
    )
    hw["gemm_noise"] = round(spread(lambda: a @ b), 2)
    del a, b
    hw["matmul_size_fp32"] = _FP32_GEMM_SIZE

    # Probe bf16 cheaply, then only measure at the size we can afford.
    probe = max(_gflops(torch, torch.bfloat16, 256, best, n=3, budget_s=1.0), 1e-9)
    size = pick_gemm_size(probe, probe_size=256)
    hw["matmul_gflops_bf16"] = round(
        probe if size == 256 else _gflops(torch, torch.bfloat16, size, best, n=3, budget_s=6.0), 1
    )
    hw["matmul_size_bf16"] = size
    hw["bf16_emulated"] = bool(hw["matmul_gflops_fp32"]) and (
        hw["matmul_gflops_bf16"] < hw["matmul_gflops_fp32"] * 0.25
    )

    ctx.out_dir.mkdir(parents=True, exist_ok=True)
    (ctx.out_dir / "hw.json").write_text(json.dumps(hw, indent=2))
    if not quiet and not ctx.quiet:
        bf16_note = f"{hw['matmul_size_bf16']}²" if hw["matmul_size_bf16"] != _FP32_GEMM_SIZE else ""
        print(
            f"  S0     memcpy={hw['memcpy_gbs']}GB/s read={hw['read_gbs']}GB/s "
            f"fp32={hw['matmul_gflops_fp32']}GFLOPS "
            f"bf16={hw['matmul_gflops_bf16']}GFLOPS{bf16_note}"
        )
        sys.stdout.flush()
    return []


# --------------------------------------------------------------------------- #
# S1..S8 — engine level
# --------------------------------------------------------------------------- #


def _tokenizer(ctx: Ctx):
    from transformers import AutoTokenizer

    return AutoTokenizer.from_pretrained(ctx.model, use_fast=True)


def _sweep(points, fn) -> list[dict]:
    rows: list[dict] = []
    for point in points:
        rows.extend(fn(point))
    return rows


def scenario_threads(ctx: Ctx) -> list[dict]:
    """S1: thread sweep — is 32 threads oversubscribing SMT and losing?"""
    import torch

    tokenizer = _tokenizer(ctx)
    threads_list = (16, 32) if ctx.tier == "smoke" else (8, 16, 32)
    batches = (1, 8) if ctx.tier != "smoke" else (8,)
    rows: list[dict] = []
    original = torch.get_num_threads()
    try:
        for threads in threads_list:
            torch.set_num_threads(threads)
            engine = ctx.engine()
            try:
                for batch in batches:
                    rows.extend(
                        _point(ctx, engine, tokenizer, scenario="S1", batch=batch,
                               prompt_len=128, output_len=32, reps=ctx.reps)
                    )
            finally:
                engine.exit()
    finally:
        torch.set_num_threads(original)
    return rows


def scenario_batch(ctx: Ctx) -> list[dict]:
    """S2: batch sweep — where does decode throughput saturate?"""
    tokenizer = _tokenizer(ctx)
    batches = (1, 8) if ctx.tier == "smoke" else (1, 2, 4, 8, 16)
    engine = ctx.engine()
    try:
        return _sweep(
            batches,
            lambda batch: _point(ctx, engine, tokenizer, scenario="S2", batch=batch,
                                 prompt_len=128, output_len=32, reps=ctx.reps),
        )
    finally:
        engine.exit()


def scenario_prompt_len(ctx: Ctx) -> list[dict]:
    """S3: TTFT growth with prompt length (prefill throughput).

    The sweep tops out at 2048 prompt tokens and the engine below pins
    ``max_model_len=2304``; the engine rejects a prompt of ``>= max_model_len``
    tokens, so lowering ``--max-model-len`` under 2049 makes this scenario fail
    loudly instead of silently truncating the prompt.
    """
    tokenizer = _tokenizer(ctx)
    lengths = (128,) if ctx.tier == "smoke" else (128, 512, 2048)
    engine = ctx.engine(max_model_len=2304)
    try:
        return _sweep(
            lengths,
            lambda length: _point(ctx, engine, tokenizer, scenario="S3", batch=1,
                                  prompt_len=length, output_len=32, reps=ctx.reps),
        )
    finally:
        engine.exit()


def scenario_capacity(ctx: Ctx) -> list[dict]:
    """S8: push concurrency until the KV pool (not compute) is the limit."""
    tokenizer = _tokenizer(ctx)
    engine = ctx.engine()
    try:
        return _sweep(
            (8, 32),
            lambda batch: _point(ctx, engine, tokenizer, scenario="S8", batch=batch,
                                 prompt_len=512, output_len=32, reps=1),
        )
    finally:
        engine.exit()


def _bf16_is_emulated(ctx: Ctx) -> bool:
    """True when the S0 probe showed torch falling back to emulated bf16 GEMM.

    Running a full bf16 generation on such a machine does not measure the engine,
    it measures the emulation shim (and can take hours), so S5 records a
    ``skipped`` row instead of hanging.
    """
    hw_path = ctx.out_dir / "hw.json"
    if not hw_path.exists():
        return False
    try:
        hw = json.loads(hw_path.read_text())
    except (OSError, ValueError):
        return False
    fp32 = float(hw.get("matmul_gflops_fp32") or 0.0)
    bf16 = float(hw.get("matmul_gflops_bf16") or 0.0)
    if "bf16_emulated" in hw:
        return bool(hw["bf16_emulated"])
    return bool(fp32) and bf16 < fp32 * 0.25


def scenario_dtype(ctx: Ctx) -> list[dict]:
    """S5: fp32 vs bf16 on a CPU with no native BF16 support."""
    tokenizer = _tokenizer(ctx)
    rows: list[dict] = []
    dtypes = ["float32"]
    if _bf16_is_emulated(ctx):
        if not ctx.quiet:
            print("  S5     bf16 skipped: matmul falls back to emulation on this CPU")
            sys.stdout.flush()
    else:
        dtypes.append("bfloat16")
    for dtype in dtypes:
        engine = ctx.engine(dtype=dtype)
        ctx.dtype_override = dtype
        try:
            rows.extend(
                _sweep(
                    (1, 8),
                    lambda batch: _point(ctx, engine, tokenizer, scenario="S5", batch=batch,
                                         prompt_len=128, output_len=32, reps=1),
                )
            )
        finally:
            engine.exit()
            ctx.dtype_override = None
    return rows


def scenario_prefix_cache(ctx: Ctx) -> list[dict]:
    """S6: prefix caching with a 100% shared prefix (batch of identical prompts).

    Batch is 4 rather than 8 on purpose: 4 x 512 tokens plus the decode growth
    fits the 128-block pool, so the on/off difference measures prefix reuse and
    not KV pressure (that is S8's job).
    """
    tokenizer = _tokenizer(ctx)
    params = ctx.params(32)
    rows: list[dict] = []
    for enabled in (True, False):
        engine = ctx.engine(enable_prefix_caching=enabled)
        try:
            # Warm one request *to completion* first. Prefix caching can only pay
            # off once an earlier request has actually filled the blocks: four
            # identical prompts scheduled in the same prefill step share nothing.
            warm = build_prompts(tokenizer, 512, 1, prefix_share=1.0)
            drive(engine, warm, params)
            rows.extend(
                _point(ctx, engine, tokenizer,
                       scenario="S6on" if enabled else "S6off", batch=4,
                       prompt_len=512, output_len=32, reps=1, prefix_share=1.0)
            )
        finally:
            engine.exit()
    return rows


def scenario_chunk_budget(ctx: Ctx) -> list[dict]:
    """S7: chunked-prefill budget vs TTFT on a long-prompt batch.

    Uses 2048-token prompts, so it needs the engine's ``max_model_len`` (2304 by
    default) to stay above 2049 -- see ``scenario_prompt_len``.
    """
    tokenizer = _tokenizer(ctx)
    rows: list[dict] = []
    for budget in (512, 2048, 8192):
        engine = ctx.engine(max_num_batched_tokens=budget)
        try:
            rows.extend(
                _point(ctx, engine, tokenizer, scenario=f"S7/{budget}", batch=8,
                       prompt_len=2048, output_len=16, reps=1)
            )
        finally:
            engine.exit()
    return rows


def scenario_output_len(ctx: Ctx) -> list[dict]:
    """S4: does ITL stay flat as the context grows?"""
    tokenizer = _tokenizer(ctx)
    engine = ctx.engine()
    try:
        rows: list[dict] = []
        for batch in (1, 8):
            for output_len in (32, 128):
                rows.extend(
                    _point(ctx, engine, tokenizer, scenario="S4", batch=batch,
                           prompt_len=128, output_len=output_len, reps=1)
                )
        return rows
    finally:
        engine.exit()


# --------------------------------------------------------------------------- #
# S9 — API server level (framework overhead = L2 - L1)
# --------------------------------------------------------------------------- #


def _http_json(url: str, payload: dict, timeout: float = 600.0) -> dict:
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read())


def _wait_healthy(base: str, timeout_s: float = 300.0) -> None:
    deadline = time.perf_counter() + timeout_s
    while time.perf_counter() < deadline:
        try:
            with urllib.request.urlopen(f"{base}/health", timeout=1.0) as response:
                if json.loads(response.read()).get("status") == "ok":
                    return
        except (urllib.error.URLError, OSError, ValueError):
            time.sleep(0.5)
    raise RuntimeError(f"API server did not become healthy within {timeout_s:.0f}s")


def scenario_api(ctx: Ctx, port: int = 8137) -> list[dict]:
    """S9: concurrency through the HTTP server, non-streaming."""
    import threading

    tokenizer = _tokenizer(ctx)
    cmd = [
        sys.executable, "-m", "mini_vllm", "serve",
        "--model", ctx.model,
        "--device", ctx.device,
        "--dtype", ctx.dtype,
        "--enforce-eager",
        "--max-model-len", str(ctx.max_model_len),
        "--kvcache-block-size", str(ctx.kvcache_block_size),
        "--num-kvcache-blocks", str(ctx.num_kvcache_blocks),
        "--max-num-seqs", str(ctx.max_num_seqs),
        "--max-num-batched-tokens", str(ctx.max_num_batched_tokens),
        *([] if ctx.enable_prefix_caching else ["--no-prefix-caching"]),
        "--host", "127.0.0.1",
        "--port", str(port),
    ]
    child_env = dict(os.environ)
    if ctx.threads:
        child_env["OMP_NUM_THREADS"] = str(ctx.threads)
        child_env["MKL_NUM_THREADS"] = str(ctx.threads)
    server = subprocess.Popen(
        cmd, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, env=child_env
    )
    base = f"http://127.0.0.1:{port}"
    rows: list[dict] = []
    try:
        _wait_healthy(base)
        for concurrency in ((1,) if ctx.tier == "smoke" else (1, 8)):
            prompts = build_prompts(tokenizer, 128, concurrency)
            latencies: list[float] = []
            outputs: list[int] = []
            lock = threading.Lock()

            def worker(prompt_ids: list[int]) -> None:
                body = {"prompt": prompt_ids, "max_tokens": 32, "temperature": 0, "ignore_eos": True}
                start = time.perf_counter()
                data = _http_json(f"{base}/v1/completions", body)
                elapsed = (time.perf_counter() - start) * 1e3
                with lock:
                    latencies.append(elapsed)
                    outputs.append(data["usage"]["completion_tokens"])

            threads = [threading.Thread(target=worker, args=(p,)) for p in prompts]
            wall_start = time.perf_counter()
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            wall = time.perf_counter() - wall_start

            result = RunResult(wall_s=wall)
            result.requests = [
                RequestRecord(req_id=i, prompt_len=128, out_tokens=out, e2e_ms=lat)
                for i, (lat, out) in enumerate(zip(latencies, outputs))
            ]
            row = summarize(
                result,
                scenario="S9",
                tier=ctx.tier,
                model=ctx.model_name,
                dtype=ctx.dtype,
                device=ctx.device + "+http",
                threads=ctx.threads,
                batch=concurrency,
                prompt_len=128,
                output_len=32,
            )
            rows.append(row)
            write_raw(ctx.raw_dir / f"S9_C{concurrency}.jsonl", [row], result)
            write_summary(ctx.out_dir / "summary.csv", [row], append=True)
            if not ctx.quiet:
                print(
                    f"  S9     C={concurrency:<3} e2e_p50={_fmt(row['e2e_p50_ms'])}ms "
                    f"out={_fmt(row['out_tok_s'])}tok/s {row['status']}"
                )
                sys.stdout.flush()
    finally:
        server.terminate()
        try:
            server.wait(timeout=30)
        except subprocess.TimeoutExpired:  # pragma: no cover
            server.kill()
    return rows


# --------------------------------------------------------------------------- #
# Registry + CLI
# --------------------------------------------------------------------------- #

SCENARIOS = {
    "S0": scenario_hw,
    "S1": scenario_threads,
    "S2": scenario_batch,
    "S3": scenario_prompt_len,
    "S4": scenario_output_len,
    "S5": scenario_dtype,
    "S6": scenario_prefix_cache,
    "S7": scenario_chunk_budget,
    "S8": scenario_capacity,
    "S9": scenario_api,
}

TIERS = {
    "smoke": ["S0", "S1", "S2", "S3"],
    "core": ["S0", "S1", "S2", "S3", "S6", "S8", "S9"],
    "full": ["S0", "S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9"],
}


def resolve_scenarios(spec: str) -> list[str]:
    """``all`` / ``smoke`` / ``core`` / ``full`` / ``S1,S2`` / ``S3``."""
    spec = (spec or "core").strip()
    if spec in TIERS:
        return TIERS[spec]
    if spec == "all":
        return list(SCENARIOS)
    names = [part.strip() for part in spec.split(",") if part.strip()]
    unknown = [name for name in names if name not in SCENARIOS]
    if unknown:
        raise SystemExit(f"unknown scenario(s): {unknown}; choose from {list(SCENARIOS)} or {list(TIERS)}")
    return names


def reset_outputs(out_dir: Path) -> list[Path]:
    """Delete everything a previous run produced, so results never mix."""
    removed = []
    for relative in ("summary.csv", "RESULTS.md", "hw.json", "env.json"):
        path = out_dir / relative
        if path.exists():
            path.unlink()
            removed.append(path)
    raw = out_dir / "raw"
    if raw.is_dir():
        for stale in sorted(raw.glob("*.jsonl")):
            stale.unlink()
            removed.append(stale)
    figs = out_dir / "figs"
    if figs.is_dir():
        for stale in sorted(figs.glob("*.svg")):
            stale.unlink()
            removed.append(stale)
    return removed


def build_ctx(args) -> Ctx:
    import torch

    out_dir = Path(args.out) if args.out else RESULTS_DIR
    ctx = Ctx(
        model=args.model,
        model_name=Path(args.model).name,
        dtype=args.dtype,
        device=args.device,
        reps=args.reps,
        threads=args.threads or torch.get_num_threads(),
        tier=args.scenario if args.scenario in TIERS else "custom",
        out_dir=out_dir,
        max_model_len=args.max_model_len,
        kvcache_block_size=args.kvcache_block_size,
        num_kvcache_blocks=args.num_kvcache_blocks,
        max_num_seqs=args.max_num_seqs,
        max_num_batched_tokens=args.max_num_batched_tokens,
        enable_prefix_caching=getattr(args, "enable_prefix_cache", False),
        quiet=args.quiet,
    )
    ctx.env = capture_env(
        args.model,
        extra={
            "tier": ctx.tier,
            "scenarios": resolve_scenarios(args.scenario),
            "reps": ctx.reps,
            "kvcache": {
                "block_size": ctx.kvcache_block_size,
                "num_blocks": ctx.num_kvcache_blocks,
                "tokens_capacity": ctx.kvcache_block_size * ctx.num_kvcache_blocks,
            },
            "max_num_seqs": ctx.max_num_seqs,
            "max_num_batched_tokens": ctx.max_num_batched_tokens,
            "enable_prefix_caching": ctx.enable_prefix_caching,
            "max_model_len": ctx.max_model_len,
        },
    )
    return ctx


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="mini-vllm CPU benchmark harness")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="local model directory")
    parser.add_argument("--scenario", default="core", help="all|smoke|core|full|S1,S2,...")
    parser.add_argument("--dtype", default="float32")
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--reps", type=int, default=2, help="repetitions per point (median reported)")
    parser.add_argument(
        "--enable-prefix-cache",
        action="store_true",
        help="opt in to prefix caching; off by default so repetitions are independent samples",
    )
    parser.add_argument("--threads", type=int, default=0, help="torch intra-op threads (0 = default)")
    parser.add_argument("--out", default=None, help=f"output dir (default {RESULTS_DIR})")
    parser.add_argument(
        "--max-model-len",
        type=int,
        default=2304,
        help="engine limit; the S3/S7 sweeps use prompts up to 2048 tokens, so "
        "values below 2049 make those scenarios fail at add_request",
    )
    parser.add_argument("--kvcache-block-size", type=int, default=32)
    parser.add_argument("--num-kvcache-blocks", type=int, default=128)
    parser.add_argument("--max-num-seqs", type=int, default=32)
    parser.add_argument("--max-num-batched-tokens", type=int, default=4096)
    parser.add_argument("--port", type=int, default=8137, help="port for the S9 API server")
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="wipe summary.csv / env.json / hw.json / raw/ / figs/ before running",
    )
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)
    if not args.model:
        raise SystemExit("--model or MINI_VLLM_BENCH_MODEL is required")

    import torch

    if args.threads:
        torch.set_num_threads(args.threads)
    try:
        torch.set_num_interop_threads(1)
    except RuntimeError:
        pass  # already configured in this process (main() called twice, e.g. from tests)

    names = resolve_scenarios(args.scenario)
    ctx = build_ctx(args)
    ctx.out_dir.mkdir(parents=True, exist_ok=True)
    if args.fresh:
        # must run before env.json is written: --fresh is meant to wipe the *previous* run
        reset_outputs(ctx.out_dir)
    env_path = ctx.out_dir / "env.json"
    if not env_path.exists():  # a later partial rerun must not clobber the first env
        env_path.write_text(json.dumps(ctx.env, indent=2))

    print(
        f"mini-vllm CPU benchmark | {ctx.env['cpu_model']} | torch {ctx.env['torch']} | "
        f"threads={torch.get_num_threads()} | {ctx.dtype} on {ctx.device}"
    )
    print(f"model={ctx.model} ({ctx.env['model']['params_est'] / 1e6:.0f}M params est.) tier={args.scenario}")
    started = time.perf_counter()
    for name in names:
        if not args.quiet:
            print(f"[{name}] {SCENARIOS[name].__doc__.splitlines()[0] if SCENARIOS[name].__doc__ else ''}")
        try:
            SCENARIOS[name](ctx)
        except Exception as exc:  # keep going: one broken scenario must not kill the run
            print(f"  {name} failed: {type(exc).__name__}: {exc}")
            write_summary(
                ctx.out_dir / "summary.csv",
                [{"scenario": name, "tier": ctx.tier, "status": f"failed: {exc}"}],
                append=True,
            )
    elapsed = time.perf_counter() - started
    print(f"done in {elapsed / 60:.1f} min -> {ctx.out_dir / 'summary.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

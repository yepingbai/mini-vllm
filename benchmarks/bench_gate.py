"""Fast, fixed workload gate for the 10-minute optimization cycle.

This is deliberately separate from the longer ``bench_cpu.py`` suite: it measures
three fixed cases only, so a baseline/candidate pair fits in a few minutes and
can be repeated ABBA in the same cycle.

It can run against another checkout without importing that checkout's benchmark
code::

    python benchmarks/bench_gate.py --repo /tmp/mini-vllm-baseline --tag baseline
    python benchmarks/bench_gate.py --repo . --tag candidate

The JSON output is consumed by ``scripts/run_gate.py`` and ``make_trend.py``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

# --------------------------------------------------------------------------- #
# CLI first: env vars that affect OpenMP must be set before importing torch.
# --------------------------------------------------------------------------- #


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", default=str(Path(__file__).resolve().parent.parent))
    parser.add_argument("--model", default=os.environ.get("MINI_VLLM_BENCH_MODEL", ""))
    parser.add_argument("--golden", default=str(Path(__file__).resolve().parent / "golden" / "golden.json"))
    parser.add_argument("--out", required=True)
    parser.add_argument("--tag", default="candidate")
    parser.add_argument("--run-id", default="")
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--reps", type=int, default=2)
    parser.add_argument("--model-sha", default="")
    parser.add_argument("--serve", action="store_true",
                        help="keep the engine warm and read case commands from stdin")
    parser.add_argument("--no-prefix-cache", action="store_true",
                        help="disable prefix caching so repeated cases are independent")
    return parser.parse_args()


ARGS = parse_args()
if not ARGS.model:
    raise SystemExit("--model or MINI_VLLM_BENCH_MODEL is required")
os.environ["OMP_NUM_THREADS"] = str(ARGS.threads)
os.environ["MKL_NUM_THREADS"] = str(ARGS.threads)
os.environ["OPENBLAS_NUM_THREADS"] = str(ARGS.threads)
os.environ["NUMEXPR_NUM_THREADS"] = str(ARGS.threads)

REPO = Path(ARGS.repo).resolve()
sys.path.insert(0, str(REPO))

import torch  # noqa: E402
from transformers import AutoTokenizer  # noqa: E402

from mini_vllm import LLMEngine, SamplingParams  # noqa: E402

GOLDEN = json.loads(Path(ARGS.golden).read_text())
MODEL = ARGS.model
THREADS = ARGS.threads


# --------------------------------------------------------------------------- #
# Small /proc helpers (kept dependency-free)
# --------------------------------------------------------------------------- #


def read_text(path: str | Path) -> str:
    try:
        return Path(path).read_text()
    except OSError:
        return ""


def cpu_seconds() -> float:
    fields = read_text("/proc/self/stat").split()
    if len(fields) < 15:
        return 0.0
    return (int(fields[13]) + int(fields[14])) / os.sysconf("SC_CLK_TCK")


def peak_rss_mb() -> float:
    for line in read_text("/proc/self/status").splitlines():
        if line.startswith("VmHWM:"):
            return int(line.split()[1]) / 1024.0
    return 0.0


def loadavg() -> list[float]:
    try:
        return [float(x) for x in read_text("/proc/loadavg").split()[:3]]
    except ValueError:
        return [0.0, 0.0, 0.0]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git(*args: str) -> str:
    try:
        out = subprocess.run(
            ["git", "-C", str(REPO), *args],
            capture_output=True, text=True, timeout=5,
        )
        return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):  # pragma: no cover
        return ""


def median(values: list[float]) -> float | None:
    clean = [v for v in values if v is not None and math.isfinite(v)]
    return statistics.median(clean) if clean else None


def cv(values: list[float]) -> float | None:
    clean = [v for v in values if v is not None and math.isfinite(v) and v > 0]
    if len(clean) < 2:
        return None
    mean = statistics.fmean(clean)
    return statistics.pstdev(clean) / mean if mean else None


# --------------------------------------------------------------------------- #
# One measured case
# --------------------------------------------------------------------------- #


def run_case(engine, prompt_ids: list[list[int]], max_tokens: int) -> dict:
    """Drive the engine directly and return wall/throughput/latency metrics."""
    start = time.perf_counter()
    cpu0 = cpu_seconds()
    seqs = []
    for tokens in prompt_ids:
        seqs.append(
            engine.add_request(
                list(tokens),
                SamplingParams(temperature=0.0, max_tokens=max_tokens, ignore_eos=True),
            )
        )
    first: dict[int, float] = {}
    token_times: dict[int, list[float]] = {seq.seq_id: [] for seq in seqs}
    finish: dict[int, float] = {}
    while not engine.is_finished():
        outputs, _ = engine.step()
        now = time.perf_counter()
        for output in outputs:
            seq_id = output.seq.seq_id
            if output.token_id is not None:
                token_times[seq_id].append(now)
                first.setdefault(seq_id, now)
            if output.finished:
                finish[seq_id] = now
    wall = time.perf_counter() - start
    cpu = cpu_seconds() - cpu0

    ttfts = [(first[s.seq_id] - start) * 1e3 for s in seqs if s.seq_id in first]
    e2es = [(finish[s.seq_id] - start) * 1e3 for s in seqs if s.seq_id in finish]
    itls: list[float] = []
    tpots: list[float] = []
    for seq in seqs:
        times = token_times[seq.seq_id]
        if len(times) >= 2:
            gaps = [(b - a) * 1e3 for a, b in zip(times, times[1:])]
            itls.extend(gaps)
            tpots.append((times[-1] - times[0]) * 1e3 / (len(times) - 1))
    n_out = sum(len(seq.completion_token_ids) for seq in seqs)
    # Decode-only window: between the first token of the batch and the last
    # token of the batch. This removes prefill/TTFT from the decode metric, so
    # a prefill win cannot masquerade as a decode win (prefill has its own case).
    all_times = [t for times in token_times.values() for t in times]
    decode_tokens = n_out - len(seqs)
    decode_wall = (max(all_times) - min(all_times)) if len(all_times) > 1 else 0.0
    return {
        "wall_s": wall,
        "out_tokens": n_out,
        "out_tok_s": n_out / wall if wall > 0 else 0.0,
        "decode_tok_s": decode_tokens / decode_wall if decode_tokens > 0 and decode_wall > 0 else None,
        "ttft_p50_ms": median(ttfts),
        "ttft_p99_ms": max(ttfts) if ttfts else None,
        "itl_p50_ms": median(itls),
        "itl_p99_ms": max(itls) if itls else None,
        "tpot_p50_ms": median(tpots),
        "e2e_p50_ms": median(e2es),
        "cpu_util": cpu / wall / (os.cpu_count() or 1) if wall > 0 else 0.0,
        "peak_rss_mb": peak_rss_mb(),
    }


def summarize_reps(reps: list[dict]) -> dict:
    keys = [
        "out_tok_s", "decode_tok_s", "ttft_p50_ms", "ttft_p99_ms", "itl_p50_ms",
        "itl_p99_ms", "tpot_p50_ms", "e2e_p50_ms", "wall_s", "cpu_util",
        "peak_rss_mb",
    ]
    summary = {key: median([rep.get(key) for rep in reps]) for key in keys}
    summary["cv_out_tok_s"] = cv([rep.get("out_tok_s") for rep in reps])
    summary["cv_decode_tok_s"] = cv([rep.get("decode_tok_s") for rep in reps])
    summary["cv_ttft"] = cv([rep.get("ttft_p50_ms") for rep in reps])
    return summary


def build_engine():
    """Load the model once; reused by every repetition and by serve mode."""
    return LLMEngine(
        MODEL,
        device="cpu",
        dtype="float32",
        max_model_len=2048,
        max_num_seqs=16,
        max_num_batched_tokens=2048,
        kvcache_block_size=32,
        num_kvcache_blocks=256,
        enforce_eager=True,
        enable_prefix_caching=not ARGS.no_prefix_cache,
    )


def case_specs() -> dict:
    return {
        "decode_b1": {
            "prompt_token_ids": [GOLDEN["perf_cases"]["decode_b1"]["prompt_token_ids"]],
            "max_tokens": 16,
        },
        "decode_b8": {
            "prompt_token_ids": GOLDEN["perf_cases"]["decode_b8"]["prompt_token_ids"],
            "max_tokens": 16,
        },
        "prefill_512": {
            "prompt_token_ids": [GOLDEN["perf_cases"]["prefill_512"]["prompt_token_ids"]],
            "max_tokens": 1,
        },
    }


def warm(engine, cases) -> None:
    """Prime allocator, kernels and paged-KV blocks for every measured shape."""
    for name in ("decode_b1", "decode_b8", "prefill_512"):
        spec = cases[name]
        engine.generate(
            [list(tokens) for tokens in spec["prompt_token_ids"]],
            SamplingParams(temperature=0.0, max_tokens=8, ignore_eos=True),
            use_tqdm=False,
        )


def env_payload(start_iso: str) -> dict:
    return {
        "python": sys.version.split()[0],
        "torch": torch.__version__,
        "transformers": __import__("transformers").__version__,
        "cpus_logical": os.cpu_count(),
        "affinity": len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None,
        "loadavg_start": loadavg(),
        "loadavg_end": loadavg(),
    }


def serve(engine, cases) -> None:
    """Warm-engine protocol: one JSON result line per stdin command.

    stdout is reserved for the protocol; all diagnostics go to stderr.
    """
    warm(engine, cases)
    print(json.dumps({"ready": True}), flush=True)
    try:
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            command = json.loads(line)
            if command.get("stop"):
                break
            name = command["case"]
            reps = int(command.get("reps", 1))
            spec = cases[name]
            samples = [run_case(engine, spec["prompt_token_ids"], spec["max_tokens"]) for _ in range(reps)]
            print(json.dumps({"case": name, "reps": samples}), flush=True)
    finally:
        engine.exit()


def main() -> None:
    torch.set_num_threads(THREADS)
    torch.set_num_interop_threads(1)
    torch.manual_seed(0)
    torch.set_grad_enabled(False)

    tokenizer = AutoTokenizer.from_pretrained(MODEL, use_fast=True)
    # Fail fast if the frozen tokenizer changed under us.
    expected_tok = GOLDEN.get("model", {}).get("tokenizer_sha256")
    actual_tok = sha256_file(Path(MODEL) / "tokenizer.json")
    tokenizer_ok = (not expected_tok) or expected_tok == actual_tok
    if not tokenizer_ok:
        raise SystemExit(
            "tokenizer hash mismatch: golden was frozen with a different tokenizer; "
            "re-baseline requires TL approval"
        )

    cases = case_specs()
    started = time.perf_counter()
    start_iso = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    engine = build_engine()
    if ARGS.serve:
        print(f"[{ARGS.tag}] serve mode ready", file=sys.stderr, flush=True)
        serve(engine, cases)
        return

    results: dict[str, dict] = {}
    try:
        warm(engine, cases)
        for name, spec in cases.items():
            reps = [run_case(engine, spec["prompt_token_ids"], spec["max_tokens"]) for _ in range(ARGS.reps)]
            results[name] = {"median": summarize_reps(reps), "reps": reps}
            print(f"[{ARGS.tag}] {name}: {results[name]['median']}")
    finally:
        engine.exit()

    model_sha = ARGS.model_sha or sha256_file(Path(MODEL) / "model.safetensors")
    payload = {
        "schema_version": 1,
        "kind": "gate_run",
        "tag": ARGS.tag,
        "run_id": ARGS.run_id or time.strftime("%Y%m%d-%H%M%S"),
        "started_at": start_iso,
        "duration_s": time.perf_counter() - started,
        "repo": str(REPO),
        "git_commit": git("rev-parse", "HEAD"),
        "git_branch": git("rev-parse", "--abbrev-ref", "HEAD"),
        "git_dirty": bool(git("status", "--porcelain")),
        "model": MODEL,
        "model_sha256": model_sha,
        "tokenizer_sha256": actual_tok,
        "golden_sha256": sha256_file(Path(ARGS.golden)),
        "config": {
            "dtype": "float32",
            "threads": THREADS,
            "omp": os.environ.get("OMP_NUM_THREADS"),
            "mkl": os.environ.get("MKL_NUM_THREADS"),
            "interop": torch.get_num_interop_threads(),
            "block_size": 32,
            "num_kvcache_blocks": 256,
            "reps": ARGS.reps,
            "prefix_cache": not ARGS.no_prefix_cache,
            "cases": list(cases),
        },
        "env": env_payload(start_iso),
        "cases": results,
    }
    out = Path(ARGS.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2) + "\n")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()

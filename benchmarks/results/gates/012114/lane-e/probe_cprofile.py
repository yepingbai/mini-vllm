"""Read-only corroboration: cProfile a decode-step loop, sum python-exclusive time.

The per-step perf_counter probe (probe_python_share.py) attributes python time by
subtracting the tensor-API regions. This probe measures the same quantity the
other way round: cProfile counts only *python* frames (native aten time is
invisible to it), so the sum of self time is a python-side upper bound --
inflated by the profiler's own per-call charge.

Usage: python probe_cprofile.py [--steps 10] [--out cprofile.json]
"""

from __future__ import annotations

import cProfile
import io
import json
import os
import pstats
import statistics
import sys
import time
from pathlib import Path

REPO = Path("/data/home/lucasbai/code/mini-vllm")
GOLDEN = json.loads((REPO / "benchmarks/golden/golden.json").read_text())
MODEL = "/data/home/lucasbai/models/Qwen3-0.6B"
THREADS = 8

os.environ["OMP_NUM_THREADS"] = str(THREADS)
os.environ["MKL_NUM_THREADS"] = str(THREADS)
os.environ["OPENBLAS_NUM_THREADS"] = str(THREADS)
os.environ["NUMEXPR_NUM_THREADS"] = str(THREADS)
sys.path.insert(0, str(REPO))

import torch  # noqa: E402

torch.set_num_threads(THREADS)
torch.set_num_interop_threads(1)

from mini_vllm import LLMEngine, SamplingParams  # noqa: E402

N_STEPS = 10


def case_prompts(name: str) -> list[list[int]]:
    p = GOLDEN["perf_cases"][name]["prompt_token_ids"]
    return [list(t) for t in p] if isinstance(p[0], list) else [list(p)]


def build_engine() -> LLMEngine:
    return LLMEngine(
        MODEL, device="cpu", dtype="float32", max_model_len=2048, max_num_seqs=16,
        max_num_batched_tokens=2048, kvcache_block_size=32, num_kvcache_blocks=256,
        enforce_eager=True, enable_prefix_caching=True,
    )


def warm(engine) -> None:
    for name in ("decode_b1", "decode_b8", "prefill_512"):
        engine.generate(case_prompts(name),
                        SamplingParams(temperature=0.0, max_tokens=8, ignore_eos=True),
                        use_tqdm=False)


def measure(engine, name: str, n: int) -> dict:
    prompts = case_prompts(name)
    for tokens in prompts:
        engine.add_request(tokens, SamplingParams(temperature=0.0, max_tokens=16, ignore_eos=True))
    # prefill + first decode steps outside the profile window
    for _ in range(3):
        engine.step()

    prof = cProfile.Profile()
    wall0 = time.perf_counter()
    prof.enable()
    for _ in range(n):
        engine.step()
    prof.disable()
    wall = time.perf_counter() - wall0

    stream = io.StringIO()
    stats = pstats.Stats(prof, stream=stream)
    rows = []
    for (fname, lineno, funcname), (cc, nc, tt, ct, callers) in stats.stats.items():
        rows.append({"file": fname, "line": lineno, "func": funcname,
                     "ncalls": nc, "tottime_s": tt, "cumtime_s": ct})
    rows.sort(key=lambda r: -r["tottime_s"])
    total_self = sum(r["tottime_s"] for r in rows)
    engine_self = sum(r["tottime_s"] for r in rows if "/mini_vllm/engine/" in r["file"])
    torch_self = sum(r["tottime_s"] for r in rows
                     if "/torch/" in r["file"] or "/python3" in r["file"])

    for q in (engine.scheduler.waiting, engine.scheduler.running):
        for s in list(q):
            engine.scheduler.abort(s)
    return {
        "case": name,
        "steps": n,
        "wall_ms_per_step": wall / n * 1e3,
        "python_self_ms_per_step": total_self / n * 1e3,
        "engine_python_self_ms_per_step": engine_self / n * 1e3,
        "torch_python_frames_ms_per_step": torch_self / n * 1e3,
        "python_share_of_wall": (total_self / n) / (wall / n),
        "top": [{k: r[k] for k in ("file", "line", "func", "ncalls", "tottime_s")}
                for r in rows[:15]],
    }


def main() -> None:
    engine = build_engine()
    warm(engine)
    out = {"steps": N_STEPS, "cases": []}
    for name in ("decode_b1", "decode_b8"):
        out["cases"].append(measure(engine, name, N_STEPS))
    engine.exit()
    text = json.dumps(out, indent=2)
    print(text)
    Path("/data/home/lucasbai/dsh_output/012114/lane-e/cprofile.json").write_text(text + "\n")


if __name__ == "__main__":
    main()

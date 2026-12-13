"""Read-only probe: how much of a decode step is Python-side (non-aten) work.

Instruments a live engine (identical config to benchmarks/bench_gate.py) with
perf_counter wrappers installed at runtime (no repo edits) and reports, per
decode step at b1 and b8:

  * total step wall time
  * time inside the tensor API (run_model, sampler, _to_device)
  * everything else = scheduler bookkeeping, list building, dict lookups,
    block-table bookkeeping, SamplingParams plumbing, StepOutput construction

Also counts aten dispatches per step (2 steps) with a TorchDispatchMode, and
times the individual python-side components so a single-variable lever can be
costed.

Usage: python probe_python_share.py --label base [--steps 12]
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path

REPO = Path("/data/home/lucasbai/code/mini-vllm")
GOLDEN = json.loads((REPO / "benchmarks/golden/golden.json").read_text())
MODEL = "/data/home/lucasbai/models/Qwen3-0.6B"
THREADS = 8

ap = argparse.ArgumentParser()
ap.add_argument("--label", default="base")
ap.add_argument("--steps", type=int, default=12)
ap.add_argument("--out", default="")
args = ap.parse_args()

os.environ["OMP_NUM_THREADS"] = str(THREADS)
os.environ["MKL_NUM_THREADS"] = str(THREADS)
os.environ["OPENBLAS_NUM_THREADS"] = str(THREADS)
os.environ["NUMEXPR_NUM_THREADS"] = str(THREADS)
sys.path.insert(0, str(REPO))

import torch  # noqa: E402

torch.set_num_threads(THREADS)
torch.set_num_interop_threads(1)

from mini_vllm import LLMEngine, SamplingParams  # noqa: E402
from mini_vllm.engine import model_runner as mr_mod  # noqa: E402
from mini_vllm.engine import scheduler as sch_mod  # noqa: E402
from mini_vllm.layers import sampler as sampler_mod  # noqa: E402

pc = time.perf_counter
ACC: dict[str, float] = {}
CNT: dict[str, int] = {}


def bump(name: str, dt: float) -> None:
    ACC[name] = ACC.get(name, 0.0) + dt
    CNT[name] = CNT.get(name, 0) + 1


def timed(name):
    def deco(fn):
        def wrapper(*a, **k):
            t0 = pc()
            try:
                return fn(*a, **k)
            finally:
                bump(name, pc() - t0)
        return wrapper
    return deco


def install_wrappers() -> None:
    sch_mod.Scheduler.schedule = timed("schedule")(sch_mod.Scheduler.schedule)
    sch_mod.Scheduler.postprocess = timed("postprocess")(sch_mod.Scheduler.postprocess)
    mr_mod.ModelRunner.run = timed("run")(mr_mod.ModelRunner.run)
    mr_mod.ModelRunner.run_model = timed("run_model")(mr_mod.ModelRunner.run_model)
    mr_mod.ModelRunner.plan_kv_mirror = timed("mirror")(mr_mod.ModelRunner.plan_kv_mirror)
    mr_mod.ModelRunner.prepare_decode = timed("prepare_decode")(mr_mod.ModelRunner.prepare_decode)
    mr_mod.ModelRunner.prepare_prefill = timed("prepare_prefill")(mr_mod.ModelRunner.prepare_prefill)
    mr_mod.ModelRunner._to_device = timed("todevice")(mr_mod.ModelRunner._to_device)
    mr_mod.ModelRunner.prepare_block_tables = timed("block_tables")(
        mr_mod.ModelRunner.prepare_block_tables
    )
    mr_mod.ModelRunner.prepare_sample = timed("prepare_sample")(mr_mod.ModelRunner.prepare_sample)
    mr_mod.ModelRunner.prepare_seeds = timed("prepare_seeds")(mr_mod.ModelRunner.prepare_seeds)
    mr_mod.ModelRunner.prepare_bans = timed("prepare_bans")(mr_mod.ModelRunner.prepare_bans)
    mr_mod.ModelRunner.check_block_size_agrees = timed("block_size_check")(
        mr_mod.ModelRunner.check_block_size_agrees
    )
    sampler_mod.Sampler.forward = timed("sampler")(sampler_mod.Sampler.forward)


def build_engine() -> LLMEngine:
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
        enable_prefix_caching=True,
    )


def case_prompts(name: str) -> list[list[int]]:
    p = GOLDEN["perf_cases"][name]["prompt_token_ids"]
    return [list(t) for t in p] if isinstance(p[0], list) else [list(p)]


def warm(engine) -> None:
    for name in ("decode_b1", "decode_b8", "prefill_512"):
        engine.generate(
            case_prompts(name),
            SamplingParams(temperature=0.0, max_tokens=8, ignore_eos=True),
            use_tqdm=False,
        )


def run_case(engine, name: str, want_steps: int, do_count: bool = False):
    prompt_ids = case_prompts(name)
    seqs = [
        engine.add_request(tokens, SamplingParams(temperature=0.0, max_tokens=16, ignore_eos=True))
        for tokens in prompt_ids
    ]

    class Counter(torch.utils._python_dispatch.TorchDispatchMode):
        n = 0

        def __torch_dispatch__(self, func, types, args=(), kwargs=None):
            Counter.n += 1
            return func(*args, **(kwargs or {}))

    per_step: list[dict] = []
    n_aten: list[int] = []
    steps = 0
    while not engine.is_finished():
        prev = dict(ACC)
        prevc = dict(CNT)
        t0 = pc()
        counted = do_count and steps >= 1
        if counted:
            Counter.n = 0
            with Counter():
                engine.step()
            n_aten.append(Counter.n)
        else:
            engine.step()
        dt = pc() - t0
        steps += 1
        if steps > 2:  # skip the run's own first steps (prefill + allocator warm)
            per_step.append({
                "step_ms": dt * 1e3,
                "d": {k: (ACC[k] - prev.get(k, 0.0)) * 1e3 for k in ACC if CNT.get(k)},
                "calls": {k: CNT[k] - prevc.get(k, 0) for k in CNT if CNT.get(k)},
                "aten": n_aten[-1] if counted else None,
            })
        if steps >= want_steps:
            for q in (engine.scheduler.waiting, engine.scheduler.running):
                for s in list(q):
                    engine.scheduler.abort(s)
            break
    return {"case": name, "batch": len(seqs), "per_step": per_step}


def aggregate(per_step: list[dict]) -> dict:
    T = statistics.median([s["step_ms"] for s in per_step])
    keys = set()
    for s in per_step:
        keys |= set(s["d"])
    comp = {k: statistics.median([s["d"].get(k, 0.0) for s in per_step]) for k in keys}
    calls = {k: statistics.median([s["calls"].get(k, 0) for s in per_step]) for k in keys}
    return {"step_ms": T, "comp": comp, "calls": calls,
            "aten": [s["aten"] for s in per_step if s["aten"]],
            "raw_step_ms": [round(s["step_ms"], 3) for s in per_step]}


def main() -> None:
    install_wrappers()
    engine = build_engine()
    warm(engine)
    t = torch.zeros(8, dtype=torch.int64)
    t0 = pc()
    for _ in range(2000):
        t.tolist()
    tolist_us = (pc() - t0) / 2000 * 1e6

    res = {"label": args.label, "tolist_us_b8": round(tolist_us, 3), "cases": {}}
    for name in ("decode_b1", "decode_b8"):
        raw = run_case(engine, name, args.steps, do_count=True)
        agg = aggregate(raw["per_step"])
        comp = agg["comp"]
        T = agg["step_ms"]
        tensor_side = comp.get("run_model", 0.0) + comp.get("sampler", 0.0) + comp.get("todevice", 0.0)
        tensor_side += tolist_us / 1e3
        py = T - tensor_side
        run_py = comp.get("run", 0.0) - (
            comp.get("mirror", 0.0) + comp.get("prepare_decode", 0.0)
            + comp.get("prepare_sample", 0.0) + comp.get("prepare_seeds", 0.0)
            + comp.get("prepare_bans", 0.0) + comp.get("run_model", 0.0) + comp.get("sampler", 0.0)
        )
        res["cases"][name] = {
            "batch": raw["batch"],
            "batch_steps": len(raw["per_step"]),
            "aten_per_step": agg["aten"],
            "step_ms": round(T, 4),
            "step_ms_all": agg["raw_step_ms"],
            "calls_per_step": agg["calls"],
            "components_ms": {k: round(v, 4) for k, v in comp.items()},
            "summary": {
                "tensor_side_ms": round(tensor_side, 4),
                "python_ms": round(py, 4),
                "python_share": round(py / T, 4),
                "ceiling_index_all_python_removed": round(T / max(T - py, 1e-9), 4),
                "run_residual_python_ms": round(run_py, 4),
                "sampling_plumbing_ms": round(
                    comp.get("prepare_sample", 0.0) + comp.get("prepare_seeds", 0.0)
                    + comp.get("prepare_bans", 0.0), 4),
                "prepare_decode_python_ms": round(
                    comp.get("prepare_decode", 0.0) - comp.get("todevice", 0.0), 4),
                "block_tables_ms": round(comp.get("block_tables", 0.0), 4),
                "mirror_ms": round(comp.get("mirror", 0.0), 4),
                "schedule_ms": round(comp.get("schedule", 0.0), 4),
                "postprocess_ms": round(comp.get("postprocess", 0.0), 4),
            },
            "per_step_raw": [
                {"step_ms": round(s["step_ms"], 3),
                 "d": {k: round(v, 4) for k, v in s["d"].items()}}
                for s in raw["per_step"]
            ],
        }
    engine.exit()
    text = json.dumps(res, indent=2)
    print(text)
    if args.out:
        Path(args.out).write_text(text + "\n")


if __name__ == "__main__":
    main()

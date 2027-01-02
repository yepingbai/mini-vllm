"""Does glibc allocator tuning move the decode step, or its variance?

The closed doors cover thread count, thread placement, block sizes, LM-head paths and
precision.  Nobody has touched the *allocator*, yet every decode step allocates fresh
output tensors and the harness's per-cell CV (and the 1.08% within-pass per-round SD
measured in docs/ANALYSIS_VARIANCE_BUDGET.md) is exactly the kind of jitter that glibc
arena contention across 8 threads can produce.

The knobs are environment variables that must be set before libc initialises, so each
arm runs in its own subprocess:

  default  -- inherit the caller's environment
  arena1   -- MALLOC_ARENA_MAX=1   (all threads share one arena; no per-thread growth)
  arena4   -- MALLOC_ARENA_MAX=4
  trim0    -- MALLOC_TRIM_THRESHOLD_=-1 (never hand memory back to the kernel)

Each subprocess measures one b8-shaped decode step (four body GEMMs + the 622 MB LM
head, all M=8, through the shipped ``_linear`` path) and reports min / median / SD / CV,
so a mean win and a variance win are separated.

Run: python arena_probe.py --arm arena1 [--steps 24] [--out out.json]
"""

import argparse
import json
import os
import statistics
import time

import torch

from mini_vllm.layers.linear import _linear

ARMS = {
    "default": {},
    "arena1": {"MALLOC_ARENA_MAX": "1"},
    "arena4": {"MALLOC_ARENA_MAX": "4"},
    "trim0": {"MALLOC_TRIM_THRESHOLD_": "-1"},
}

# b8 decode shapes: [out_features, in_features] per layer.
BODY = [(4096, 1024), (6144, 1024), (1024, 3072), (1024, 2048)]
HEAD = (151936, 1024)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", choices=sorted(ARMS), required=True)
    ap.add_argument("--steps", type=int, default=24)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    torch.manual_seed(0)
    weights = [torch.empty(o, i).normal_() for o, i in BODY]
    head = torch.empty(*HEAD).normal_()
    caches = [{} for _ in weights]
    head_cache: dict = {}
    xs = [torch.randn(8, i) for _, i in BODY]
    xhead = torch.randn(8, HEAD[1])

    def step() -> None:
        for x, w, c in zip(xs, weights, caches):
            _linear(x, w, cache=c)
        _linear(xhead, head, cache=head_cache)

    for _ in range(3):  # warm-up: weight plan + first touch
        step()

    times = []
    for _ in range(args.steps):
        t0 = time.perf_counter()
        step()
        times.append((time.perf_counter() - t0) * 1e3)

    med = statistics.median(times)
    sd = statistics.stdev(times)
    result = {
        "arm": args.arm,
        "env": ARMS[args.arm],
        "threads": torch.get_num_threads(),
        "steps": args.steps,
        "step_ms_min": min(times),
        "step_ms_median": med,
        "step_ms_mean": statistics.fmean(times),
        "step_ms_sd": sd,
        "step_ms_cv": sd / statistics.fmean(times),
        "step_ms_p90": sorted(times)[int(0.9 * (len(times) - 1))],
        "step_ms_all": times,
        "loadavg": list(os.getloadavg()),
    }
    print(
        f"{args.arm:8s} min {min(times):.2f} med {med:.2f} cv {result['step_ms_cv']*100:.2f}%"
    )
    if args.out:
        with open(args.out, "w") as fh:
            json.dump(result, fh, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()

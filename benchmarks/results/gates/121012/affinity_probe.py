"""Does confining the 8 intra-op threads to one thread per physical core help?

Nobody has measured thread *placement* on this box; the closed doors cover
thread *count* (8 vs 16 vs 20 vs 24) but never affinity.  The topology is SMT
pairs on adjacent CPUs (``lscpu -e``: CPU 0,1 -> CORE 0, CPU 2,3 -> CORE 1, ...),
so 8 OpenMP workers left to the scheduler across CPUs 0-31 can end up sharing
physical cores while others idle -- which would show up as a memory-bound GEMM
running well below the read wall.

This probe measures one b8-shaped decode step (the four body GEMMs plus the
622 MB LM head, all M=8, all through the shipped ``_linear`` panel path) inside a
process whose affinity mask was chosen by the caller:

  default -- inherit the caller's mask (all 32 CPUs)
  compact -- CPUs 0,2,4,...,14  (8 distinct physical cores, no SMT sibling)
  filled  -- CPUs 0-7           (4 physical cores, both siblings of each)

A process cannot move its already-created worker threads by re-setting the
process mask, so each arm runs in its own subprocess and the driver alternates
them; that is why this file takes a ``--mask`` argument instead of looping.

Run: python affinity_probe.py --mask compact [--steps 16] [--out out.json]
"""

import argparse
import json
import os
import statistics
import time

import torch

from mini_vllm.layers.linear import _linear

MASKS = {
    "default": None,
    "compact": [2 * i for i in range(8)],
    "filled": list(range(8)),
}

# b8 decode shapes: [out_features, in_features] per layer.
BODY = [(4096, 1024), (6144, 1024), (1024, 3072), (1024, 2048)]
HEAD = (151936, 1024)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mask", choices=sorted(MASKS), required=True)
    ap.add_argument("--steps", type=int, default=16)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    before = sorted(os.sched_getaffinity(0))
    mask = MASKS[args.mask]
    if mask is not None:
        os.sched_setaffinity(0, mask)
    after = sorted(os.sched_getaffinity(0))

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

    result = {
        "mask_name": args.mask,
        "affinity_before": before,
        "affinity_after": after,
        "threads": torch.get_num_threads(),
        "steps": args.steps,
        "step_ms_min": min(times),
        "step_ms_median": statistics.median(times),
        "step_ms_all": times,
        "loadavg": list(os.getloadavg()),
    }
    print(f"{args.mask:8s} mask={after} step min {min(times):.2f} ms median {statistics.median(times):.2f} ms")
    if args.out:
        with open(args.out, "w") as fh:
            json.dump(result, fh, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()

"""Is the 023005 LM-head vocab tiling still worth anything on top of shipped code?

023005 proposed ``F.linear`` over 16 MB vocabulary tiles so MKL's B-pack of the
622 MB head stays in L3, and measured 57 -> 35 ms at M=8 in isolation.  It was
rejected only on a noisy ``decode_b8`` CV cell, so it is the one archived
near-miss that looks retryable.

But the shipped code no longer calls ``F.linear`` on the head: ``_linear``
(``mini_vllm/layers/linear.py``) reads the weight as a zero-copy
``[4, 37984, 1024].transpose(1, 2)`` view and batches 4 panel GEMMs into
``torch.bmm``, so there is no MKL B-pack to keep in L3 in the first place.

This script measures the three head paths in one process, interleaved, on the
same 622 MB tensor, so the premise can be checked instead of argued:
  shipped   -- ``_linear(x, W)`` (4-panel bmm, exactly what decode runs)
  tiled     -- the 023005 patch: 16 MB vocabulary tiles of ``F.linear``
  plain     -- one ``F.linear(x, W)`` (what 023005 was measured against)

Run: OMP_NUM_THREADS=8 MKL_NUM_THREADS=8 python head_tile_vs_panel.py
"""

import json
import os
import statistics
import time

import torch
import torch.nn.functional as F

from mini_vllm.layers.linear import _linear

ROWS, HIDDEN = 151936, 1024
TILE_BYTES = 16 << 20
REPS = 5
HEAD_GB = ROWS * HIDDEN * 4 / 1e9


def tiled_linear(x: torch.Tensor, w: torch.Tensor) -> torch.Tensor:
    """The 023005 patch, verbatim in behaviour."""
    tile = max(1, TILE_BYTES // (w.size(1) * w.element_size()))
    if tile >= w.size(0):
        return F.linear(x, w)
    return torch.cat([F.linear(x, w[s : s + tile]) for s in range(0, w.size(0), tile)], dim=-1)


def timed(fn) -> float:
    t0 = time.perf_counter()
    fn()
    return (time.perf_counter() - t0) * 1e3


def main() -> dict:
    torch.manual_seed(0)
    w = torch.empty(ROWS, HIDDEN).normal_()
    cache: dict = {}
    arms = {
        "shipped_linear": lambda x: _linear(x, w, cache=cache),
        "tiled_16mb": lambda x: tiled_linear(x, w),
        "plain_flinear": lambda x: F.linear(x, w),
    }
    out: dict = {
        "rows": ROWS,
        "hidden": HIDDEN,
        "head_gb": HEAD_GB,
        "tile_bytes": TILE_BYTES,
        "threads": torch.get_num_threads(),
        "reps": REPS,
        "cases": {},
        "bandwidth": {},
    }

    # Read ceiling on the same bytes, for a floor to compare against.
    read_ms = []
    for _ in range(3):
        read_ms.append(timed(lambda: torch.sum(w)))
    out["bandwidth"]["sum_read_ms_min"] = min(read_ms)
    out["bandwidth"]["sum_read_gb_s"] = HEAD_GB / (min(read_ms) / 1e3)

    for m in (1, 2, 8):
        x = torch.randn(m, HIDDEN)
        # Warm-up: JIT/first-touch and the ``_linear`` weight plan.
        for name, fn in arms.items():
            fn(x)
        samples = {name: [] for name in arms}
        order = list(arms)
        for rep in range(REPS):
            # Alternate the order so a drift inside the rep cannot favour a fixed arm.
            seq = order if rep % 2 == 0 else order[::-1]
            for name in seq:
                samples[name].append(timed(lambda fn=arms[name]: fn(x)))
        case = {"arm_ms": {}, "bandwidth_gb_s": {}}
        for name, vals in samples.items():
            case["arm_ms"][name] = {"min": min(vals), "median": statistics.median(vals), "all": vals}
            case["bandwidth_gb_s"][name] = HEAD_GB / (min(vals) / 1e3)
        case["shipped_over_tiled"] = case["arm_ms"]["tiled_16mb"]["min"] / case["arm_ms"]["shipped_linear"]["min"]
        case["shipped_over_plain"] = case["arm_ms"]["plain_flinear"]["min"] / case["arm_ms"]["shipped_linear"]["min"]
        # Bitwise: all three must produce the same logits for the shipped check to hold.
        a = arms["shipped_linear"](x)
        b = arms["tiled_16mb"](x)
        c = arms["plain_flinear"](x)
        case["bitwise_shipped_eq_tiled"] = bool(torch.equal(a, b))
        case["maxdiff_shipped_vs_tiled"] = float((a - b).abs().max())
        case["maxdiff_shipped_vs_plain"] = float((a - c).abs().max())
        out["cases"][f"M{m}"] = case

    return out


if __name__ == "__main__":
    result = main()
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "head_tile_vs_panel.json"), "w") as fh:
        json.dump(result, fh, indent=2, sort_keys=True)
    for m, case in result["cases"].items():
        print(
            f"{m}: shipped {case['arm_ms']['shipped_linear']['min']:.2f} ms"
            f" | tiled {case['arm_ms']['tiled_16mb']['min']:.2f} ms"
            f" | plain {case['arm_ms']['plain_flinear']['min']:.2f} ms"
            f" | tiled/shipped {case['shipped_over_tiled']:.3f}"
            f" | plain/shipped {case['shipped_over_plain']:.3f}"
            f" | bitwise(tiled) {case['bitwise_shipped_eq_tiled']}"
        )
    print(f"read ceiling: {result['bandwidth']['sum_read_gb_s']:.1f} GB/s at {result['bandwidth']['sum_read_ms_min']:.2f} ms")

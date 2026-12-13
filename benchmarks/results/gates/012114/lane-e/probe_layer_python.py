"""Read-only probe: python cost of the *model-side* per-step call bodies.

probe_python_share.py attributes everything inside ``run_model`` to the tensor
side, so the python frames of ``mini_vllm/layers/*`` (the ``_linear`` panel
prologue, ``_norm``, the nn.Module ``__call__`` chain) are invisible there.  This
probe prices them on the real weights/shapes of the gate model, out of band:

  A: the repo's wrapper (e.g. ``_linear(x, w, cache=...)``)
  B: the same tensor ops inlined, so only the python prologue differs

min of N, interleaved, then multiplied by the per-step call counts measured by
cProfile (113 ``_linear`` + 113 ``_norm`` + 56 rope per decode step).

Usage: python probe_layer_python.py
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

REPO = Path("/data/home/lucasbai/code/mini-vllm")
GOLDEN = json.loads((REPO / "benchmarks/golden/golden.json").read_text())
MODEL = "/data/home/lucasbai/models/Qwen3-0.6B"
THREADS = 8
ROUNDS = 11

os.environ["OMP_NUM_THREADS"] = str(THREADS)
os.environ["MKL_NUM_THREADS"] = str(THREADS)
os.environ["OPENBLAS_NUM_THREADS"] = str(THREADS)
os.environ["NUMEXPR_NUM_THREADS"] = str(THREADS)
sys.path.insert(0, str(REPO))

import torch  # noqa: E402

torch.set_num_threads(THREADS)
torch.set_num_interop_threads(1)

from mini_vllm import LLMEngine, SamplingParams  # noqa: E402
from mini_vllm.layers import layernorm as ln_mod  # noqa: E402
from mini_vllm.layers import linear as lin_mod  # noqa: E402

pc = time.perf_counter


def case_prompts(name: str) -> list[list[int]]:
    p = GOLDEN["perf_cases"][name]["prompt_token_ids"]
    return [list(t) for t in p] if isinstance(p[0], list) else [list(p)]


def bench_pair(fn_a, fn_b):
    a, b = [], []
    for _ in range(ROUNDS):
        t0 = pc()
        fn_a()
        a.append((pc() - t0) * 1e3)
        t0 = pc()
        fn_b()
        b.append((pc() - t0) * 1e3)
    return min(a), min(b)


def main() -> None:
    engine = LLMEngine(
        MODEL, device="cpu", dtype="float32", max_model_len=2048, max_num_seqs=16,
        max_num_batched_tokens=2048, kvcache_block_size=32, num_kvcache_blocks=256,
        enforce_eager=True, enable_prefix_caching=True,
    )
    for name in ("decode_b1", "decode_b8"):
        engine.generate(case_prompts(name),
                        SamplingParams(temperature=0.0, max_tokens=4, ignore_eos=True),
                        use_tqdm=False)
    model = engine.model_runner.model
    out = {"rounds": ROUNDS}

    # Representative decode-weight shapes taken from the model itself.
    weights = []
    for module in model.modules():
        w = getattr(module, "weight", None)
        if isinstance(w, torch.Tensor) and w.dim() == 2 and w.is_contiguous() and w.numel() > 1_000_000:
            weights.append(w)
    weights = weights[-4:]  # down_proj / gate_up / qkv / head-ish
    lin_rows = []
    for w in weights:
        for rows in (1, 8):
            x = torch.empty(rows, w.size(1), dtype=torch.float32)
            x.normal_()
            cache: dict = {}
            plan = lin_mod._panel_plan(w, None)
            if plan is None:
                continue
            n_panels, wp, out_features = plan
            lin_mod._linear(x, w, None, cache)  # warm the plan cache

            def a(x=x, w=w, cache=cache):
                lin_mod._linear(x, w, None, cache)

            def b(x=x, wp=wp, n_panels=n_panels, out_features=out_features, rows=rows):
                o = torch.bmm(x.expand(n_panels, -1, -1), wp)
                o = o.transpose(0, 1).reshape(rows, out_features)
                return o[:rows]

            ta, tb = bench_pair(a, b)
            lin_rows.append({"shape": [rows, w.size(0), w.size(1)],
                             "wrapper_ms": ta, "inlined_ms": tb,
                             "python_us": (ta - tb) * 1e3})
    out["linear"] = lin_rows

    # _norm: the whole body is two aten ops; the wrapper adds the call frame.
    x = torch.empty(8, 1024, dtype=torch.float32)
    x.normal_()

    def a_norm(x=x):
        ln_mod._norm(x, 1e-6)

    def b_norm(x=x):
        v = x.pow(2).mean(dim=-1, keepdim=True)
        return x * torch.rsqrt(v + 1e-6)

    ta, tb = bench_pair(a_norm, b_norm)
    out["norm"] = {"wrapper_ms": ta, "inlined_ms": tb, "python_us": (ta - tb) * 1e3}

    engine.exit()
    text = json.dumps(out, indent=2)
    print(text)
    Path("/data/home/lucasbai/dsh_output/012114/lane-e/layer_python.json").write_text(text + "\n")


if __name__ == "__main__":
    main()

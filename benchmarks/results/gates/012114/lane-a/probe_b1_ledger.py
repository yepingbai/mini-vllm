"""Read-only, interleaved probe for lane A (scheduling/batching + b1 step budget).

Only paired/interleaved ratios are reported: the host is shared, so absolute ms
are not portable across windows.  Arms are timed in mirrored order (A..H, H..A)
so slow drift is not attributed to one arm.

Arms
  A  body decode GEMM ensemble, shipped code: 28 layers x 4 `_linear` (panel 8 bmm)
  B  pure read of the exact same body bytes (`torch.sum` per weight)
  C  LM head decode GEMM, shipped code (`_linear`, 4 panels @ 151936x1024)
  D  pure read of the head bytes
  E  attention + KV store block, shipped `Attention.forward`, b1 geometry, 28 layers
  F  small-op block (norms, qk_norm, rope, silu) 28 layers, shipped modules
  G  body GEMM with panel 16 (in-process monkeypatch, no file writes)
  H  pure read of the whole 2.3839 GB weight stream in one arm

Run with PYTHONDONTWRITEBYTECODE=1.  Nothing under the repo is written.
"""

import json
import os
import statistics
import sys
import time

os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
sys.path.insert(0, "/data/home/lucasbai/code/mini-vllm")

import torch  # noqa: E402

from mini_vllm.layers import linear as linear_mod  # noqa: E402
from mini_vllm.layers.activation import SiluAndMul  # noqa: E402
from mini_vllm.layers.attention import Attention  # noqa: E402
from mini_vllm.layers.layernorm import RMSNorm  # noqa: E402
from mini_vllm.layers.linear import _linear  # noqa: E402
from mini_vllm.layers.rotary_embedding import get_rope  # noqa: E402
from mini_vllm.utils.context import reset_context, set_context  # noqa: E402

torch.set_num_threads(8)
torch.manual_seed(0)

HIDDEN = 1024
INTER = 3072
LAYERS = 28
VOCAB = 151936
HEADS = 16
KV_HEADS = 8
HEAD_DIM = 128
BLOCK = 32
CTX_LEN = 160
NBLOCKS = 64

GB = 1e9

# ------------------------------------------------------------------ weights
# Shapes/order are exactly the shipped decode shapes; content does not affect
# the read stream, but fp32 contiguous weights keep the layout identical.
shapes = [
    (HEADS * HEAD_DIM + 2 * KV_HEADS * HEAD_DIM, HIDDEN),  # qkv_proj
    (2 * INTER, HIDDEN),                                    # gate_up_proj
    (HIDDEN, HEADS * HEAD_DIM),                             # o_proj
    (HIDDEN, INTER),                                        # down_proj
]
body = [[torch.randn(*s) for s in shapes] for _ in range(LAYERS)]
head_w = torch.randn(VOCAB, HIDDEN)
body_bytes = sum(t.numel() for ws in body for t in ws) * 4
head_bytes = head_w.numel() * 4
total_bytes = body_bytes + head_bytes

# ------------------------------------------------------------------ context
k_cache = torch.zeros(NBLOCKS, BLOCK, KV_HEADS, HEAD_DIM)
v_cache = torch.zeros(NBLOCKS, BLOCK, KV_HEADS, HEAD_DIM)
block_tables = torch.tensor([[0, 1, 2, 3, 4]], dtype=torch.int32)
slot_mapping = torch.tensor([159], dtype=torch.int32)
context_lens = torch.tensor([CTX_LEN], dtype=torch.int32)
attn_modules = [Attention(HEADS, HEAD_DIM, HEAD_DIM ** -0.5, KV_HEADS) for _ in range(LAYERS)]
for m in attn_modules:
    m.k_cache = k_cache
    m.v_cache = v_cache

# ------------------------------------------------------------------ small ops
norms = [RMSNorm(HIDDEN) for _ in range(LAYERS)]
qk_norms = [(RMSNorm(HEAD_DIM), RMSNorm(HEAD_DIM)) for _ in range(LAYERS)]
rope = get_rope(HEAD_DIM, HEAD_DIM, 4096, 1000000)
silu = SiluAndMul()
hidden = torch.randn(1, HIDDEN)
residual = torch.randn(1, HIDDEN)
q_in = torch.randn(1, HEADS, HEAD_DIM)
k_in = torch.randn(1, KV_HEADS, HEAD_DIM)
gate_up = torch.randn(1, 2 * INTER)
positions = torch.tensor([CTX_LEN - 1], dtype=torch.int64)

caches8 = [{} for _ in range(LAYERS)]
caches16 = [{} for _ in range(LAYERS)]
x1 = torch.randn(1, HIDDEN)
xo = torch.randn(1, HEADS * HEAD_DIM)


def body_gemm(caches):
    """Exactly the four decode linears of one layer, shipped `_linear` path."""
    for i in range(LAYERS):
        c = caches[i]
        _linear(x1, body[i][0], None, c)       # qkv_proj  [4096, 1024]
        _linear(xo, body[i][2], None, c)       # o_proj    [1024, 2048]
        b = _linear(x1, body[i][1], None, c)   # gate_up   [6144, 1024]
        g = silu.forward(b)
        _linear(g, body[i][3], None, c)        # down_proj [1024, 3072]


def body_read():
    s = 0.0
    for i in range(LAYERS):
        for t in body[i]:
            s += float(t.sum())
    return s


def head_gemm():
    return _linear(x1, head_w)


def head_read():
    return float(head_w.sum())


def attn_block():
    for i in range(LAYERS):
        set_context(
            False,
            slot_mapping=slot_mapping,
            context_lens=context_lens,
            block_tables=block_tables,
        )
        attn_modules[i].forward(q_in.clone(), k_in.clone(), k_in.clone())
    reset_context()


def small_ops():
    h = hidden
    r = residual
    for i in range(LAYERS):
        h, r = norms[i].forward(h, r)
        q = qk_norms[i][0].forward(q_in)
        k = qk_norms[i][1].forward(k_in)
        q, k = rope.forward(positions, q, k)
        g = silu.forward(gate_up)
        h = h + g[:, :HIDDEN]


def total_read():
    s = body_read()
    s += head_read()
    return s


def timed(fn, reps=3):
    best = float("inf")
    for _ in range(reps):
        t0 = time.perf_counter()
        fn()
        best = min(best, time.perf_counter() - t0)
    return best * 1e3


def sweep(n=9):
    samples = {k: [] for k in "ABCDEFGH"}
    order = list("ABCDEFGH")
    for cycle in range(n):
        seq = order if cycle % 2 == 0 else list(reversed(order))
        for arm in seq:
            if arm == "A":
                t = timed(lambda: body_gemm(caches8), reps=1)
            elif arm == "B":
                t = timed(body_read, reps=1)
            elif arm == "C":
                t = timed(head_gemm, reps=1)
            elif arm == "D":
                t = timed(head_read, reps=1)
            elif arm == "E":
                t = timed(attn_block, reps=1)
            elif arm == "F":
                t = timed(small_ops, reps=1)
            elif arm == "G":
                t = timed(lambda: body_gemm(caches16), reps=1)
            else:
                t = timed(total_read, reps=1)
            samples[arm].append(t)
    return samples


def main():
    # warm every arm once (plan caches, page faults, allocator)
    body_gemm(caches8)
    body_read()
    head_gemm()
    head_read()
    attn_block()
    small_ops()
    linear_mod._BMM_PANELS = 16
    body_gemm(caches16)
    linear_mod._BMM_PANELS = 8
    total_read()

    t0 = time.perf_counter()
    samples = sweep(9)
    wall = time.perf_counter() - t0

    mins = {k: min(v) for k, v in samples.items()}
    meds = {k: statistics.median(v) for k, v in samples.items()}
    paired = {
        "body_gemm_over_read": [a / b for a, b in zip(samples["A"], samples["B"])],
        "head_gemm_over_read": [c / d for c, d in zip(samples["C"], samples["D"])],
        "panel16_over_panel8": [g / a for g, a in zip(samples["G"], samples["A"])],
        "attn_over_body_gemm": [e / a for e, a in zip(samples["E"], samples["A"])],
        "smallops_over_body_gemm": [f / a for f, a in zip(samples["F"], samples["A"])],
    }

    out = {
        "threads": torch.get_num_threads(),
        "loadavg": os.getloadavg(),
        "wall_s": wall,
        "cycles": 9,
        "bytes": {"body": body_bytes, "head": head_bytes, "total": total_bytes},
        "arms_ms_min": mins,
        "arms_ms_median": meds,
        "arms_gbs_min": {
            "body_read": body_bytes / (mins["B"] / 1e3) / GB,
            "body_gemm": body_bytes / (mins["A"] / 1e3) / GB,
            "head_read": head_bytes / (mins["D"] / 1e3) / GB,
            "head_gemm": head_bytes / (mins["C"] / 1e3) / GB,
            "total_read": total_bytes / (mins["H"] / 1e3) / GB,
        },
        "paired_ratios": {k: {"min": min(v), "median": statistics.median(v)} for k, v in paired.items()},
        "raw_samples_ms": samples,
    }
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()

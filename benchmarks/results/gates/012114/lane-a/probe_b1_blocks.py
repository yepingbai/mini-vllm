"""Probe 2: decompose the two remaining non-GEMM b1 blocks against a paired anchor.

All arms are timed in mirrored order and reported as a paired ratio to arm A
(the body decode GEMM ensemble) so the shares are portable across windows even
though absolute ms are not.  Read-only; nothing under the repo is written.
"""

import json
import os
import statistics
import sys
import time

os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
sys.path.insert(0, "/data/home/lucasbai/code/mini-vllm")

import torch  # noqa: E402

from mini_vllm.layers import attention as attn_mod  # noqa: E402
from mini_vllm.layers.activation import SiluAndMul  # noqa: E402
from mini_vllm.layers.layernorm import RMSNorm  # noqa: E402
from mini_vllm.layers.linear import _linear  # noqa: E402
from mini_vllm.layers.rotary_embedding import get_rope  # noqa: E402
from mini_vllm.utils.context import reset_context, set_context  # noqa: E402

torch.set_num_threads(8)
torch.manual_seed(0)

HIDDEN, INTER, LAYERS, VOCAB = 1024, 3072, 28, 151936
HEADS, KV_HEADS, HEAD_DIM, BLOCK, CTX_LEN, NBLOCKS = 16, 8, 128, 32, 160, 64

shapes = [
    (HEADS * HEAD_DIM + 2 * KV_HEADS * HEAD_DIM, HIDDEN),
    (2 * INTER, HIDDEN),
    (HIDDEN, HEADS * HEAD_DIM),
    (HIDDEN, INTER),
]
body = [[torch.randn(*s) for s in shapes] for _ in range(LAYERS)]
head_w = torch.randn(VOCAB, HIDDEN)
body_bytes = sum(t.numel() for ws in body for t in ws) * 4
total_bytes = body_bytes + head_w.numel() * 4

x1 = torch.randn(1, HIDDEN)
xo = torch.randn(1, HEADS * HEAD_DIM)
caches = [{} for _ in range(LAYERS)]
silu = SiluAndMul()

k_cache = torch.zeros(NBLOCKS, BLOCK, KV_HEADS, HEAD_DIM)
v_cache = torch.zeros(NBLOCKS, BLOCK, KV_HEADS, HEAD_DIM)
block_tables = torch.tensor([[0, 1, 2, 3, 4]], dtype=torch.int32)
slot_mapping = torch.tensor([159], dtype=torch.int32)
context_lens = torch.tensor([CTX_LEN], dtype=torch.int32)
q_in = torch.randn(1, HEADS, HEAD_DIM)
kv_in = torch.randn(1, KV_HEADS, HEAD_DIM)
block_ids = block_tables[0].tolist()
scale = HEAD_DIM ** -0.5

norms = [RMSNorm(HIDDEN) for _ in range(LAYERS)]
qk = [(RMSNorm(HEAD_DIM), RMSNorm(HEAD_DIM)) for _ in range(LAYERS)]
rope = get_rope(HEAD_DIM, HEAD_DIM, 4096, 1000000)
positions = torch.tensor([CTX_LEN - 1], dtype=torch.int64)
hidden = torch.randn(1, HIDDEN)
residual = torch.randn(1, HIDDEN)
gate_up = torch.randn(1, 2 * INTER)


def body_gemm():
    for i in range(LAYERS):
        c = caches[i]
        _linear(x1, body[i][0], None, c)
        _linear(xo, body[i][2], None, c)
        b = _linear(x1, body[i][1], None, c)
        _linear(silu.forward(b), body[i][3], None, c)


def e_full():
    for _ in range(LAYERS):
        set_context(False, slot_mapping=slot_mapping, context_lens=context_lens, block_tables=block_tables)
        attn_mod._store_kvcache_torch(kv_in, kv_in, k_cache, v_cache, slot_mapping)
        cached = attn_mod._cache_view(k_cache, v_cache, block_ids, CTX_LEN)
        k_i, v_i = cached
        attn_mod._sdpa(
            q_in[0:1].transpose(0, 1).unsqueeze(0),
            k_i.transpose(0, 1).unsqueeze(0),
            v_i.transpose(0, 1).unsqueeze(0),
            scale=scale,
        )
    reset_context()


def e_store():
    for _ in range(LAYERS):
        attn_mod._store_kvcache_torch(kv_in, kv_in, k_cache, v_cache, slot_mapping)


def e_sdpa():
    for _ in range(LAYERS):
        k_i, v_i = attn_mod._cache_view(k_cache, v_cache, block_ids, CTX_LEN)
        attn_mod._sdpa(
            q_in[0:1].transpose(0, 1).unsqueeze(0),
            k_i.transpose(0, 1).unsqueeze(0),
            v_i.transpose(0, 1).unsqueeze(0),
            scale=scale,
        )


def f_norm():
    h, r = hidden, residual
    for i in range(LAYERS):
        h, r = norms[i].forward(h, r)


def f_qk():
    for i in range(LAYERS):
        qk[i][0].forward(q_in)
        qk[i][1].forward(kv_in)


def f_rope():
    for _ in range(LAYERS):
        rope.forward(positions, q_in, kv_in)


def f_silu():
    for _ in range(LAYERS):
        silu.forward(gate_up)


def h_read():
    s = 0.0
    for i in range(LAYERS):
        for t in body[i]:
            s += float(t.sum())
    s += float(head_w.sum())
    return s


ARMS = {
    "A_body_gemm": body_gemm,
    "E_full": e_full,
    "E_store": e_store,
    "E_sdpa": e_sdpa,
    "F_norm": f_norm,
    "F_qk": f_qk,
    "F_rope": f_rope,
    "F_silu": f_silu,
    "H_read": h_read,
}
ORDER = list(ARMS)


def timeit(fn):
    t0 = time.perf_counter()
    fn()
    return (time.perf_counter() - t0) * 1e3


def main():
    for fn in ARMS.values():
        fn()  # warm: plan caches, page faults
    samples = {k: [] for k in ORDER}
    for cycle in range(9):
        seq = ORDER if cycle % 2 == 0 else list(reversed(ORDER))
        for name in seq:
            samples[name].append(timeit(ARMS[name]))
    a_min = min(samples["A_body_gemm"])
    out = {
        "loadavg": os.getloadavg(),
        "bytes": {"body": body_bytes, "total": total_bytes},
        "arms_ms_min": {k: min(v) for k, v in samples.items()},
        "arms_ms_median": {k: statistics.median(v) for k, v in samples.items()},
        "share_of_body_gemm_min": {k: min(v) / a_min for k, v in samples.items()},
        "paired_ratio_vs_body_gemm_median": {
            k: statistics.median([x / a for x, a in zip(v, samples["A_body_gemm"])])
            for k, v in samples.items()
        },
        "body_read_gbs": body_bytes / (min(samples["H_read"]) / 1e3) / 1e9,
        "raw": samples,
    }
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()

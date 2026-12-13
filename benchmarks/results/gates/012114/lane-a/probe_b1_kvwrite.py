"""Probe 3: split the b1 KV-write block into its cast and scatter halves.

Last surviving (not previously measured-closed) single-variable candidate for
lane A, priced against the body-GEMM anchor so the share is portable.
"""

import json
import os
import statistics
import sys
import time

os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
sys.path.insert(0, "/data/home/lucasbai/code/mini-vllm")

import torch  # noqa: E402

from mini_vllm.layers.activation import SiluAndMul  # noqa: E402
from mini_vllm.layers.linear import _linear  # noqa: E402

torch.set_num_threads(8)
torch.manual_seed(0)
HIDDEN, INTER, LAYERS, HEADS, KV_HEADS, HEAD_DIM = 1024, 3072, 28, 16, 8, 128
shapes = [(HEADS * HEAD_DIM + 2 * KV_HEADS * HEAD_DIM, HIDDEN), (2 * INTER, HIDDEN),
          (HIDDEN, HEADS * HEAD_DIM), (HIDDEN, INTER)]
body = [[torch.randn(*s) for s in shapes] for _ in range(LAYERS)]
x1, xo = torch.randn(1, HIDDEN), torch.randn(1, HEADS * HEAD_DIM)
caches = [{} for _ in range(LAYERS)]
silu = SiluAndMul()

NBLOCKS, BLOCK, CTX_LEN = 64, 32, 160
k_cache = torch.zeros(NBLOCKS, BLOCK, KV_HEADS, HEAD_DIM)
v_cache = torch.zeros(NBLOCKS, BLOCK, KV_HEADS, HEAD_DIM)
slot32 = torch.tensor([159], dtype=torch.int32)
key = torch.randn(1, KV_HEADS, HEAD_DIM)
flat_k = k_cache.view(-1, KV_HEADS, HEAD_DIM)
flat_v = v_cache.view(-1, KV_HEADS, HEAD_DIM)
slot64 = slot32.to(torch.long)


def body_gemm():
    for i in range(LAYERS):
        c = caches[i]
        _linear(x1, body[i][0], None, c)
        _linear(xo, body[i][2], None, c)
        b = _linear(x1, body[i][1], None, c)
        _linear(silu.forward(b), body[i][3], None, c)


def casts():
    for _ in range(LAYERS):
        slot32.to(torch.long)


def scatters():
    for _ in range(LAYERS):
        flat_k.index_copy_(0, slot64, key)
        flat_v.index_copy_(0, slot64, key)


ARMS = {"A_body_gemm": body_gemm, "cast_x28": casts, "scatter_x56": scatters}
ORDER = list(ARMS)


def timeit(fn):
    t0 = time.perf_counter()
    fn()
    return (time.perf_counter() - t0) * 1e3


def main():
    for fn in ARMS.values():
        fn()
    samples = {k: [] for k in ORDER}
    for cycle in range(11):
        seq = ORDER if cycle % 2 == 0 else list(reversed(ORDER))
        for name in seq:
            samples[name].append(timeit(ARMS[name]))
    a = min(samples["A_body_gemm"])
    print(json.dumps({
        "loadavg": os.getloadavg(),
        "arms_ms_min": {k: min(v) for k, v in samples.items()},
        "arms_ms_median": {k: statistics.median(v) for k, v in samples.items()},
        "share_of_body_gemm_min": {k: min(v) / a for k, v in samples.items()},
        "raw": samples,
    }, indent=2))


if __name__ == "__main__":
    main()

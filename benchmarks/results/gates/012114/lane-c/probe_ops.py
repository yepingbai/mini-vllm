"""Read-only op pricing for the prefill_512 shape on the gate host.

Prices each op family of one prefill_512 forward (Qwen3-0.6B, fp32, CPU)
at several intra-op widths so the wall can be attributed without a profiler.

Run:  PYTHONDONTWRITEBYTECODE=1 python probe_ops.py --out ops.json
"""
import argparse
import json
import os
import statistics
import time

p = argparse.ArgumentParser()
p.add_argument("--out", default="ops.json")
p.add_argument("--widths", default="8,16,20,24,28,32")
p.add_argument("--reps", type=int, default=5)
a = p.parse_args()

os.environ["OMP_NUM_THREADS"] = "24"
os.environ["MKL_NUM_THREADS"] = "24"
os.environ["OPENBLAS_NUM_THREADS"] = "24"
os.environ["NUMEXPR_NUM_THREADS"] = "24"

import torch
import torch.nn.functional as F

torch.set_num_threads(8)

T = 512
H = 1024
INTER = 3072
NH, NKV, HD = 16, 8, 128
LAYERS = 28
VOCAB = 151936


def bench(fn, reps):
    fn()
    fn()
    ts = []
    for _ in range(reps):
        t0 = time.perf_counter()
        fn()
        ts.append((time.perf_counter() - t0) * 1e3)
    return min(ts), statistics.median(ts)


def make(width):
    torch.manual_seed(0)
    w_qkv = torch.randn((NH + 2 * NKV) * HD, H)
    w_o = torch.randn(H, NH * HD)
    w_gu = torch.randn(2 * INTER, H)
    w_down = torch.randn(H, INTER)
    w_head = torch.randn(VOCAB, H)
    x = torch.randn(T, H)
    h = torch.randn(T, H)
    inter = torch.randn(T, INTER)
    xo = torch.randn(T, NH * HD)
    gu = torch.randn(T, 2 * INTER)
    q = torch.randn(1, NH, T, HD)
    k = torch.randn(1, NKV, T, HD)
    v = torch.randn(1, NKV, T, HD)
    kc = torch.randn(4 * 256, NKV, HD)
    vc = torch.randn_like(kc)
    slots = torch.arange(T, dtype=torch.long)
    w1 = torch.randn(T, H)
    wsmall = torch.randn(HD)
    cos = torch.randn(T, 64)
    sin = torch.randn(T, 64)
    return dict(
        w_qkv=w_qkv, w_o=w_o, w_gu=w_gu, w_down=w_down, w_head=w_head,
        x=x, h=h, inter=inter, xo=xo, gu=gu, q=q, k=k, v=v, kc=kc, vc=vc, slots=slots,
        w1=w1, wsmall=wsmall, cos=cos, sin=sin,
    )


OPS = {}


def add(name, fn, reps, per_layer=False, note=""):
    mn, med = bench(fn, reps)
    OPS[name] = dict(min_ms=mn, median_ms=med, per_layer=per_layer, note=note)


out = {"shape": dict(T=T, H=H, INTER=INTER, NH=NH, NKV=NKV, HD=HD, LAYERS=LAYERS, VOCAB=VOCAB),
       "widths": {}}

for width in [int(x) for x in a.widths.split(",")]:
    torch.set_num_threads(width)
    d = make(width)
    ops = {}
    OPS = ops
    reps = max(2, a.reps - (2 if width not in (16, 24) else 0))
    add("qkv_mm_512x1024x4096", lambda: F.linear(d["x"], d["w_qkv"]), reps)
    add("o_mm_512x2048x1024", lambda: F.linear(d["xo"], d["w_o"]), reps)
    add("gate_up_mm_512x1024x6144", lambda: F.linear(d["x"], d["w_gu"]), reps)
    add("down_mm_512x3072x1024", lambda: F.linear(d["inter"], d["w_down"]), reps)
    add("head_mm_1x1024x151936", lambda: F.linear(d["h"][:1], d["w_head"]), reps)
    add("sdpa_512_causal_gqa",
        lambda: F.scaled_dot_product_attention(d["q"], d["k"], d["v"], is_causal=True, enable_gqa=True), reps)
    add("sdpa_512_causal_gqa_noscale0",
        lambda: F.scaled_dot_product_attention(d["q"], d["k"], d["v"], is_causal=True, enable_gqa=True, scale=HD ** -0.5), reps)
    add("sdpa_512_causal_nogqa",
        lambda: F.scaled_dot_product_attention(d["q"], d["k"].repeat_interleave(2, 1).contiguous(),
                                               d["v"].repeat_interleave(2, 1).contiguous(), is_causal=True), reps)
    add("store_kvcache_index_copy_512", lambda: (
        d["kc"].view(-1, NKV, HD).index_copy_(0, d["slots"], d["k"].transpose(1,2)[0]),
        d["vc"].view(-1, NKV, HD).index_copy_(0, d["slots"], d["v"].transpose(1,2)[0])), reps)
    add("store_kvcache_slice_copy_512", lambda: (
        d["kc"].view(-1, NKV, HD)[:T].copy_(d["k"].transpose(1,2)[0]),
        d["vc"].view(-1, NKV, HD)[:T].copy_(d["v"].transpose(1,2)[0])), reps)
    add("rmsnorm_512x1024",
        lambda: d["w1"] * torch.rsqrt(d["w1"].pow(2).mean(-1, keepdim=True) + 1e-6) * d["w1"][:1], reps)
    add("residual_add_512x1024", lambda: d["w1"] + d["w1"], reps)
    add("rope_512_16h",
        lambda: (torch.cat((d["q"][..., :64] * d["cos"] - d["q"][..., 64:] * d["sin"],
                            d["q"][..., 64:] * d["cos"] + d["q"][..., :64] * d["sin"]), -1)), reps)
    add("embed_512_lookup", lambda: F.embedding(d["slots"], d["w_head"]), reps)
    add("silu_mul_512x6144",
        lambda: F.silu(d["w_gu"][:, :INTER] if False else d["h"]) * d["h"], reps)
    # GEMM total for one layer / 28 layers, from the four body GEMMs
    layer = (ops["qkv_mm_512x1024x4096"]["min_ms"] + ops["o_mm_512x2048x1024"]["min_ms"]
             + ops["gate_up_mm_512x1024x6144"]["min_ms"] + ops["down_mm_512x3072x1024"]["min_ms"])
    ops["_derived"] = dict(
        gemm_one_layer_ms=layer,
        gemm_28_layers_ms=layer * LAYERS,
        body_flops_gflop=2 * T * (H * (NH + 2 * NKV) * HD + (NH * HD) * H + H * 2 * INTER + INTER * H) * LAYERS / 1e9,
        gemm_gflops=2 * T * (H * (NH + 2 * NKV) * HD + (NH * HD) * H + H * 2 * INTER + INTER * H) * LAYERS / 1e9 / (layer * LAYERS / 1e3),
        sdpa_28_ms=ops["sdpa_512_causal_gqa"]["min_ms"] * LAYERS,
        store_28_ms=ops["store_kvcache_index_copy_512"]["min_ms"] * LAYERS,
        head_ms=ops["head_mm_1x1024x151936"]["min_ms"],
    )
    out["widths"][str(width)] = ops
    print(f"width {width}: gemm/layer {layer:.2f} ms  28L {layer*LAYERS:.1f} ms "
          f"({ops['_derived']['gemm_gflops']:.0f} GFLOP/s)  sdpa 28L {ops['_derived']['sdpa_28_ms']:.1f} ms "
          f"store 28L {ops['_derived']['store_28_ms']:.1f} ms  head {ops['_derived']['head_ms']:.2f} ms")

with open(a.out, "w") as f:
    json.dump(out, f, indent=1)
print("wrote", a.out)

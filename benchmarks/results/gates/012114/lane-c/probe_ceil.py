"""Is the prefill body GEMM (67-77% of ttft) at this box's sgemm ceiling?

Read-only.  Isolated real-weight shapes, 24 threads (the shipped prefill width).
Also tests merged-operand and M-chunking variants of the two same-input GEMMs.
"""
import json
import os
import statistics
import sys
import time

for k in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[k] = "8"
sys.path.insert(0, "/data/home/lucasbai/code/mini-vllm")
import torch  # noqa: E402
import torch.nn.functional as F  # noqa: E402
from safetensors import safe_open  # noqa: E402

torch.set_num_threads(24)
torch.set_num_interop_threads(1)
W = "/data/home/lucasbai/models/Qwen3-0.6B/model.safetensors"
f = safe_open(W, "pt")
keys = list(f.keys())
print(len(keys), "tensors")


def get(n):
    # the checkpoint stores bf16; the loader widens to the configured float32
    return f.get_tensor(n).to(torch.float32)


x = torch.randn(512, 1024)
xo = torch.randn(512, 2048)
xi = torch.randn(512, 3072)
# the shipped modules fuse q/k/v and gate/up at load; rebuild that exact layout
w_qkv = torch.cat([get("model.layers.0.self_attn.q_proj.weight"),
                   get("model.layers.0.self_attn.k_proj.weight"),
                   get("model.layers.0.self_attn.v_proj.weight")], 0).contiguous()
w_o = get("model.layers.0.self_attn.o_proj.weight")
w_gu = torch.cat([get("model.layers.0.mlp.gate_proj.weight"),
                  get("model.layers.0.mlp.up_proj.weight")], 0).contiguous()
w_dn = get("model.layers.0.mlp.down_proj.weight")
for n, w in (("qkv", w_qkv), ("o_proj", w_o), ("gate_up", w_gu), ("down", w_dn)):
    print(n, tuple(w.shape), w.dtype, w.stride())
w_cat = torch.cat([w_qkv, w_gu], 0).contiguous()


def med(fn, n=5):
    fn(); fn()
    ts = []
    for _ in range(n):
        t = time.perf_counter(); fn(); ts.append((time.perf_counter() - t) * 1e3)
    return statistics.median(ts), min(ts)


def flops(m, k, n):
    return 2 * m * k * n


def run(name, fn, fl):
    m, lo = med(fn)
    print(f"  {name:26s} med {m:7.2f} ms  min {lo:7.2f}  {fl / (m / 1e3) / 1e9:6.0f} GFLOP/s")
    return dict(median_ms=m, min_ms=lo, gflops=fl / (m / 1e3) / 1e9)


out = {}
out["layer_gemms"] = {}
out["layer_gemms"]["qkv_4096"] = run("qkv [512,1024]x[4096,1024]", lambda: F.linear(x, w_qkv), flops(512, 1024, 4096))
out["layer_gemms"]["o_1024"] = run("o   [512,2048]x[1024,2048]", lambda: F.linear(xo, w_o), flops(512, 2048, 1024))
out["layer_gemms"]["gate_up_6144"] = run("gate_up [512,1024]x[6144,1024]", lambda: F.linear(x, w_gu), flops(512, 1024, 6144))
out["layer_gemms"]["down_1024"] = run("down [512,3072]x[1024,3072]", lambda: F.linear(xi, w_dn), flops(512, 3072, 1024))
base = sum(v["median_ms"] for v in out["layer_gemms"].values())
print(f"  per-layer GEMM sum {base:.2f} ms -> 28 layers {base * 28:.1f} ms")
out["per_layer_sum_ms"] = base
out["x28_ms"] = base * 28

print("--- variants of the two same-input GEMMs ---")
out["variants"] = {}
pair = out["layer_gemms"]["qkv_4096"]["median_ms"] + out["layer_gemms"]["gate_up_6144"]["median_ms"]
print(f"  separate qkv+gate_up      {pair:7.2f} ms")
out["variants"]["separate_pair_ms"] = pair
v = run("merged N=10240", lambda: F.linear(x, w_cat), flops(512, 1024, 10240))
out["variants"]["merged"] = v
out["variants"]["merged_vs_separate"] = pair / v["median_ms"]
v = run("merged matmul(x, w.t())", lambda: torch.matmul(x, w_cat.t()), flops(512, 1024, 10240))
out["variants"]["merged_matmul_t"] = v


def chunked():
    a = F.linear(x[:256], w_cat)
    b = F.linear(x[256:], w_cat)
    return a, b


v = run("merged M-chunk 2x256", chunked, flops(512, 1024, 10240))
out["variants"]["merged_chunk2"] = v


def panel4():
    return torch.cat([F.linear(x, w_cat[i::4]) for i in range(4)], 1)


print("--- raw sgemm ceiling, square-ish ---")
out["ceiling"] = {}
for (m, k, n) in ((512, 1024, 1024), (1024, 1024, 1024), (512, 4096, 4096), (1024, 4096, 4096),
                  (512, 1024, 16384), (2048, 2048, 2048), (512, 2048, 8192)):
    a_ = torch.randn(m, k); b_ = torch.randn(n, k)
    key = f"m{m}k{k}n{n}"
    out["ceiling"][key] = run(f"[{m},{k}]x[{n},{k}]", lambda a_=a_, b_=b_: F.linear(a_, b_), flops(m, k, n))

print("--- elementwise glue, isolated (per-layer counts) ---")
D, T = 1024, 512


def norm5():
    var = x.pow(2).mean(-1, keepdim=True)
    return x * torch.rsqrt(var + 1e-6)


def norm_fused():
    return F.rms_norm(x, (D,), None, 1e-6)


out["glue"] = {}
out["glue"]["norm_mul_scalar_add"] = run("norm 512x1024 as-shipped", norm5, 0)
out["glue"]["norm_fused"] = run("norm 512x1024 F.rms_norm", norm_fused, 0)
bn = med(norm5)[0]; bf = med(norm_fused)[0]
print(f"  bit-exact? {torch.equal(norm5(), norm_fused())}  max|d| {(norm5()-norm_fused()).abs().max().item():.3e}"
      f"  speed {bn / bf:.3f}x")
out["glue"]["norm_bitexact"] = bool(torch.equal(norm5(), norm_fused()))
out["glue"]["norm_speed"] = bn / bf

q = torch.randn(T, 16, 128)
half = q.chunk(2, -1)
cos = torch.randn(T, 1, 64); sin = torch.randn(T, 1, 64)


def rope_cat():
    x1, x2 = q.chunk(2, -1)
    return torch.cat([x1 * cos - x2 * sin, x2 * cos + x1 * sin], dim=-1)


out["glue"]["rope_cat"] = run("rope 512x16x128 cat", rope_cat, 0)

out["loadavg"] = open("/proc/loadavg").read().strip()
json.dump(out, open("/data/home/lucasbai/dsh_output/012114/lane-c/ceil.json", "w"), indent=1)
print("wrote ceil.json", out["loadavg"])

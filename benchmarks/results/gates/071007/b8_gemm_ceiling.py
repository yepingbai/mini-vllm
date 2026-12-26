"""b8 is 70% GEMM at ~93-100% of the panel-bmm plateau -- so can the plateau itself move?

b8_breakdown.json: step 101.3 ms = 54.3 ms linear (7.05 GFLOP -> 129.6 GFLOP/s) + 17.2 ms head
(2.49 GFLOP -> 145 GFLOP/s) + 29.7 ms non-GEMM.  The shipped path parallelises over 8 weight panels,
so 16 threads cannot be used on an M=8 gemm -- which explains 045010's null (16 threads 1.2% worse).
Untested cell: more threads *with* a kernel that can use them (MKL sgemm parallelises over N, not panels).
Isolated same-process interleaved probe; if it wins, it still needs an in-situ round before construction.
"""
import json, os, sys, time
os.environ["OMP_NUM_THREADS"] = "8"; os.environ["MKL_NUM_THREADS"] = "8"
sys.path.insert(0, os.getcwd())
import torch
torch.set_grad_enabled(False)
import mini_vllm.layers.linear as LIN

M = 8
SHAPES = {"qkv_1024x3072": (1024, 3072), "mlp_gate_up_1024x6144": (1024, 6144),
          "o_proj_2048x1024": (2048, 1024), "down_6144x1024": (6144, 1024),
          "head_1024x151936": (1024, 151936)}
def bench(fn, n=30, reps=5):
    for _ in range(3): fn()
    best = 1e9
    for _ in range(reps):
        t0 = time.perf_counter()
        for _ in range(n): fn()
        best = min(best, (time.perf_counter() - t0) / n)
    return best

out = {"cycle": "071007", "M": M, "method": "isolated interleaved min-of-5x30, same process, same tensors",
       "rows": []}
for nt in (8, 16, 32):
    torch.set_num_threads(nt)
    for name, (i, o) in SHAPES.items():
        x = torch.randn(M, i); w = torch.randn(o, i)
        fl = 2.0 * M * i * o; gb = w.numel() * 4
        def shipped(): return LIN._linear(x, w)
        def flinear(): return torch.nn.functional.linear(x, w)
        r = {"threads": nt, "shape": name, "flop_per_call": fl, "gb_per_call": gb}
        for tag, fn in (("shipped_panel_bmm", shipped), ("mkl_f_linear", flinear)):
            s = bench(fn)
            r[tag] = {"ms": round(s * 1e3, 3), "gflops": round(fl / s / 1e9, 1),
                      "gb_s": round(gb / s / 1e9, 1)}
        r["mkl_over_shipped"] = round(r["shipped_panel_bmm"]["ms"] / r["mkl_f_linear"]["ms"], 4)
        out["rows"].append(r)
        print(f'{nt:2d}t {name:26s} shipped {r["shipped_panel_bmm"]["ms"]:8.2f} ms '
              f'({r["shipped_panel_bmm"]["gflops"]:6.1f} GF/s)  mkl {r["mkl_f_linear"]["ms"]:8.2f} ms '
              f'({r["mkl_f_linear"]["gflops"]:6.1f} GF/s)  ratio {r["mkl_over_shipped"]}')
torch.set_num_threads(8)
best = {}
for r in out["rows"]:
    if r["shape"] == "head_1024x151936":
        best[f'{r["threads"]}t'] = r
out["head_thread_scaling"] = best
out["verdict_placeholder"] = True
json.dump(out, open("benchmarks/results/gates/071007/b8_gemm_ceiling.json", "w"), indent=1)

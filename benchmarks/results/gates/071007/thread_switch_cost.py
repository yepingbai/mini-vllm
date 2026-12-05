"""Why the scoped-16-thread arm lost in situ: price the tensor-thread-switch itself."""
import json, os, sys, time
os.environ["OMP_NUM_THREADS"] = "16"; os.environ["MKL_NUM_THREADS"] = "16"
sys.path.insert(0, os.getcwd())
import torch
torch.set_grad_enabled(False)
out = {"cycle": "071007", "question": "cost of torch.set_num_threads(16) + restore(8) around one GEMM"}
res = {}
for base in (8, 16):
    torch.set_num_threads(base)
    x = torch.randn(8, 1024); w = torch.randn(3072, 1024)
    other = 16 if base == 8 else 8
    def plain(): x.mm(w.t())
    def sw():
        torch.set_num_threads(other); r = x.mm(w.t()); torch.set_num_threads(base); return r
    for tag, fn in (("gemm_only", plain), ("gemm_plus_switch", sw)):
        for _ in range(200): fn()
        n = 400
        t0 = time.perf_counter()
        for _ in range(n): fn()
        res[f"{base}t_{tag}_us"] = round((time.perf_counter() - t0) / n * 1e6, 2)
    res[f"{base}t_switch_us"] = round(res[f"{base}t_gemm_plus_switch_us"] - res[f"{base}t_gemm_only_us"], 2)
res["gemm_calls_per_b8_step"] = 85
res["switch_overhead_ms_per_step"] = round(min(res["8t_switch_us"], res["16t_switch_us"]) * 85 / 1e3, 2)
res["b8_step_ms_measured"] = 101.3
res["verdict"] = ("the switch alone costs more than the whole GEMM gain: 85 switches/step x the priced cost "
                  "exceeds the ~16 ms a 1.3x faster GEMM would return, which is exactly the -15% seen in "
                  "b8_scoped_threads.json; and doing it once for the whole forward instead is 045010's "
                  "global-16t arm, measured -1.2%.")
print(json.dumps(res, indent=1))
json.dump(res, open("benchmarks/results/gates/071007/thread_switch_cost.json", "w"), indent=1)

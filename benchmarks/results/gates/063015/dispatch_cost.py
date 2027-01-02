"""Is the ~40us in-situ small-op cost thread-sync overhead rather than math?"""
import json, time, torch
torch.set_grad_enabled(False)
x = torch.randn(1, 1024); w = torch.ones(1024); res = {}
def bench(fn, n=2000):
    for _ in range(50): fn()
    t0 = time.perf_counter()
    for _ in range(n): fn()
    return (time.perf_counter() - t0) / n * 1e6
for nt in (1, 2, 4, 8):
    torch.set_num_threads(nt)
    res[f"threads={nt}"] = {
        "mul_[1,1024]_us": round(bench(lambda: x * w), 1),
        "add_[1,1024]_us": round(bench(lambda: x + w), 1),
        "sum_1024_us": round(bench(lambda: x.sum()), 1),
        "mv_1024x1024_us": round(bench(lambda: torch.mv(torch.randn(1024, 1024), w), 200), 1),
    }
torch.set_num_threads(8)
big = torch.randn(1024, 6144)
res["threads=8_mv_1024x6144_us"] = round(bench(lambda: torch.mv(big, w.repeat(6)), 200), 1)
print(json.dumps(res, indent=1))
json.dump(res, open("benchmarks/results/gates/063015/dispatch_cost.json", "w"), indent=1)

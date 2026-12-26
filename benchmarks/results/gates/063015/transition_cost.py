"""Does a tiny op get slow when interleaved with a big parallel op (wake/transition)?"""
import json, time, torch
torch.set_grad_enabled(False); torch.set_num_threads(8)
x = torch.randn(1, 1024); w = torch.ones(1024)
W = torch.randn(6144, 1024); xb = torch.randn(1024)
p = 8; Wp = W.view(p, W.size(0)//p, W.size(1)).transpose(1, 2)
q = xb.view(1, 1, -1).expand(p, 1, xb.numel())
res = {}
def loop(fn, n):
    t0 = time.perf_counter()
    for _ in range(n): fn()
    return (time.perf_counter() - t0) / n * 1e6
# tiny only
res["tiny_only_us"] = round(loop(lambda: x * w, 3000), 1)
# big only
res["big_only_ms"] = round(loop(lambda: torch.bmm(q, Wp), 200) / 1e3, 3)
# interleaved: alternating big then tiny, measure total then subtract big-only
def both():
    torch.bmm(q, Wp); x * w
res["big_plus_tiny_ms"] = round(loop(both, 200) / 1e3, 3)
# interleaved tiny after big with timer around tiny
ts = []
for _ in range(300):
    torch.bmm(q, Wp)
    t0 = time.perf_counter(); x * w; ts.append((time.perf_counter() - t0) * 1e6)
ts.sort()
res["tiny_after_big_us"] = {"median": round(ts[len(ts)//2], 1), "p90": round(ts[int(len(ts)*0.9)], 1)}
# many tiny ops back to back after a big op (does the penalty amortize?)
def big_then_10tiny():
    torch.bmm(q, Wp)
    for _ in range(10): x * w
res["big_plus_10tiny_ms"] = round(loop(big_then_10tiny, 200) / 1e3, 3)
res["derived_transition_us"] = round((res["big_plus_tiny_ms"] - res["big_only_ms"]) * 1e3
                                     - res["tiny_only_us"], 1)
print(json.dumps(res, indent=1))
json.dump(res, open("benchmarks/results/gates/063015/transition_cost.json", "w"), indent=1)

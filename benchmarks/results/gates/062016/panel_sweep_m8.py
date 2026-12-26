"""M=8 panel sweep for the four 0.6B decode linear shapes (isolated, 8 threads)."""
import time, torch
torch.manual_seed(0)
SHAPES = {"gate_up": (6144,1024), "qkv": (4096,1024), "down": (1024,3072),
          "o_proj": (1024,2048), "head": (151936,1024)}
ROWS = 8
def timeit(fn, n=5):
    for _ in range(2): fn()
    best = 1e9
    for _ in range(n):
        t0 = time.perf_counter(); fn(); best = min(best, time.perf_counter()-t0)
    return best*1e3
out = {}
for name,(o,i) in SHAPES.items():
    w = torch.randn(o,i); x = torch.randn(ROWS,i)
    ref = torch.nn.functional.linear(x,w)
    row = {"plain": round(timeit(lambda: torch.nn.functional.linear(x,w)),3)}
    for p in (2,4,8,16):
        if o % p: continue
        wp = w.view(p, o//p, i).transpose(1,2)
        def run(p=p, wp=wp):
            y = torch.bmm(x.expand(p,-1,-1), wp)
            return y.transpose(0,1).reshape(ROWS,o)
        ok = torch.equal(run(), ref)
        row[f"panel{p}"] = {"ms": round(timeit(run),3), "equal": ok}
    best = min((v["ms"],k) for k,v in row.items() if isinstance(v,dict))
    out[name] = {"shape":[o,i], **row, "best": best[1], "gbps": round(o*i*4*ROWS/best[0]/1e6,1)}
print("M=8 (8 threads):")
for k,v in out.items(): print(" ", k, v["shape"], {kk:(vv if not isinstance(vv,dict) else vv["ms"]) for kk,vv in v.items() if kk not in ("shape",)})
import json; json.dump(out, open("benchmarks/results/gates/062016/panel_sweep_m8.json","w"), indent=1)

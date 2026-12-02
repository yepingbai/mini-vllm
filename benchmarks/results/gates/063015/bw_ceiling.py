"""How fast can these 8 threads stream the decode weights?  Baseline for b1."""
import os, time, json, torch
torch.set_num_threads(8); torch.set_grad_enabled(False)
GB = 1e9
def bw(nbytes, secs): return round(nbytes/secs/GB, 1)   # GB/s
res = {}
# 1) pure streaming read: sum of a 1.76 GB buffer
big = torch.randn(440_000_000)
for _ in range(2): big.sum()
t0=time.perf_counter(); big.sum(); dt=time.perf_counter()-t0
res["stream_read_1.76GB"] = {"gb_s": bw(big.numel()*4, dt), "ms": round(dt*1e3,1)}
# 2) GEMV on the 622 MB head, both orders
w = torch.randn(151936, 1024); x = torch.randn(1024)
wt = w.t().contiguous()
def gemv(fn, n=3):
    for _ in range(1): fn()
    best=1e9
    for _ in range(n):
        t0=time.perf_counter(); fn(); best=min(best, time.perf_counter()-t0)
    return best
r = {
 "F.linear[out,in]": gemv(lambda: torch.nn.functional.linear(x, w)),
 "torch.mv(w, x)":  gemv(lambda: torch.mv(w, x)),
 "torch.matmul":    gemv(lambda: torch.matmul(w, x)),
}
p=8; wp=w.view(p, w.size(0)//p, w.size(1)).transpose(1,2)
r["panel8 bmm"] = gemv(lambda: torch.bmm(x.view(1,1,-1).expand(p,1,x.numel()), wp))
res["head_622MB"] = {k:{"ms":round(v*1e3,2),"gb_s":bw(w.numel()*4, v)} for k,v in r.items()}
# 3) 25 MB layer weight (gate_up) 
w2 = torch.randn(6144, 1024); x2 = torch.randn(1024); w2t = w2.t().contiguous()
r2 = {"F.linear[out,in]": gemv(lambda: torch.nn.functional.linear(x2, w2), 20),
      "torch.mv(w, x)": gemv(lambda: torch.mv(w2, x2), 20)}
q=8; w2p = w2.view(q, w2.size(0)//q, w2.size(1)).transpose(1,2)
r2["panel8 bmm"] = gemv(lambda: torch.bmm(x2.view(1,1,-1).expand(q,1,x2.numel()), w2p), 20)
res["gate_up_25MB"] = {k:{"ms":round(v*1e3,3),"gb_s":bw(w2.numel()*4, v)} for k,v in r2.items()}
print(json.dumps(res, indent=1))
json.dump(res, open("benchmarks/results/gates/063015/bw_ceiling.json","w"), indent=1)

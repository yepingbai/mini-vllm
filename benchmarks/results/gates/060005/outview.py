import os, time, torch
os.environ["OMP_NUM_THREADS"]="8"; os.environ["MKL_NUM_THREADS"]="8"
torch.set_num_threads(8); torch.set_num_interop_threads(1); torch.set_grad_enabled(False)
def old(x, w, p):
    o,i = w.shape
    wp = w.view(p, o//p, i).transpose(1,2)
    rows = x.size(0)
    out = torch.bmm(x.expand(p,-1,-1), wp)
    return out.transpose(0,1).reshape(rows, o)[:rows]
def new(x, w, p):
    o,i = w.shape
    wp = w.view(p, o//p, i).transpose(1,2)
    rows = x.size(0)
    buf = torch.empty((rows, p, o//p), dtype=x.dtype)
    torch.bmm(x.expand(p,-1,-1), wp, out=buf.transpose(0,1))
    return buf.reshape(rows, o)
def bench(fn, reps=7):
    fn(); best=1e9
    for _ in range(reps):
        t=time.perf_counter(); fn(); best=min(best,time.perf_counter()-t)
    return best*1e3
for (o,i) in ((6144,1024),(4096,1024),(1024,3072),(1024,2048)):
    w=torch.randn(o,i)
    for M in (1,8):
        x=torch.randn(M,i)
        p = 4 if o*i>=64_000_000 else 8
        a=old(x,w,p); b=new(x,w,p)
        eq=torch.equal(a,b); mx=(a-b).abs().max().item()
        to=bench(lambda: old(x,w,p)); tn=bench(lambda: new(x,w,p))
        print(f"{o}x{i} M={M} p={p} equal={eq} maxdiff={mx:.3g} old={to:.3f}ms new={tn:.3f}ms gain={100*(to-tn)/to:+.1f}%")

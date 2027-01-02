import os, time, torch
os.environ["OMP_NUM_THREADS"]="8"; os.environ["MKL_NUM_THREADS"]="8"
torch.set_num_threads(8); torch.set_num_interop_threads(1); torch.set_grad_enabled(False)
o,i=151936,1024
w=torch.randn(o,i)
def bench(fn,reps=3):
    fn(); best=1e9
    for _ in range(reps):
        t=time.perf_counter(); fn(); best=min(best,time.perf_counter()-t)
    return best*1e3
gb=o*i*4/1e9
for M in (1,8):
    x=torch.randn(M,i); res={}
    res["plain"]=bench(lambda: torch.nn.functional.linear(x,w))
    for p in (4,8,16):
        if o%p: continue
        wp=w.view(p,o//p,i).transpose(1,2)
        def f(p=p,wp=wp):
            out=torch.bmm(x.expand(p,-1,-1),wp)
            return out.transpose(0,1).reshape(M,o)[:M]
        res[f"panel{p}"]=bench(f)
    print("M=%d "%M+json_dumps({"ms":{k:round(v,2) for k,v in res.items()},"gb_s":{k:round(gb/(v/1e3),1) for k,v in res.items()}}) if False else
          "M=%d "%M + str({k:(round(v,2),round(gb/(v/1e3),1)) for k,v in res.items()}))

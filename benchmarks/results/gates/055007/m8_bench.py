import json, os, time
os.environ["OMP_NUM_THREADS"]="8"; os.environ["MKL_NUM_THREADS"]="8"
import torch, torch.nn.functional as F
torch.set_num_threads(8); torch.set_num_interop_threads(1)
def bench(fn, reps=5):
    fn(); best=1e9
    for _ in range(reps):
        t=time.perf_counter(); fn(); best=min(best,time.perf_counter()-t)
    return best*1e3
shapes=[(6144,1024),(4096,1024),(1024,3072),(1024,2048)]
out={}
for (o,i) in shapes:
    w=torch.randn(o,i); x=torch.randn(8,i)
    wpan={p: w.view(p,o//p,i).transpose(1,2) for p in (4,8,16) if o%p==0}
    r={}
    r["plain"]=bench(lambda: F.linear(x,w))
    for p,wp in wpan.items():
        r[f"panel{p}"]=bench(lambda p=p,wp=wp: torch.bmm(x.expand(p,-1,-1),wp).transpose(0,1).reshape(8,o)[:8])
    gb=(o*i*4)/1e9
    out[f"{o}x{i}"]={k:{"ms":round(v,3),"gb_s":round(gb/(v/1e3),1)} for k,v in r.items()}
print(json.dumps(out, indent=1))

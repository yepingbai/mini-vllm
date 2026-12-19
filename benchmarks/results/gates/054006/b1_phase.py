import json, os, sys, time
os.environ["OMP_NUM_THREADS"]="8"; os.environ["MKL_NUM_THREADS"]="8"
sys.path.insert(0, os.getcwd())
import torch
torch.set_num_threads(8); torch.set_num_interop_threads(1); torch.set_grad_enabled(False)
import mini_vllm.engine.model_runner as MR
from mini_vllm import LLMEngine, SamplingParams
# time the three phases inside ModelRunner.run
ph={"plan":0.0,"prepare":0.0,"model":0.0,"n":0}
plan=MR.ModelRunner.plan_kv_mirror
def pl(self,seqs,is_prefill):
    t=time.perf_counter(); r=plan(self,seqs,is_prefill); ph["plan"]+=time.perf_counter()-t; return r
MR.ModelRunner.plan_kv_mirror=pl
for name in ("prepare_block_tables","prepare_inputs","prepare_kv_views"):
    if hasattr(MR.ModelRunner,name):
        f=getattr(MR.ModelRunner,name)
        def mk(f=f,name=name):
            def w(self,*a,**k):
                t=time.perf_counter(); r=f(self,*a,**k); ph["prepare"]+=time.perf_counter()-t; return r
            return w
        setattr(MR.ModelRunner,name,mk())
rm=MR.ModelRunner.run_model
def m(self,*a,**k):
    t=time.perf_counter(); r=rm(self,*a,**k); ph["model"]+=time.perf_counter()-t; ph["n"]+=1; return r
MR.ModelRunner.run_model=m
rows=[]
def tr(d): rows.append(d)
MODEL="/data/home/lucasbai/models/Qwen3-0.6B"
g=json.load(open("benchmarks/golden/golden.json")); tok=g["perf_cases"]["decode_b1"]["prompt_token_ids"]
eng=LLMEngine(MODEL, trace=tr, device="cpu", dtype="float32", max_model_len=2048, max_num_seqs=16,
              max_num_batched_tokens=2048, kvcache_block_size=32, num_kvcache_blocks=256,
              enforce_eager=True, enable_prefix_caching=True)
for rep in range(3):
    eng.add_request(list(tok), SamplingParams(temperature=0.0,max_tokens=16,ignore_eos=True))
    while not eng.is_finished(): eng.step()
dec=[r for r in rows if not r["is_prefill"]]
n=len(dec)
tot_m=sum(r["step_ms"] for r in dec)
print(json.dumps({"decode_steps":n,
 "step_ms_mean":round(tot_m/n,3),
 "trace_schedule_ms":round(sum(r["schedule_ms"] for r in dec)/n,3),
 "trace_forward_ms":round(sum(r["forward_ms"] for r in dec)/n,3),
 "trace_postprocess_ms":round(sum(r["postprocess_ms"] for r in dec)/n,3),
 "plan_ms":round(ph["plan"]/max(ph["n"],1)*1e3,3),
 "prepare_ms":round(ph["prepare"]/max(ph["n"],1)*1e3,3),
 "model_ms":round(ph["model"]/max(ph["n"],1)*1e3,3),
 "residual_in_run_ms":round((sum(r["forward_ms"] for r in dec)/n)-(ph["plan"]+ph["prepare"]+ph["model"])/max(ph["n"],1)*1e3,3)}))

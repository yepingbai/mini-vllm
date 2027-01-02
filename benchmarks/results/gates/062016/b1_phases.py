import json, os, sys, time
os.environ["OMP_NUM_THREADS"]="8"; os.environ["MKL_NUM_THREADS"]="8"
sys.path.insert(0, os.getcwd())
import torch
torch.set_num_threads(8); torch.set_num_interop_threads(1); torch.set_grad_enabled(False)
import mini_vllm.layers.linear as LL
import mini_vllm.layers.embed_head as EH
import mini_vllm.layers.attention as AT
import mini_vllm.layers.layernorm as LN
import mini_vllm.layers.rotary_embedding as RO
import mini_vllm.layers.activation as AC
import mini_vllm.engine.model_runner as MR
from mini_vllm import LLMEngine, SamplingParams
state={"decode":False}; agg={}
def timer(name, fn):
    def w(*a, **k):
        t=time.perf_counter(); r=fn(*a, **k); dt=(time.perf_counter()-t)*1e3
        if state["decode"]:
            e=agg.setdefault(name,[0.0,0]); e[0]+=dt; e[1]+=1
        return r
    return w
LL._linear = timer("linear_small", LL._linear)
EH._linear = timer("head", EH._linear)
AT.Attention.forward = timer("attention", AT.Attention.forward)
LN.RMSNorm.forward = timer("rmsnorm", LN.RMSNorm.forward)
AC.SiluAndMul.forward = timer("silu_mul", AC.SiluAndMul.forward)
RO.RotaryEmbedding.forward = timer("rope", RO.RotaryEmbedding.forward)
run=MR.ModelRunner.run
def r(self,seqs,is_prefill):
    state["decode"]= not is_prefill
    return run(self,seqs,is_prefill)
MR.ModelRunner.run=r
rows=[]
g=json.load(open("benchmarks/golden/golden.json"))
tk=g["perf_cases"]["decode_b1"]["prompt_token_ids"]
eng=LLMEngine("/data/home/lucasbai/models/Qwen3-0.6B", trace=rows.append, device="cpu", dtype="float32",
              max_model_len=2048, max_num_seqs=16, max_num_batched_tokens=2048, kvcache_block_size=32,
              num_kvcache_blocks=256, enforce_eager=True, enable_prefix_caching=False)
sp=SamplingParams(temperature=0.0,max_tokens=16,ignore_eos=True)
eng.add_request(list(tk), sp)
while not eng.is_finished(): eng.step()
dec=[r for r in rows if not r["is_prefill"]]; n=len(dec)
fwd=sum(r["forward_ms"] for r in dec)/n; step=sum(r["step_ms"] for r in dec)/n
parts={k:round(v[0]/n,2) for k,v in sorted(agg.items(), key=lambda kv:-kv[1][0])}
tot=sum(parts.values())
out={"steps":n,"b1_step_ms":round(step,2),"forward_ms":round(fwd,2),"instrumented_total_ms":round(tot,2),
     "unaccounted_ms":round(fwd-tot,2),"parts_ms":parts,
     "calls_per_step":{k:round(v[1]/n,1) for k,v in agg.items()}}
json.dump(out, open("benchmarks/results/gates/062016/b1_phases.json","w"), indent=1)
print(json.dumps(out, indent=1))

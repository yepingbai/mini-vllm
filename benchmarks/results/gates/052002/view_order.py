import json, os, sys
os.environ["OMP_NUM_THREADS"]="8"; os.environ["MKL_NUM_THREADS"]="8"
sys.path.insert(0, os.getcwd())
import torch
torch.set_num_threads(8); torch.set_num_interop_threads(1); torch.set_grad_enabled(False)
import mini_vllm.layers.attention as A
from mini_vllm import LLMEngine, SamplingParams
log=[]; state={"req":0}
o=A._cache_view
def view(k,v,ids,length):
    r=o(k,v,ids,length); log.append({"req":state["req"],"ids":list(ids)[:10],"ok":r is not None}); return r
A._cache_view=view
MODEL="/data/home/lucasbai/models/Qwen3-0.6B"
g=json.load(open("benchmarks/golden/golden.json")); tok=g["perf_cases"]["decode_b1"]["prompt_token_ids"]
kw=json.loads(sys.argv[1])
eng=LLMEngine(MODEL, device="cpu", dtype="float32", max_model_len=2048, max_num_seqs=16,
              max_num_batched_tokens=2048, kvcache_block_size=32, num_kvcache_blocks=256,
              enforce_eager=True, **kw)
for i in range(3):
    state["req"]=i
    eng.add_request(list(tok), SamplingParams(temperature=0.0,max_tokens=16,ignore_eos=True))
    while not eng.is_finished(): eng.step()
tot=len(log); ok=sum(1 for x in log if x["ok"])
print(json.dumps({"cfg":kw,"calls":tot,"ok":ok,"first":log[:3],"fails":[x for x in log if not x["ok"]][:4]}))

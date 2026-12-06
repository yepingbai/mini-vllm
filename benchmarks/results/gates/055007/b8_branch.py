import json, os, sys
os.environ["OMP_NUM_THREADS"]="8"; os.environ["MKL_NUM_THREADS"]="8"
sys.path.insert(0, os.getcwd())
import torch
torch.set_num_threads(8); torch.set_num_interop_threads(1); torch.set_grad_enabled(False)
import mini_vllm.layers.attention as A
from mini_vllm import LLMEngine, SamplingParams
c={"mirrored":0,"paged":0,"view_ok":0,"view_none":0,"mirror_rows":None,"mirror_stride":None}
od=A._naive_decode
def nd(q,k_cache,v_cache,context,k_mirror=None,v_mirror=None):
    b=q.size(0)
    if b>1:
        use=(k_mirror is not None and k_mirror.numel()>0 and context.mirror_index is not None
             and b<=k_mirror.size(0) and (context.mirror_rows is None or context.mirror_rows.numel()==b))
        c["mirrored" if use else "paged"]+=1
        if k_mirror is not None and c["mirror_rows"] is None:
            c["mirror_rows"]=list(k_mirror.shape); c["mirror_stride"]=int(k_mirror.size(2))
    return od(q,k_cache,v_cache,context,k_mirror=k_mirror,v_mirror=v_mirror)
A._naive_decode=nd
MODEL="/data/home/lucasbai/models/Qwen3-0.6B"
g=json.load(open("benchmarks/golden/golden.json")); tk=g["perf_cases"]["decode_b8"]["prompt_token_ids"]
eng=LLMEngine(MODEL, device="cpu", dtype="float32", max_model_len=2048, max_num_seqs=16,
              max_num_batched_tokens=2048, kvcache_block_size=32, num_kvcache_blocks=256,
              enforce_eager=True, enable_prefix_caching=True)
sp=SamplingParams(temperature=0.0,max_tokens=16,ignore_eos=True)
for p in tk: eng.add_request(list(p), sp)
while not eng.is_finished(): eng.step()
print(json.dumps({"counts":c}))

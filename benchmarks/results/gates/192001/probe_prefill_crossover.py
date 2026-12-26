import torch, sys, time
sys.path.insert(0, "/home/lucasbai/code/mini-vllm")
torch.set_num_threads(8)
from mini_vllm.models.qwen3 import Qwen3Attention
from mini_vllm.layers.rotary_embedding import apply_rotary_emb
NH, NKV, D, H = 16, 8, 128, 1024
torch.manual_seed(0)
attn = Qwen3Attention(hidden_size=H, num_heads=NH, num_kv_heads=NKV, head_dim=D, backend="naive", use_qk_norm=True)
with torch.no_grad():
    attn.qkv_proj.weight.normal_(0, .02); attn.o_proj.weight.normal_(0, .02)
    attn.q_norm.weight.normal_(1., .1); attn.k_norm.weight.normal_(1., .1)
attn.eval()
qs, kvs = attn.q_size, attn.kv_size
cw = torch.cat([attn.q_norm.weight.expand(NH, D), attn.k_norm.weight.expand(NKV, D)]).contiguous()
def old(p, h):
    qkv = attn.qkv_proj(h)
    q, k, v = qkv.split([qs, kvs, kvs], -1)
    q = q.view(-1, NH, D); k = k.view(-1, NKV, D); v = v.view(-1, NKV, D)
    q = attn.q_norm(q); k = attn.k_norm(k)
    q, k = attn.rotary_emb(p, q, k)
    return q, k, v
def fused(p, h):
    qkv = attn.qkv_proj(h); T = qkv.shape[0]
    blk = qkv.view(T, NH + 2*NKV, D)
    qk = blk[:, :NH+NKV]; v = blk[:, NH+NKV:]
    x = qk.float(); var = x.pow(2).mean(-1, keepdim=True)
    qk = (x * torch.rsqrt(var + attn.q_norm.eps)).to(qk.dtype) * cw
    cs = attn.rotary_emb.cos_sin_cache[p]; cos, sin = cs.chunk(2, -1)
    qk = apply_rotary_emb(qk, cos, sin)
    return qk[:, :NH], qk[:, NH:], v
for T in (1, 8, 128, 512):
    h = torch.randn(T, H); p = torch.arange(T)
    for f in (old, fused): f(p, h)
    best = {"old": 1e9, "fused": 1e9}
    for rep in range(9):
        order = (("old", old), ("fused", fused)) if rep % 2 == 0 else (("fused", fused), ("old", old))
        for name, fn in order:
            N = 8 if T >= 512 else 40
            t0 = time.perf_counter()
            for _ in range(N): fn(p, h)
            best[name] = min(best[name], (time.perf_counter()-t0)/N*1e3)
    d = (best["old"] - best["fused"]) * 28
    print(f"T={T:4d} old={best['old']:.4f} fused={best['fused']:.4f} saved={d:+.3f} ms/step (min of 9)")

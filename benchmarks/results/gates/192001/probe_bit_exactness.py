import torch, sys
sys.path.insert(0, "/home/lucasbai/code/mini-vllm")
import mini_vllm.models.qwen3 as q3
from torch import nn
from mini_vllm.models.qwen3 import Qwen3Attention
torch.set_num_threads(8)
NH, NKV, D, H = 16, 8, 128, 1024

class Cap(nn.Module):
    def forward(self, q, k, v):
        self.last = (q, k, v)
        return q

def build(use_qk_norm):
    torch.manual_seed(0)
    m = Qwen3Attention(hidden_size=H, num_heads=NH, num_kv_heads=NKV, head_dim=D,
                       backend="naive", use_qk_norm=use_qk_norm)
    with torch.no_grad():
        m.qkv_proj.weight.normal_(0, .02); m.o_proj.weight.normal_(0, .02)
        if use_qk_norm:
            m.q_norm.weight.normal_(1., .1); m.k_norm.weight.normal_(1., .1)
    m.eval(); m.attn = Cap()
    return m

def run(m, hidden, pos, merged):
    old = q3._MERGED_QK_NORM_MAX_TOKENS
    q3._MERGED_QK_NORM_MAX_TOKENS = 8 if merged else -1
    try:
        with torch.no_grad():
            out = m(pos, hidden)
    finally:
        q3._MERGED_QK_NORM_MAX_TOKENS = old
    return out, tuple(t.clone() for t in m.attn.last)

ok = True
for use_norm in (True, False):
    m = build(use_norm)
    for T in (1, 2, 8):
        h = torch.randn(T, H); p = torch.arange(T)
        om, (qm, km, vm) = run(m, h, p, True)
        os_, (qs, ks, vs) = run(m, h, p, False)
        e = [torch.equal(x, y) for x, y in ((om,os_),(qm,qs),(km,ks),(vm,vs))]
        ok &= all(e)
        print(f"use_qk_norm={use_norm} T={T}: out={e[0]} q={e[1]} k={e[2]} v={e[3]} "
              f"maxdiff={max((x-y).abs().max().item() for x,y in ((om,os_),(qm,qs),(km,ks))):.3e}")
m = build(True)
h = torch.randn(1, H); p = torch.arange(1)
with torch.no_grad(): before = m(p, h).clone()
with torch.no_grad(): m.q_norm.weight.mul_(1.5)
with torch.no_grad(): after = m(p, h)
print("cache rebuilds on weight change:", not torch.equal(before, after))
print("ALL BIT-EXACT:", ok)

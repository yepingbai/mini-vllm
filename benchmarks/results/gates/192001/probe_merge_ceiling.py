import torch, sys, time
sys.path.insert(0, "/home/lucasbai/code/mini-vllm")
import mini_vllm.models.qwen3 as q3
from torch import nn
from torch.utils._python_dispatch import TorchDispatchMode
from mini_vllm.models.qwen3 import Qwen3Attention
torch.set_num_threads(8)
NH, NKV, D, H = 16, 8, 128, 1024
class Cap(nn.Module):
    def forward(self, q, k, v): return q
class Count(TorchDispatchMode):
    def __init__(self): self.n = 0
    def __torch_dispatch__(self, f, t, a=(), k=None):
        self.n += 1; return f(*a, **(k or {}))
torch.manual_seed(0)
m = Qwen3Attention(hidden_size=H, num_heads=NH, num_kv_heads=NKV, head_dim=D, backend="naive", use_qk_norm=True)
with torch.no_grad():
    m.qkv_proj.weight.normal_(0,.02); m.o_proj.weight.normal_(0,.02)
    m.q_norm.weight.normal_(1.,.1); m.k_norm.weight.normal_(1.,.1)
m.eval(); m.attn = Cap()
def fused_mode(on):
    q3._MERGED_QK_NORM_MAX_TOKENS = 8 if on else -1
for T in (1, 8, 128, 512):
    h = torch.randn(T, H); p = torch.arange(T)
    counts = {}; times = {}
    for on in (False, True):
        fused_mode(on)
        with torch.no_grad(): m(p, h)
        with Count() as c, torch.no_grad(): m(p, h)
        counts[on] = c.n
    best = {False: 1e9, True: 1e9}
    for rep in range(9):
        order = (False, True) if rep % 2 == 0 else (True, False)
        for on in order:
            fused_mode(on)
            N = 8 if T >= 512 else 40
            with torch.no_grad():
                t0 = time.perf_counter()
                for _ in range(N): m(p, h)
                best[on] = min(best[on], (time.perf_counter()-t0)/N*1e3)
    fused_mode(True)
    dms = (best[False]-best[True])*28
    print(f"T={T:4d} dispatch {counts[False]:3d}->{counts[True]:3d} ({counts[True]-counts[False]:+d}/layer, x28={(counts[True]-counts[False])*28:+d}) | "
          f"layer {best[False]:.4f}->{best[True]:.4f} ms | saved/step {dms:+.3f} ms")

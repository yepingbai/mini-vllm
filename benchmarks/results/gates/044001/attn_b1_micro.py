import torch, time, json
torch.set_num_threads(8)
H, KV, D, L = 16, 8, 64, 128
q = torch.randn(H, 1, D)                       # [H, 1, D]  (b1: one query token)
k = torch.randn(1, KV, L, D)
v = torch.randn(1, KV, L, D)
import torch.nn.functional as F

def cur():
    o = F.scaled_dot_product_attention(q.unsqueeze(0), k, v, enable_gqa=True)
    return o

def gqa_bmm():
    q2 = q.view(KV, H // KV, D)                # [8, 2, 64]
    s = torch.bmm(q2, k[0].transpose(1, 2))    # [8, 2, L]
    s.mul_(D ** -0.5)
    p = torch.softmax(s, dim=-1)
    return torch.bmm(p, v[0])                  # [8, 2, 64]

def bench(fn, n=300):
    for _ in range(20): fn()
    t0 = time.perf_counter()
    for _ in range(n): fn()
    return (time.perf_counter() - t0) / n * 1e6

a, b = bench(cur), bench(gqa_bmm)
# also: is the output numerically the same?
o1 = cur().reshape(KV, H // KV, D); o2 = gqa_bmm()
print(json.dumps({"sdpa_us": round(a, 1), "gqa_bmm_us": round(b, 1), "speedup": round(a / b, 2),
                  "max_abs_diff": round((o1 - o2).abs().max().item(), 6),
                  "x28_layers_ms": [round(a*28/1000, 2), round(b*28/1000, 2)]}))

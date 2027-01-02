"""Read-only probe 3: b1 _cache_view per-layer python cost + faithful b1 layer split."""
import json, time, torch, torch.nn.functional as F
torch.set_num_threads(8)
H, D, BS, NL, BLOCKS = 8, 128, 32, 28, 2860
kv = torch.empty(2, NL, BLOCKS, BS, H, D)
block_tables = [0, 1, 2, 3, 4]
q = torch.randn(1, 16, 1, D)
out = {}
def bench(fn, reps=25):
    b = 1e9
    for _ in range(reps):
        t0 = time.perf_counter(); fn(); b = min(b, time.perf_counter() - t0)
    return b
def cache_view(k_cache, v_cache, block_ids, length):
    block_size = k_cache.size(1)
    nb = (length + block_size - 1) // block_size
    ids = block_ids[:nb]
    if not ids or ids[0] < 0: return None
    first = ids[0]
    for i, bid in enumerate(ids):
        if bid != first + i: return None
    off = first * block_size
    return (k_cache.view(-1, k_cache.size(-2), k_cache.size(-1))[off:off+length],
            v_cache.view(-1, v_cache.size(-2), v_cache.size(-1))[off:off+length])
def view_loop():
    for i in range(NL): cache_view(kv[0, i], kv[1, i], block_tables, 144)
def view_plus_sdpa():
    for i in range(NL):
        k, v = cache_view(kv[0, i], kv[1, i], block_tables, 144)
        F.scaled_dot_product_attention(q, k.transpose(0,1).unsqueeze(0), v.transpose(0,1).unsqueeze(0),
                                       enable_gqa=True, scale=D**-0.5)
view_loop(); view_plus_sdpa()
out["b1_cache_view_only_ms_28layers"] = round(bench(view_loop)*1e3, 3)
out["b1_view_plus_sdpa_ms_28layers"] = round(bench(view_plus_sdpa)*1e3, 3)
# gated idle check of the same sdpa alone, for the split
def sdpa_only():
    k, v = kv[0,0].view(-1,H,D)[:144], kv[1,0].view(-1,H,D)[:144]
    kk = k.transpose(0,1).unsqueeze(0)
    for i in range(NL):
        F.scaled_dot_product_attention(q, kk, kk, enable_gqa=True, scale=D**-0.5)
sdpa_only()
out["b1_sdpa_only_ms_28layers"] = round(bench(sdpa_only)*1e3, 3)
json.dump(out, open("probe_b1.json","w"), indent=1); print(json.dumps(out, indent=1))

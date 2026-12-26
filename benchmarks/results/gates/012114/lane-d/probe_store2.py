"""Read-only probe 2: is the archived 'KV store 5.33 ms/step' a decode cost or a
prefill-apportioned window sum?  Plus the engine-faithful store path and b1 SDPA.

Arms are interleaved; min-of-N.  No repo writes, no model load.
"""
import os, sys, time, json
import torch
import torch.nn.functional as F

torch.set_num_threads(8)
torch.manual_seed(0)
H, D, BS, NL = 8, 128, 32, 28
BLOCKS = int(os.environ.get("BLOCKS", "2860"))
out = {}


def bench(fn, reps=15, inner=1):
    best = float("inf")
    for _ in range(reps):
        t0 = time.perf_counter()
        for _ in range(inner):
            fn()
        best = min(best, time.perf_counter() - t0)
    return best


kv = torch.empty(2, NL, BLOCKS, BS, H, D, dtype=torch.float32)
flat_k = [kv[0, i].view(-1, H, D) for i in range(NL)]
flat_v = [kv[1, i].view(-1, H, D) for i in range(NL)]

# ---------------- (a) index_copy_ cost vs rows written (one layer, K and V)
curves = {}
for rows in (1, 8, 32, 128, 1024):
    slots = torch.arange(rows, dtype=torch.long) * BS + 5
    key = torch.randn(rows, H, D)
    val = torch.randn(rows, H, D)
    fk, fv = flat_k[0], flat_v[0]
    fk.index_copy_(0, slots, key)
    fv.index_copy_(0, slots, val)
    curves[rows] = bench(lambda: (fk.index_copy_(0, slots, key), fv.index_copy_(0, slots, val)),
                         reps=20)
out["index_copy_ms_per_call_vs_rows"] = {str(r): round(v * 1e3, 4) for r, v in curves.items()}
out["index_copy_us_per_1024elem_row"] = {
    str(r): round(v * 1e6 * 1.0 / r, 3) for r, v in curves.items()
}

# ---------------- (b) engine-faithful store: attention.py _store_kvcache_torch
def store_faithful(key, value, k_cache, v_cache, slot_mapping):
    flat_k_ = k_cache.view(-1, k_cache.size(-2), k_cache.size(-1))
    flat_v_ = v_cache.view(-1, v_cache.size(-2), v_cache.size(-1))
    slots_nonneg = int(slot_mapping.min()) >= 0
    if key.dtype == flat_k_.dtype and slots_nonneg:
        slots = slot_mapping if slot_mapping.dtype == torch.long else slot_mapping.to(torch.long)
        flat_k_.index_copy_(0, slots, key)
        flat_v_.index_copy_(0, slots, value)
        return


def step_store_faithful(batch, pos):
    # 8 seqs x 5 blocks (144 tokens); slot = last block of the seq * 32 + pos
    sm = torch.tensor([(5 * i + 4) * BS + pos for i in range(batch)], dtype=torch.int32)
    key = torch.randn(batch, H, D)
    val = torch.randn(batch, H, D)
    for i in range(NL):
        store_faithful(key, val, kv[0, i], kv[1, i], sm)


def step_store_mirror(batch, pos, mir):
    sm = torch.tensor([r * 160 + pos for r in range(batch)], dtype=torch.long)
    key = torch.randn(batch, H, D)
    val = torch.randn(batch, H, D)
    for i in range(NL):
        store_faithful(key, val, mir[0, i], mir[1, i], sm)


mir = torch.empty(2, NL, 8, 160, H, D, dtype=torch.float32)
for f in (lambda: step_store_faithful(8, 15), lambda: step_store_faithful(1, 15),
          lambda: step_store_mirror(8, 15, mir)):
    f()
arms = {
    "b8_paged_store_faithful": lambda: step_store_faithful(8, 15),
    "b1_paged_store_faithful": lambda: step_store_faithful(1, 15),
    "b8_mirror_store_faithful": lambda: step_store_mirror(8, 15, mir),
}
res = {k: [] for k in arms}
for _ in range(5):
    for name, fn in arms.items():
        res[name].append(bench(fn, reps=12))
out["store_ms_per_step_faithful"] = {k: round(min(v) * 1e3, 4) for k, v in res.items()}

# ---------------- (c) SDPA shapes: b1, b8 strided vs padded-to-160
def sdpa(q, k, v):
    return F.scaled_dot_product_attention(q, k, v, is_causal=False, enable_gqa=True,
                                          scale=D ** -0.5)


q1 = torch.randn(1, 16, 1, D)
q8 = torch.randn(8, 16, 1, D)
kpool = kv[0, 0][:5 * 8].reshape(1, -1, H, D)     # 160 tokens, one seq's 5 blocks
k1_s = kpool[:, :129].transpose(1, 2)              # what _naive_decode feeds (batch 1)
k1_c = k1_s.contiguous()
v1_s = kpool[:, :129].transpose(1, 2)
sdpa(q1, k1_s, v1_s)
arms2 = {"b1_sdpa_strided": lambda: sdpa(q1, k1_s, v1_s),
         "b1_sdpa_contig": lambda: sdpa(q1, k1_c, k1_c),
         "b1_contig_copy": lambda: k1_s.contiguous()}
res2 = {k: [] for k in arms2}
for _ in range(5):
    for name, fn in arms2.items():
        res2[name].append(bench(fn, reps=12))
out["b1_sdpa_ms_per_step_28"] = {k: round(min(v) * 1e3 * NL, 4) for k, v in res2.items()}
out["b1_sdpa_us_per_call"] = {k: round(min(v) * 1e6, 3) for k, v in res2.items()}

# b8: padded to the whole block run (160) vs the exact 144 the mirror feeds
kb = kv[0, 0][:40].reshape(8, -1, H, D)
k8_144 = kb[:, :144].transpose(1, 2)
k8_160 = kb.transpose(1, 2)
v8_144, v8_160 = k8_144, k8_160
sdpa(q8, k8_144, v8_144)
arms3 = {"b8_sdpa_L144": lambda: sdpa(q8, k8_144, v8_144),
         "b8_sdpa_L160": lambda: sdpa(q8, k8_160, v8_160)}
res3 = {k: [] for k in arms3}
for _ in range(5):
    for name, fn in arms3.items():
        res3[name].append(bench(fn, reps=12))
out["b8_sdpa_ms_per_step_28"] = {k: round(min(v) * 1e3 * NL, 4) for k, v in res3.items()}

# ---------------- (d) prepare_decode host cost (python only)
def prepare_decode_host(batch=8, nblocks=5, pos=15):
    slots, lens = [], []
    for i in range(batch):
        slots.append((5 * i + nblocks - 1) * BS + pos)
        lens.append(129 + pos)
    sm = torch.tensor(slots, dtype=torch.int32)
    cl = torch.tensor(lens, dtype=torch.int32)
    bt = torch.tensor([[5 * i + j for j in range(nblocks)] for i in range(batch)], dtype=torch.int32)
    return sm, cl, bt


out["prepare_decode_host_ms"] = round(bench(lambda: prepare_decode_host(), reps=200) * 1e3, 4)

# ---------------- (e) full b1 attention layer block, as shipped (view+sdpa+store)
def b1_layer(pos):
    sm = torch.tensor([4 * BS + pos], dtype=torch.int32)
    key = torch.randn(1, H, D)
    val = torch.randn(1, H, D)
    for i in range(NL):
        store_faithful(key, val, kv[0, i], kv[1, i], sm)  # write once per layer
        kk = kv[0, i].view(-1, H, D)[: 129 + pos].transpose(0, 1).unsqueeze(0)
        o = sdpa(q1, kk, kk)
    return o


def b8_layer(pos, use_mirror=True):
    sm = torch.tensor([(5 * i + 4) * BS + pos for i in range(8)], dtype=torch.int32)
    key = torch.randn(8, H, D)
    val = torch.randn(8, H, D)
    for i in range(NL):
        store_faithful(key, val, kv[0, i], kv[1, i], sm)
    return None


for f in (lambda: b1_layer(15),):
    f()
out["b1_attention_block_ms_per_step"] = round(bench(lambda: b1_layer(15), reps=8) * 1e3, 3)

json.dump(out, open(sys.argv[1] if len(sys.argv) > 1 else "probe2.json", "w"), indent=1)
print(json.dumps(out, indent=1))

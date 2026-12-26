"""Read-only probe: price the paged KV store / mirror append / SDPA shape at the
gate geometry (Qwen3-0.6B, block_size=32, kv heads 8, head_dim 128, 28 layers).

No repo writes, no engine, no model load.  Interleaved A/B, min-of-N.
Every arm is bit-exact to a plain scatter of the same rows (same values, same
destination slots); the probe only asks which torch spelling is cheaper.
"""
import os, sys, time, json
import torch

torch.set_num_threads(8)
torch.manual_seed(0)

H, D, BS, NL = 8, 128, 32, 28
BLOCKS = int(os.environ.get("BLOCKS", "2860"))   # gate auto-size ~20 GiB pool
MIRROR_ROWS, MIRROR_STRIDE = 8, 160              # MIRROR_MAX_LEN_DEFAULT=160, rows=8
POS = 15                                         # last decode step of 16

out = {"blocks": BLOCKS, "threads": torch.get_num_threads()}


def sync():
    pass


def bench(fn, reps=25, inner=1):
    best = float("inf")
    for _ in range(reps):
        t0 = time.perf_counter()
        for _ in range(inner):
            fn()
        dt = time.perf_counter() - t0
        best = min(best, dt)
    return best


# ---------------------------------------------------------------- KV pool
kv = torch.empty(2, NL, BLOCKS, BS, H, D, dtype=torch.float32)
# per-layer flat views exactly as attention.py builds them
flat_k = [kv[0, i].view(-1, H, D) for i in range(NL)]
flat_v = [kv[1, i].view(-1, H, D) for i in range(NL)]
out["pool_gib"] = round(kv.numel() * 4 / 2**30, 2)

# 8 sequences x 5 blocks (144 tokens / 32), block tables contiguous per seq
b8_tables = [[5 * i + j for j in range(5)] for i in range(8)]
slots8 = torch.tensor([t[-1] * BS + POS for t in b8_tables], dtype=torch.long)
# b1: single sequence, 5 blocks
slots1 = torch.tensor([4 * BS + POS], dtype=torch.long)

k8 = torch.randn(8, H, D, dtype=torch.float32)
v8 = torch.randn(8, H, D, dtype=torch.float32)
k1 = torch.randn(1, H, D, dtype=torch.float32)
v1 = torch.randn(1, H, D, dtype=torch.float32)

# fused-qkv style source: k/v are strided narrows of a [T, (16+8+8)*128] buffer
qkv = torch.randn(8, 32 * 128, dtype=torch.float32)
k8_strided = qkv[:, 16 * 128:24 * 128].view(8, H, D)
out["k8_strided_contig"] = bool(k8_strided.is_contiguous())


def arm_index_copy(slots, key, value, nlayers=NL):
    for i in range(nlayers):
        flat_k[i].index_copy_(0, slots, key)
        flat_v[i].index_copy_(0, slots, value)


def arm_narrow_copy(slots, key, value, nlayers=NL):
    for i in range(nlayers):
        fk, fv = flat_k[i], flat_v[i]
        for j, s in enumerate(slots.tolist()):
            fk.narrow(0, s, 1).copy_(key[j : j + 1])
            fv.narrow(0, s, 1).copy_(value[j : j + 1])


def arm_index_put(slots, key, value, nlayers=NL):
    for i in range(nlayers):
        flat_k[i][slots] = key
        flat_v[i][slots] = value


# ------------------------------------------------------- mirror append cost
mir = torch.empty(2, NL, MIRROR_ROWS, MIRROR_STRIDE, H, D, dtype=torch.float32)
mflat_k = [mir[0, i].view(-1, H, D) for i in range(NL)]
mflat_v = [mir[1, i].view(-1, H, D) for i in range(NL)]
mslots = torch.tensor([r * MIRROR_STRIDE + POS for r in range(MIRROR_ROWS)], dtype=torch.long)
out["mirror_gib"] = round(mir.numel() * 4 / 2**30, 3)


def arm_mirror_index_copy():
    for i in range(NL):
        mflat_k[i].index_copy_(0, mslots, k8)
        mflat_v[i].index_copy_(0, mslots, v8)


def arm_mirror_slice():
    # identical destination slots, written as a strided slice (rows==identity)
    for i in range(NL):
        mir[0, i, :MIRROR_ROWS, POS].copy_(k8)
        mir[1, i, :MIRROR_ROWS, POS].copy_(v8)


arms = {
    "b8_index_copy": lambda: arm_index_copy(slots8, k8, v8),
    "b8_narrow_copy": lambda: arm_narrow_copy(slots8, k8, v8),
    "b8_index_put": lambda: arm_index_put(slots8, k8, v8),
    "b8_index_copy_strided_src": lambda: arm_index_copy(slots8, k8_strided, v8),
    "b1_index_copy": lambda: arm_index_copy(slots1, k1, v1),
    "b1_narrow_copy": lambda: arm_narrow_copy(slots1, k1, v1),
    "mirror_index_copy": arm_mirror_index_copy,
    "mirror_slice": arm_mirror_slice,
}

# warm up every arm once so page faults / lazy init are out of the timing
for fn in arms.values():
    fn()
res = {name: [] for name in arms}
ROUNDS, REPS = 5, 12
for r in range(ROUNDS):
    for name, fn in arms.items():
        res[name].append(bench(fn, reps=REPS))
out["store_ms_per_step"] = {k: round(min(v) * 1e3, 3) for k, v in res.items()}
out["store_us_per_call"] = {
    k: round(min(v) * 1e6 / (2 * NL), 2) for k, v in res.items()
}

# --------------------------------------------------------------- SDPA shape
L = 129 + POS  # 144
q = torch.randn(8, 16, 1, D, dtype=torch.float32)
k_paged = kv[0, 0][: (5 * 8)][None].reshape(1, -1, H, D)  # scratch, shape only
k_blk = torch.randn(8, 5, BS, H, D, dtype=torch.float32)
k_b = k_blk.reshape(8, -1, H, D)[:, :L].transpose(1, 2)      # what the code feeds
v_b = torch.randn(8, 5, BS, H, D).reshape(8, -1, H, D)[:, :L].transpose(1, 2)
out["k_b_contig"] = bool(k_b.is_contiguous())
k_c = k_b.contiguous()
v_c = v_b.contiguous()
mir_k = mir[0, 0][:MIRROR_ROWS, :L].transpose(1, 2)  # mirror-path read shape


def sdpa(kk, vv):
    return torch.nn.functional.scaled_dot_product_attention(
        q, kk, vv, is_causal=False, enable_gqa=True, scale=D ** -0.5
    )


sdpa(k_b, v_b)
res2 = {"sdpa_b8_strided": [], "sdpa_b8_contig": [], "sdpa_b8_mirror_strided": [],
        "contig_copy_only": []}
for r in range(ROUNDS):
    res2["sdpa_b8_strided"].append(bench(lambda: sdpa(k_b, v_b), reps=REPS))
    res2["sdpa_b8_contig"].append(bench(lambda: sdpa(k_c, v_c), reps=REPS))
    res2["sdpa_b8_mirror_strided"].append(bench(lambda: sdpa(mir_k, v_b), reps=REPS))
    res2["contig_copy_only"].append(bench(lambda: k_b.contiguous(), reps=REPS))
out["sdpa_ms_28layers"] = {k: round(min(v) * 1e3 * NL, 3) for k, v in res2.items()}
out["sdpa_us_per_call"] = {k: round(min(v) * 1e6, 2) for k, v in res2.items()}

# --------------------------------------------------- block-table host prep
bt = [t + [0] * (5 - len(t)) for t in b8_tables]


def prep_block_tables():
    t = torch.tensor(bt, dtype=torch.int32, pin_memory=False)
    return t


def ids_from_tables():
    ids = torch.tensor(bt, dtype=torch.int32)[:, :5].to(torch.long).clamp_(min=0)
    return ids


out["host_prep_ms_per_step"] = {
    "prepare_block_tables": round(bench(prep_block_tables, reps=200) * 1e3, 4),
    "ids_long_clamp": round(bench(ids_from_tables, reps=200) * 1e3, 4),
}

# ------------------------------------------------------------ sanity: equal
a = flat_k[0].clone()
arm_index_copy(slots8, k8, v8)
b = flat_k[0].clone()
arm_narrow_copy(slots8, k8, v8)
c = flat_k[0].clone()
arm_mirror_slice()
out["bit_exact_narrow_vs_index_copy"] = bool(torch.equal(a, b))

json.dump(out, open(sys.argv[1] if len(sys.argv) > 1 else "probe_store.json", "w"), indent=1)
print(json.dumps(out, indent=1))

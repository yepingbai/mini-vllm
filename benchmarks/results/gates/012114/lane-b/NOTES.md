# Lane B (012114) — Linear/GEMM b8 decode: is the panel lever the only one, and is it worth a gate?

Read-only w.r.t. the repo (`git status --porcelain` empty at ba87a826, before and after).
Probes live here; none imports `mini_vllm` except to read constants. `PYTHONDONTWRITEBYTECODE=1`.

## What the code says (mini_vllm/layers/linear.py)

- `_BMM_PANELS = 8` (:38) is the only gate constant for the decode panel branch, and it is
  **rows-independent**: `_linear` takes the branch for any `0 < x.size(0) <= 8` (:99) and
  `_panel_plan` returns `n_panels = 4 if numel >= 64M else 8` (:59-63) — never a function of rows.
  So rows=8 (b8 decode) and rows=1 (b1 decode) get the *same* 8 panels.
- The large-weight branch wins first: the 622 MB head keeps 4 panels at every rows value.
- Cache: per-module `_linear_cache`, key `(weight.data_ptr(), bias is None)`, value
  `(weight, plan)` (:109-113) — the plan is rows-independent today, so the cache key is valid.
  Making panels rows-dependent requires the rows bucket in the key (or two cached plans), otherwise
  b1 would silently get the b8 plan.
- bmm: `torch.bmm(x.expand(n_panels,-1,-1), weight_panels)` then
  `out.transpose(0,1).reshape(rows, out_features)` (:116-119). The reshape is a **copy** for rows>1
  (verified: `reshape` output `data_ptr != bmm` output `data_ptr`, `reshape_is_view: false`).
- Panel divisibility gate is `weight.size(0) % _BMM_PANELS == 0` (:56); for 64 panels all four
  0.6B body shapes qualify (4096, 6144, 1024, 1024 all %64 == 0) but the guard must be re-checked
  per candidate panel count for other models.

## Measurements (paired ratios only; absolute ms are not portable on this shared box)

Probes: `probe.py` (interleaved panel stream + broadcast/reshape decomposition), `probe2.py`
(copy cost + wider panels), `probe3.py` (`bmm(out=...)` into the final layout), `probe5.py`
(paired per-rep ratio p8/p64/p32 + head). Raw JSON next to each script; the good first run of
`probe5.py` is preserved as `probe5_run1_quiet.json` because `probe5.json` was overwritten by a
second, load-spiked run (its per-rep ratios were 0.36–3.2, discarded).

| measurement | ratio | window |
| --- | --- | --- |
| body p8 / p64, paired median of 9 per-rep ratios | **1.1498** (per-rep 1.115–1.194) | loadavg 12–20 |
| body p8 / p32, same run | **1.1456** | loadavg 12–20 |
| body p8 / p64, min-of-5 interleaved arms | 56.535 / 49.763 = **1.136** | loadavg 8.46 |
| body p8 / p64, min-of-5 interleaved (copy path) | 54.055 / 47.758 = **1.132** | loadavg 8.46–9.63 |
| body p64 full / p64 bmm-only (transpose+reshape copy) | 47.758 / 45.361 = **1.0528** → 2.40 ms/step | loadavg 8.46–9.63 |
| body p8 full / p8 bmm-only (same copy) | 54.055 / 51.660 = **1.0464** → 2.40 ms/step | same run |
| body p128 / p64 | **1.045** (worse) | same loop, loadavg 9.57 |
| body p256 / p64 | **1.067** (worse) | same loop |
| p8 shipped path / p8 `bmm(out=strided [rows,C,Np])` | **0.620** (1.6× slower) | loadavg 11.7 |
| p64 shipped path / p64 `bmm(out=...)` | **0.237** (4.2× slower) | loadavg 11.7 |

Two runs were **discarded**: `probe4` (loadavg 20→30, body_p8 164 ms) and the second `probe5`
(loadavg 13→22, per-rep ratios 0.36–3.2). Both are noise, not evidence; they are recorded here so
nobody re-derives a number from them.

Archive cross-check (`dsh_output/000158/lane-c`, `gates/071007`, `gates/062016`):
- p8 54.29 ms = 129.8 GFLOP/s (reproduces 071007's in-situ 54.35), p32 138.4, p64 146.8;
  interleaved p8→p64 delta 5.79 ms (probe_c2) and 6.28 ms (probe_c), i.e. the recorded 5.8–6.3.
- 062016 (isolated, L3-resident) only swept 2/4/8/16 and saw 1.3% for 8→16 — consistent, it never
  tested 32/64 and it is L3-warm (423 GB/s), so it cannot price the streaming lever.
- bit-exactness rows=8: maxdiff 0.0 for p8 vs p16/p32/p64 on all four body shapes (both cycles),
  and head p4 vs p2/8/16/32 also 0.0.

## Arithmetic

- Portable ratio 1.13–1.15 applied to the archived in-situ body 54.29 ms → **6.3–7.1 ms/step**
  (the unpaired 45.28 ms reading would say 9.0, and it is cross-window drift — not used).
- b8 step denominator 96.6 ms (`docs/CYCLE_RUNBOOK.md:39948`, lane C): r_b8 = 96.6/(96.6−Δ)
  = **1.070–1.079**, index = r_b8^(1/3) = **1.0229–1.0257**.
  (With the older 99.69 ms denominator: 1.0216–1.0243. Conclusion unchanged.)
- The recorded **1.0228** is the low end of that range and is confirmed, not refuted.
- Single-case bar 1.0927 → needs **8.19 ms** of a 96.6 ms step; index bar 1.058 → r_b8 = 1.1843 →
  needs **15.03 ms**; the whole linear stack (9.535 GFLOP, 71.6 ms) would have to run at
  **168.5 GFLOP/s** (best measured streaming body: 146.8; best hoisted single-window arm: 155.6).
- Other priced variables in the same path: output transpose+reshape copy **2.40 ms** (index 1.0083,
  and no constructible removal — `bmm(out=strided)` is 1.6–4.2× slower and returns a fresh buffer);
  LM-head plan cache (`embed_head.py:72` passes `cache=None`) **≤0.4 ms** (index ≤1.0014);
  panel loop structure is a single bmm already (a Python loop over panels loses the batch parallelism,
  a K-split multiplies output traffic by C); cache keying is one dict lookup (unmeasurable).
- Even the sum of the whole lane (7.1 + 2.4 + 0.4 = 9.9 ms) is r_b8 1.114 → index 1.036 < 1.058.

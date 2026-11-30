# mini-vllm CPU 性能变化曲线

> 自动生成，数据源 `benchmarks/ledger/*.json`（append-only，含失败轮次）。
> 每轮都是同机、同模型、同线程的 ABBA 成对比较；`perf_index = 1.0` 表示与当轮 baseline 持平。

## 摘要

- 最近 accepted：`044012`，perf_index **1.115**
- 累计 accepted 倍数（几何链乘）：**1.955×**
- accepted / 总轮次：**6 / 28**
- 最新 B1：**15.16 tok/s**；B8：**70.82 tok/s**；prefill512 TTFT：**1342 ms**

## perf_index 曲线

![perf trend](figs/perf_trend.svg)

## 绝对吞吐曲线

![absolute throughput](figs/perf_abs.svg)

## 轮次明细

| # | run_id | 时间 | 决策 | perf_index | B1 tok/s (base→cand) | B8 tok/s (base→cand) | prefill ms (base→cand) | 精度 | 原因 |
| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- |
| 1 | `20261130-004831` | 2026-11-30T00:55:53 | accepted | 1.097 | 5.45 → 5.50 | 29.69 → 38.21 | 1409 → 1388 | 12/12 | perf_index=1.097 |
| 2 | `010008` | 2026-11-30T01:17:36 | inconclusive | 1.091 | 5.47 → 7.48 | 38.70 → 37.47 | 1368 → 1392 | 12/12 | perf_index=1.091 (B1 +36.6% real, CV 0.3%) but decode_b8 ratio 0.968<0.98 with baseline B8 CV=0.100>0.08 on a box at loadavg ~5.8; B8 executes byte-identical code so the delta is not causal - not merged, branch kept for a clean re-measure |
| 3 | `011820` | 2026-11-30T01:41:24 | accepted | 1.131 | 5.50 → 8.21 | 44.78 → 43.91 | 1373 → 1390 | 12/12 | perf_index=1.131; decode_b1 1.493 (CV 1.3%), decode_b8 sentinel 0.981 (CV 11.5%, A/A mean 1.000), prefill 0.988; accuracy 12/12 |
| 4 | `015004` | 2026-11-30T02:09:02 | inconclusive | 0.994 | 8.24 → 8.44 | 41.59 → 40.21 | 1384 → 1394 | 12/12 | perf_index=0.994<1.03; pass1 (baseline-first) B8 0.805/0.795 & B1 1.118, pass2 (candidate-first) B8 1.166/1.191 & B1 0.947 - sign flips with start order, so the measured deltas are order/thermal bias not the change; decode_b8 baseline CV 0.133 and decode_b1 candidate CV 0.083 both >0.08 on a loadavg 7.0 box; accuracy 12/12 exact so the change is safe but unproven |
| 5 | `021011` | 2026-11-30T02:23:30 | rejected | 0.931 | 8.22 → 7.46 | 40.12 → 35.79 | 1386 → 1390 | 12/12 | perf_index=0.931<1.03; decode_b1 0.908 regressed (8.22->7.46 tok/s, CV 0.032/0.059), decode_b8 0.892 regressed (40.12->35.79 tok/s), round perf_index 0.843/0.896/1.000/0.965 not consistent; accuracy 12/12 exact and pytest 219 passed, so the change is value-safe but slower in the real workload |
| 6 | `023005` | 2026-11-30T02:49:15 | inconclusive | 1.035 | 7.75 → 7.89 | 37.49 → 41.53 | 1361 → 1382 | 12/12 | perf_index=1.035 (retest; first run 1.055) >=1.03 and accuracy 12/12 exact, but decode_b8 candidate CV=0.123>0.08 and round perf_index 1.111/1.111/0.968/0.992 - not all rounds >1.0 - so G3/G4 do not pass; not merged |
| 7 | `025005` | 2026-11-30T03:03:03 | inconclusive | 0.944 | 8.14 → 8.75 | 47.55 → 37.98 | 1359 → 1388 | 12/12 | Two 4-round gates disagree wildly: run1 perf_index=1.051 (B1 +8.2%, B8 +5.9%, acc 12/12) but failed CV decode_b1.baseline=0.109>0.08 and round4=0.973; retest perf_index=0.944 (B8 0.799, rounds 0.987/0.974/0.907/0.902). Candidate B8 is stable at 38.06/37.98 tok/s in BOTH runs while baseline B8 swung 35.94->47.55 tok/s on byte-identical B8 code (guard x.size(0)==1 never fires), so the B8 delta is environmental, not causal; G3/G4 not provable -> not merged. |
| 8 | `031005` | 2026-11-30T03:24:35 | accepted | 1.278 | 7.10 → 10.01 | 39.57 → 57.26 | 1394 → 1364 | 12/12 | perf_index=1.278 (B1 7.10->10.01 tok/s 1.41x, B8 39.57->57.26 1.45x, prefill 1.02), all 4 rounds >1.2, CV<=7.4%, accuracy 12/12, pytest 219 |
| 9 | `033007` | 2026-11-30T03:39:15 | rejected | 1.002 | 10.08 → 10.11 | 56.68 → 56.29 | 1407 → 1393 | 12/12 | perf_index=1.002<1.03: B1 10.076->10.107 (+0.3%), B8 56.68->56.29 (-0.7%), prefill 1407.4->1392.7 TTFT (+1.05%); round perf_index 1.043/0.971/1.011/1.004 so round 2 <1.0; CV all <=6% (not noise-invalid, a measured null result). Accuracy 12/12 exact, pytest 219. |
| 10 | `034009` | 2026-11-30T03:54:16 | rejected | 1.007 | 10.05 → 10.00 | 56.75 → 57.59 | 1358 → 1345 | 12/12 | perf_index=1.007<1.03: B8 56.75->57.59 tok/s (+1.5%), B1 10.047->9.997 (-0.5%), prefill TTFT 1358->1345ms (+1.0%); round perf_index 1.012/1.007/1.049/0.977 (round4<1.0), CV<=5.7%; accuracy 12/12 exact, pytest 219. Dead -1 mask removal is real but ~1.5%, below gate. |
| 11 | `040006` | 2026-11-30T04:12:36 | accepted | 1.057 | 9.98 → 10.60 | 55.07 → 60.26 | 1381 → 1359 | 12/12 | perf_index=1.057 (B8 55.07->60.26 tok/s 1.094, B1 9.98->10.60 1.062, prefill TTFT 1.017), all 4 rounds >=1.049, CV<=4.3%, accuracy 12/12, pytest 220; 033007's 4-panel head path was a dead size(0)>=64M predicate, now element-based |
| 12 | `042006` | 2026-11-30T04:33:04 | accepted | 1.046 | 10.73 → 12.21 | 62.85 → 61.62 | 1363 → 1328 | 12/12 | perf_index=1.0462 (B1 10.70->12.18 tok/s 1.138, B8 0.980 path-untouched, prefill 0.974), rounds 1.048/1.067/1.045/1.031 all>1.0, CV<=3.4%, accuracy 12/12, pytest 220; M=1 pad predates the column panels and only doubled FLOPs once panels supplied the parallelism |
| 13 | `044012` | 2026-11-30T04:49:19 | accepted | 1.115 | 12.51 → 15.16 | 62.45 → 70.82 | 1355 → 1342 | 12/12 | perf_index=1.1153 (B8 62.45->70.82 +13.4%, B1 12.51->15.16 +21.2%, prefill 1.007), all 4 rounds 1.114-1.134, CV<=2.9%, accuracy 12/12 exact, pytest 220 passed; root cause: finally block re-installed a DeviceContext TorchFunctionMode so every torch op paid a python dispatch |
| 14 | `045003` | 2026-11-30T05:03:00 | rejected | 0.919 | 14.28 → 14.31 | 69.44 → 53.96 | 1353 → 1359 | 12/12 | perf_index=0.919<1.03: decode_b8 0.777 regressed consistently in all 4 rounds (0.771/0.784/0.763/0.796) and B1 flat (1.012/1.003/0.979/0.988), so the alloc-churn hypothesis is dead: glibc's adaptive mmap threshold already recycles the per-layer gather block, and index_select(out=) is slower than advanced indexing on the B8 gather shape. Accuracy 12/12 exact (token_agreement 1.0) and pytest 220 passed, so the change is value-safe but a real slowdown - not merged, branch kept. |
| 15 | `051009` | 2026-11-30T05:19:55 | rejected | 1.013 | 15.17 → 15.74 | 69.81 → 70.24 | 1344 → 1349 | 12/12 | perf_index=1.013<1.03: decode_b1 15.172->15.738 tok/s (+3.7%, CV 1.4%/1.9% - the panel-count effect is real and direction-consistent in all 4 rounds) but B8 is flat (1.006, path untouched) and prefill 0.996, so the cube-root perf_index is 1.013; accuracy 12/12 exact and pytest 220 passed, so the change is value-safe and worth stacking in a later round that also moves B8 |
| 16 | `052008` | 2026-11-30T05:25:08 | rejected | — | — → — | — → — | — → — | None/None | approved weight-major panel GEMM falsified by microbench (rows>=2 2.0-2.4x slower); reverted before gate, no merge |
| 17 | `053005` | 2026-11-30T05:37:36 | rejected | 0.992 | 14.96 → 14.90 | 69.45 → 68.74 | 1341 → 1356 | 12/12 | perf_index=0.992<1.03; RoPE q\|k fusion removed ~10 dispatches/layer but all three cases moved together slightly negative (B8 0.990, B1 0.996, prefill 0.989, CV<=5.2%), so the cat/split copies offset the saved dispatches - value-safe but not a win |
| 18 | `054005` | 2026-11-30T05:55:02 | rejected | 0.900 | 14.98 → 15.06 | 67.49 → 48.77 | 1346 → 1343 | 12/12 | perf_index=0.900<1.03: decode_b8 0.723 (67.49->48.77 tok/s, ratio 0.701/0.676/0.740/0.755 in all 4 rounds - a real, consistent 28% regression), decode_b1 flat 1.005, prefill flat 1.001; accuracy 12/12 exact and pytest 220 passed, so the change is value-safe but the A-operand panel orientation is a genuine slowdown in the real decode workload, not noise |
| 19 | `060012` | 2026-11-30T06:08:29 | rejected | — | — → — | — → — | — → — | None/None | no_approved_proposal: gemm p16 ~+4% B8 (perf_index ~1.013) and runtime store-slot hoist is a re-run of 034009 (1.007); all other directions measured <2% or abstained - no change can clear 1.03 without burning a gate on a sub-threshold edit |
| 20 | `061009` | 2026-11-30T06:20:47 | rejected | — | — → — | — → — | — → — | None/None | no merge: only non-abstaining proposal (gemm packed-panel weight cache, rows>=4) is bit-exact and measured +7.6% on B8 but leaves B1/prefill at 0%, so expected perf_index~1.025 (<=1.031 even with the known B1 +2% candidate bias) while costing +2.38GB resident weights (halves CPU KV budget); sub-threshold edit not worth a gate, per 060012/052008 precedent |
| 21 | `063006` | 2026-11-30T06:41:17 | rejected | 0.997 | 15.25 → 15.20 | 70.48 → 70.35 | 1353 → 1360 | 12/12 | perf_index=0.997<1.03 (decode_b8 0.998, decode_b1 0.997, prefill 1.000; CV<=2.7% all cases, accuracy 12/12 exact): the fused single-dispatch K/V store halves store calls (56->28, microbench 112.9us->42.5us/layer, 2.65x) but the store is only ~2ms/step of a ~101ms B8 step, so the earlier 10.7% no-op profile bound was an over-estimate - a measured null result, not noise |
| 22 | `065006` | 2026-11-30T06:54:49 | rejected | — | — → — | — → — | — → — | None/None | no_approved_proposal: run-view KV only +3.4% B8 => perf_index ~1.011; rows-aware head panels re-run of gated 051009 (1.013); 4 lanes abstained with measured sub-percent overhead - no single variable can clear 1.03 |
| 23 | `070004` | 2026-11-30T07:04:58 | rejected | — | — → — | — → — | — → — | None/None | no_approved_proposal: all 8 lanes returned measured abstains; 1.03^3=1.0927 with prefill pinned ~1.00 means one case needs +9.27%, and the best measured levers are 1.011-1.025 (065006 KV view, 051009 head panels, 061009 packed panels +2.38GB) - no single variable clears the bar |
| 24 | `071008` | 2026-11-30T07:15:49 | rejected | — | — → — | — → — | — → — | None/None | no_approved_proposal: 7/8 lanes returned measured abstains (best levers 1.006-1.011 against a 1.0927 product bar) and the single proposal (per-layer bmm panel tiers) was falsified by TL A/B on the real fp32 engine - rows==1 at 2 panels measured 0.700x B1, 4 panels 0.940x B1/0.968x B8 - so no variable was approved and no gate was burned |
| 25 | `072008` | 2026-11-30T07:29:00 | rejected | — | — → — | — → — | — → — | None/None | no_approved_proposal: all 8 lanes returned measured abstains and the panel converged on the same roofline. prefill_512 is 77% sgemm at 435 GFLOPS vs a 444-476 GFLOPS microbench of the same shapes (deleting 100% of the remaining non-GEMM work caps prefill at +22%; scheduler share <=0.1%); decode_b8 streams ~2.38GB of weights per 113ms step (21GB/s) with per-op efficiency already 39-63GB/s and the named _naive_decode metadata hoist bounded by 063006's ~2ms/step; the KV/attention lane is capped at ~5% (264MB/step gather = 4.9% of the step) with its dispatch cuts already falsified (053005 0.992, 063006 0.997, 065006 +3.4%). With prefill pinned ~1.00 the gate needs 1.03^3=1.0927 on one decode case against a measured lever population of 1.006-1.025, so no gate was burned. |
| 26 | `073004` | 2026-11-30T07:35:46 | rejected | — | — → — | — → — | — → — | None/None | no_approved_proposal: 7/8 lanes measured abstain, 8th is reporting-only and cannot satisfy G3; fresh per-op measurements (bmm 68.8ms + KV gather 12.9ms + store 5.9ms + SDPA 4.3ms of a 113ms B8 step; scheduler+sampler+metadata <=0.42ms/step; non-GEMM residue <=1.9% if fully deleted; attention lane cap 4-5%; third weight layout falsified at 1.32-1.44x slower) confirm the roofline, and 1.03^3=1.0927 on one decode case exceeds the whole measured 1.006-1.025 lever population; no gate burned |
| 27 | `074008` | 2026-11-30T07:51:24 | rejected | 1.024 | 14.96 → 14.89 | 69.62 → 74.07 | 1350 → 1332 | 12/12 | perf_index=1.024<1.03: decode_b8 69.62->74.07 tok/s (1.064), decode_b1 flat (0.996), prefill 1.013; all CV<=4.8%, rounds 1.052/1.022/1.042/0.998 so not all >1.0; accuracy 12/12 exact (THP hint is bit-exact); real but sub-threshold - kept as a stack candidate |
| 28 | `080007` | 2026-11-30T08:08:49 | rejected | 1.024 | 14.83 → 15.48 | 69.93 → 70.86 | 1362 → 1340 | 12/12 | perf_index=1.024<1.03 |

## 读图规则

- 每个点都是**当轮** baseline 的比值，不是跨历史绝对值的比较；
- 绿色为 accepted，红色为 rejected/inconclusive；失败轮次也保留，禁止只画成功点；
- perf_index 的几何平均包含 B1、B8、prefill 三项，单项刷分会被其他项抵消；
- 曲线的纵向跳变若伴随 CV>8%，该点标为 inconclusive，不能作为发版依据；
- 累计倍数只乘 accepted 的 perf_index，用于看长期方向，不替代逐轮门禁。


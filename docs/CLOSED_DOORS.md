# 已关闭的门（CLOSED_DOORS）

本表只登记**已实测**的死路：下一轮不得重新提案，除非新的**成对**测量超过该行 ceiling。
ceiling 写成"该 case 比值 / 折算 index"；`*` 表示由实测差值算出的上界（投影），不是门禁读数。
与旧记录冲突时以本表为准；更正不删旧值，只在行内注明作废。
`115006` 指 `benchmarks/results/gates/115006/no_gate.json`，其余 `NNNNNN` 指 `benchmarks/ledger/NNNNNN.json`。

| # | 门 | 实测 | ceiling | 证据 |
| --- | --- | --- | --- | --- |
| 1 | b8 attention+KV 换密排镜像读 | 每层 571.0→200.7 µs（view 16.1 + SDPA 184.6），6/6 对逐位相同；12.2 ms 只省 4.3–7.9 ms | 1.017–1.025*；整块 12.2 ms 全免费也只有 1.0397* | `gates/115006`（attention_kv） |
| 2 | b8 分页零拷贝 gather（精确 token、不 padding） | 只有 0.78–0.83x；22 步中 0 步是单段升序（may_append 在 token 129 给新块） | ~1.01–1.02* | `gates/115006`（paged_zero_copy_unreachable） |
| 3 | b8 linear M=8 换 panel / oneDNN / 转置 | P8→P32 省 5.65 ms（step 的 5.1%）；oneDNN、W@xᵀ 均在 ±3%；33–35 GB/s 是 M=8 sgemm 效率 | 1.019（084008 记录值，未烧 gate）；布局类 ±3% 噪声 | `084008.json`、115006 gemm_linear |
| 4 | b8 常驻 packed 权重（去掉每次转置 copacking） | b8 linear +7.6%，但 +2.38 GB 常驻（KV 预算减半）；pack-on-demand 是转置拷贝，净 −371 ms | ~1.025* < 1.03 | `061009.json`、`113036.json` |
| 5 | **b1 LM head rows==1 换 8/16 panel（bit-exact；数字已按 120804 分母修正）** | shipped 默认是 4 panel。同向测量：微基准（122800 head-panel / head-alt，loadavg 2.3–2.7）4 panel 11.63–11.93 ms（52.4–53.5 GB/s）→ 8 panel 9.58–9.63 ms（64.6–65.0 GB/s）→ 16 panel 9.63 ms（64.6 GB/s）；同一段代码在高 loadavg 下漂到 11.27/11.22 ms（55.2/55.5 GB/s），不得与 9.58–9.63 拼成区间；8/16/32 是平台（p8/p16 = 0.997–1.002），64/128 失去 bit-exact（maxdiff 7.15e-07）。in-situ 成对值（115006，79.74 ms step）16.47→13.05 ms = 3.42 ms。同一进程只读复扫同一 0.6223 GB：`torch.sum` 9.22–9.53 ms = 67.5 GB/s，bmm16 9.53 ms = 65.3 GB/s ⇒ panel 路径已 ~97–100% 读墙，13.05 ms 是负载抬高的读数。按真实 b1 step **63.4455 ms**（`gates/120804` baseline 15.7616 tok/s）归一：delta 2.0–3.42 ms 按产生 3.42 ms 那次同 run 的 **79.74 ms step** 归一 = **2.5–4.29%**，r_b1 1.026–1.045，index **1.0085–1.0147**（把 3.42 ms 除以更快的 63.4455 ms step 得到的 1.019 属跨负载拼接，作废）。旧句"head 已 64.6 GB/s ≈ 63.1 GB/s 读墙"作废（64.6 GB/s 是 0.6223 GB / 9.63 ms 的**地板**，不是测量）；绝对 ms 随 loadavg 从 9.2 漂到 22.7，只有比值可跨轮比。130009 记录的真交错 A/B（同进程每对交替、8 次/臂）复现同向，B/A=1.1963；同进程 4p/8p 各 5 次最小值为 11.275/9.231 ms（67.4 GB/s ≈ 同进程 `torch.sum` 66.8 GB/s 读墙），bit-exact；这些 ms 是 loadavg≈3.8 的另一个负载点，11.275 是 4p（不是 #5 里的 8/16p 高负载 11.27/11.22），三者不得拼区间。125347 的 4<8 分块微基准及其“未复现”结论**作废**（见作废登记）；同轮 engine ABBA（4p 59.845 / 8p 58.330，n=16）方向与 #5 相同 | 实测差值折算 **1.0085–1.0147**；把到 9.86 ms 地板的 6.61 ms（10.42%）全拿到才 1.0374*，从未测到 | 115006 sampling_head；`gates/120804`（step 分母）；122800 head-panel + head-alt 微基准；`gates/130009`（真交错 A/B，B/A 1.1963） |
| 6 | b1 body 换 16/24/32 panel | 逐层 0.311→0.307 ms 作废（0.311 ms/层 折算 ≈202 GB/s，是实测 50–63 GB/s 读墙的 3.2–4×）；同一 115006 复测只支持 8 panel 已 8 线程饱和、8 ≥ 16 ≥ 32，差值低于该 lane 可分辨下限 | 无 index 价值（8 panel 已饱和；原 0.11 ms 由作废的逐层值推得） | 115006 sampling_head.body_half |
| 7 | b1 head 权重作 A（W@xᵀ 方向） | b1 1.044、b8 1.013、prefill 1.000；maxdiff 7e-5 | 1.024（080007 gate rejected） | `080007.json` |
| 8 | b1 attention/SDPA 与 `_cache_view` | SDPA 占 step 3.45%，33 MB/62.7 GB/s = 0.53 ms 地板 → 收益 ≤2.6%；`_cache_view` 门禁 812/812 命中 = 0 ms | ≤2.6%；0 ms | `110009.json`、115006 b1_correction |
| 9 | THP 2 MB 大页（权重+KV） | 归档 1.0240；忠实复跑 2 MB 仅快 1.021x，负载下 +0.4%（1.0041）；基线 AnonHugePages=0 | 1.004（复跑），不可再提 | `074008.json`、115006 thp_today |
| 10 | torch.compile / 整图融合 | 1.006–1.009；每步 ≥28 次 graph break（tolist()/item()/int(min)），CPU 上 `platform.compile_enabled()` 关闭 | 1.009 | `110009.json`、115006 structural_block |
| 11 | 主机侧：调度/后处理/采样/分配器/API/NUMA | schedule 0.0082–0.0117 + postprocess 0.0177–0.0280 ms = step 的 0.015%；**连整个 LM head 之后的尾巴一起删**（prepare_decode 0.082 + prepare_sample 0.035 + sampler 0.357 + tolist 0.006 + schedule 0.024 = 0.504 ms，其中 argmax 0.217 不可省）也只值 1.0081*；API 不在门禁路径；NUMA 单节点 | 1.0081*；各 lane ≤1 ms | `110009.json`、`091006.json`、122800 sampling-tail 实测 |
| 12 | prefill 非 GEMM（107.7 ms）与手写分块 causal attention | 非 GEMM 全删 1.0280*；手写 causal −6.2% TTFT → 1.020*；packed 算子 +5.4% → ceiling 1.017* | 1.0280*（仍 < 1.03） | `093004.json`、`102001.json`、`113036.json` |
| 13 | 删 key_mask / 死分支清理 | 门禁 8 条 prompt 全 128 token，mask 恒真；删 0.0 ms | 0.0 ms（只算正确性清理） | 115006 attention_kv.key_mask |

不占行但同样关闭：低精度/量化（bf16 权重、低精度 KV）不是被实测否决，而是被
`docs/RELEASE_STANDARD.md` §3.3 与门禁资格挡在门外（`docs/SCHEDULED_CYCLE_PROMPT.md` 99–107 行）；
它的入口是单独改门槛的提案，不是重测。

## 作废登记（ledger 与 no_gate 原样保留；冲突以本表为准）

- **125347 head 微基准 +「8-panel 未复现」结论（micro 段与结论作废，engine 段保留）**：
  `gates/125347/no_gate.json` 的 `lane_summary.sampling_head.micro`（`ledger/125347.json` notes (5)
  同句）自称 “head-only A/B ... n=20 interleaved”，实为 `/tmp/head125/probe.py` 的
  `for P in [4,8,16]: bench(P,20)`：每臂 20 次**连续分块**，不是交错。`micro.json` 的 `ms_all`
  在 P4 臂内从 11.32 单调升到 13.32 ms（首/末 5 次中位数 11.56→13.00，Spearman=0.90），臂内漂移
  1.44 ms 是 4 vs 8 中位数差 0.25 ms 的 **5.7 倍**，臂序与漂移完全混杂，故“4 panel 更快”不成立
  （bit-exact/maxdiff=0.0 仍有效，只作废时间排序）；“engine 读数相反 ⇒ #5 未复现”作废
  （|index| ≤ 1.0086 仍落在 #5 ceiling 内，但只能由 engine ABBA 的 1.5 ms 支持）。同轮 engine
  ABBA（n=16，4p 59.845 / 8p 58.330）方向与 #5 **相同**；130009 记录的真交错 A/B（B/A=1.1963）
  复现 #5（其 11.275/9.231 是 `bench.py` 分块最小值，勿与交错比值混为同一次配对）。#5 仍关，
  ceiling **1.0085–1.0147 不变**。

## 重开规则（唯一入口）

1. 新的**成对**测量（同形状、8 线程、同门禁参数，或同进程 interleaved A/B）必须**超过**该行
   ceiling；raw/JSON 落到 `benchmarks/results/gates/<run>/`，ledger 写明"超过 CLOSED_DOORS #N
   的 <ceiling>"及超出量。否则 TL 直接拒。
2. 单点微基准不能替代 gate：ceiling 是 index，必须同时给该 case 比值与按 step 归一的折算 index；
   只给 ms 差值的，按当轮 b1/b8 step 归一（b1 的 step = 1000 / `decode_b1.decode_tok_s`，
   120804 下为 63.4455 ms，不是 62.8 ms）。
3. 算术/措辞/方法更正不算重开：#5 就是这种更正（旧句 64.6 GB/s 作废；125347 的 4<8 分块微基准作废，见作废登记），门仍然关着。
4. 一行被新测量超过后只更新 ceiling 与证据，不删行；同一实验不得在无新测量时重跑。
5. 绝对 ms 在本机**不是**测量量：同一段 16-panel 代码在 loadavg 2.0→3.6 之间从 9.62 漂到
   12.26 ms（122800 head-panel lane 5 组独立复测）。跨轮只能比比值，且必须在 ledger 记 loadavg。

## 已登记但**不**在本轮修的测量口径问题（各自需要单独提案）

- `docs/RELEASE_STANDARD.md:201` 要求"每一轮 geomean > 1.0"，而 `scripts/run_gate.py:213-218`
  实际只要求 `median(round perf_index) > 1.0`；代码是更弱的规则。任何 P(pass|no change) 都必须
  说明按哪条算。修它要改门禁语义，属于单独提案，本轮不动。
- 估计量：pooled-median 的空分布 sd 2.6pp vs per-round 配对 geomean 1.9pp（115006
  `estimator_comparison`）。换估计量同样是改评测口径，需单独提案。

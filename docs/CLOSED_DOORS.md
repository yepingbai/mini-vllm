# 已关闭的门（CLOSED_DOORS）

本表只登记**已实测**的死路：下一轮不得重新提案，除非新的**成对**测量超过该行 ceiling。
ceiling 写成"该 case 比值 / 折算 index"；`*` 表示由实测差值算出的上界（投影），不是门禁读数。
与旧记录冲突时以本表为准；更正不删旧值，只在行内注明作废。
`115006` 指 `benchmarks/results/gates/115006/no_gate.json`，其余 `NNNNNN` 指 `benchmarks/ledger/NNNNNN.json`。

| # | 门 | 实测 | ceiling | 证据 |
| --- | --- | --- | --- | --- |
| 1 | **b8 attention+KV 换密排镜像读（133419 已 in-situ 实测；镜像已于 172002 落地，perf_index 1.0436，本行保留的是上岸前的实测与反事实；分母与结论已修正）** | 每层 571.0→200.7 µs（view 16.1 + SDPA 184.6），6/6 对逐位相同（115006）。旧的"12.2 ms 只省 4.3–7.9 ms"是 588 MB/≈48 GB/s 的**带宽投影**，不是实测块；同 run 同形状的块是 3 段：paged gather 12.83 + KV store 5.33 + SDPA 5.11 = **23.07 ms（step 的 18.0%）**，与 131730 的 24.33 = 13.17+6.52+4.64 相差 5%（133419 step-clock，128.2 ms step，loadavg 12.2）。133419 mirror-ab 在门禁配置的真引擎里做**同进程逐步交错 A/B**（n=28 对，loadavg 14.3）：shipped 120.82 → mirror 110.72 ms，成对比值 1.0901（该 run 省 10.10 ms）；独立逐层 5 臂块探针（n=100）比值 1.396 → 块自身尺度只省 **4.08 ms/step**，折算 step 比值 1.0693。按 3 case 立方根：b1 无收益（`_cache_view` 1680/1680 命中、0 gather，b1 的 1.069 是测不准的 bias；**这个 0 收益是门禁口径**——1680/1680 是 `--no-prefix-cache` 下单序列连续块表的读数，`052002` 证明同一份代码开前缀缓存只有 420/1260，口径见「计数口径登记」）、prefill 因镜像填充 r_pre≈0.996，最有利的 1.0901 也只给 **index 1.0278 < 1.03** | **上岸后残留仅 mirror append 2.643 ms/step → ceiling 1.0162（045851），落在 4 轮 MDE 1.0423 之内**；1.0278（实测 in-situ，b8 单 case 最优）是上岸前的读数，不得再当作未取用的杠杆引用；删除上限 1.052（gather+store 18.17 ms 全删，不可实现），1.083 需连 SDPA 一起删；1.0397 作废** | `gates/133419`（mirror-ab 交错 A/B + step-clock 分解）；`gates/115006`（attention_kv）；`ledger/131730` |
| 2 | b8 分页零拷贝 gather（精确 token、不 padding） | 只有 0.78–0.83x；22 步中 0 步是单段升序（may_append 在 token 129 给新块） | ~1.01–1.02* | `gates/115006`（paged_zero_copy_unreachable） |
| 3 | b8 linear M=8 换 panel / oneDNN / 转置 | P8→P32 省 5.65 ms（step 的 5.1%）；oneDNN、W@xᵀ 均在 ±3%；33–35 GB/s 是 M=8 sgemm 效率 | 1.019（084008 记录值，未烧 gate）；布局类 ±3% 噪声 | `084008.json`、115006 gemm_linear |
| 4 | b8 常驻 packed 权重（去掉每次转置 copacking） | b8 linear +7.6%，但 +2.38 GB 常驻（KV 预算减半）；pack-on-demand 是转置拷贝，净 −371 ms | ~1.025* < 1.03 | `061009.json`、`113036.json` |
| 5 | **b1 LM head rows==1 换 8/16 panel（bit-exact；数字已按 120804 分母修正）** | shipped 默认是 4 panel。同向测量：微基准（122800 head-panel / head-alt，loadavg 2.3–2.7）4 panel 11.63–11.93 ms（52.4–53.5 GB/s）→ 8 panel 9.58–9.63 ms（64.6–65.0 GB/s）→ 16 panel 9.63 ms（64.6 GB/s）；同一段代码在高 loadavg 下漂到 11.27/11.22 ms（55.2/55.5 GB/s），不得与 9.58–9.63 拼成区间；8/16/32 是平台（p8/p16 = 0.997–1.002），64/128 失去 bit-exact（maxdiff 7.15e-07）。in-situ 成对值（115006，79.74 ms step）16.47→13.05 ms = 3.42 ms。同一进程只读复扫同一 0.6223 GB：`torch.sum` 9.22–9.53 ms = 67.5 GB/s，bmm16 9.53 ms = 65.3 GB/s ⇒ panel 路径已 ~97–100% 读墙，13.05 ms 是负载抬高的读数。按真实 b1 step **63.4455 ms**（`gates/120804` baseline 15.7616 tok/s）归一：delta 2.0–3.42 ms 按产生 3.42 ms 那次同 run 的 **79.74 ms step** 归一 = **2.5–4.29%**，r_b1 1.026–1.045，index **1.0085–1.0147**（把 3.42 ms 除以更快的 63.4455 ms step 得到的 1.019 属跨负载拼接，作废）。旧句"head 已 64.6 GB/s ≈ 63.1 GB/s 读墙"作废（64.6 GB/s 是 0.6223 GB / 9.63 ms 的**地板**，不是测量）；绝对 ms 随 loadavg 从 9.2 漂到 22.7，只有比值可跨轮比。130009 记录的真交错 A/B（同进程每对交替、8 次/臂）复现同向，B/A=1.1963；同进程 4p/8p 各 5 次最小值为 11.275/9.231 ms（67.4 GB/s ≈ 同进程 `torch.sum` 66.8 GB/s 读墙），bit-exact；这些 ms 是 loadavg≈3.8 的另一个负载点，11.275 是 4p（不是 #5 里的 8/16p 高负载 11.27/11.22），三者不得拼区间。125347 的 4<8 分块微基准及其“未复现”结论**作废**（见作废登记）；同轮 engine ABBA（4p 59.845 / 8p 58.330，n=16）方向与 #5 相同 | 实测差值折算 **1.0085–1.0147**；把到 9.86 ms 地板的 6.61 ms（10.42%）全拿到才 1.0374*，从未测到 | 115006 sampling_head；`gates/120804`（step 分母）；122800 head-panel + head-alt 微基准；`gates/130009`（真交错 A/B，B/A 1.1963） |
| 6 | b1 body 换 16/24/32 panel | 逐层 0.311→0.307 ms 作废（0.311 ms/层 折算 ≈202 GB/s，是实测 50–63 GB/s 读墙的 3.2–4×）；同一 115006 复测只支持 8 panel 已 8 线程饱和、8 ≥ 16 ≥ 32，差值低于该 lane 可分辨下限 | 无 index 价值（8 panel 已饱和；原 0.11 ms 由作废的逐层值推得） | 115006 sampling_head.body_half |
| 7 | b1 head 权重作 A（W@xᵀ 方向） | b1 1.044、b8 1.013、prefill 1.000；maxdiff 7e-5 | 1.024（080007 gate rejected） | `080007.json` |
| 8 | b1 attention/SDPA 与 `_cache_view` | SDPA 占 step 3.45%，33 MB/62.7 GB/s = 0.53 ms 地板 → 收益 ≤2.6%；`_cache_view` 门禁 812/812 命中（`115006` 的 `b1_correction`，不是 `110009`）= 0 ms（读作「门禁口径下已无可回收时间」；**不是**「分页 KV 读本身免费」——`:196` 只在块表是一段连续升序游程时返回视图，碎片化后回落到 `_gather_cached`，`051007` 定价这段差 ~1.5 ms/step。口径见「计数口径登记」） | ≤2.6%；0 ms | `110009.json`、115006 b1_correction |
| 9 | **THP 2 MB 大页（权重+KV）**（errata：1.004 是复跑值，不是本变量最好实测） | 归档 1.0240；忠实复跑 2 MB 仅快 1.021x，负载下 +0.4%（1.0041）；基线 AnonHugePages=0。**同一变量在 231304 的大页权重 arena 上实测 index 1.0177**（b1 1.0329 / b8 1.0247 / prefill 0.9959，12/12 exact，989 green），按候选侧 +0.736 pp bias 折算 **1.0103** | **1.0177 raw / 1.0103 de-biased（231304 实测）；1.004（074008/115006 复跑）降为该变量的下界读数，不再是本行 ceiling。两者都 < 1.03，门仍关** | 231304（arena 实测）；`074008.json`、115006 thp_today（复跑）；101136/102416/103024 `no_gate.json` deferred_findings（errata 三次上报） |
| 10 | torch.compile / 整图融合 | 1.006–1.009；每步 ≥28 次 graph break（tolist()/item()/int(min)），CPU 上 `platform.compile_enabled()` 关闭 | 1.009 | `110009.json`、115006 structural_block |
| 11 | 主机侧：调度/后处理/采样/分配器/API/NUMA | schedule 0.0082–0.0117 + postprocess 0.0177–0.0280 ms = 0.0259 ms = **b1 step 63.4455 ms 的 0.041% / b8 99.69 ms 的 0.026%**（erratum：旧文误记为 0.015%，低 2.7×，结论不变）；**连整个 LM head 之后的尾巴一起删**（prepare_decode 0.082 + prepare_sample 0.035 + sampler 0.357 + tolist 0.006 + schedule 0.024 = 0.504 ms，其中 argmax 0.217 不可省）也只值 1.0081*；API 不在门禁路径；NUMA 单节点 | 1.0081*；各 lane ≤1 ms | `110009.json`、`091006.json`、122800 sampling-tail 实测、`gates/133419`（b1_host_tail_case_ratio 1.008059、index 1.004306） |
| 12 | prefill 非 GEMM（~15 个必做逐元素算子，**不是单一变量**）与手写分块 causal attention | 现行 876.6 ms 锚点下：census 的 non-GEMM elementwise 77.7 ms 全删 → **1.0314**（121236）、elementwise+KV 107.3 ms 全删 → **1.0445**（104154）；两者都是物理不可实现的上界（删掉 layernorm/rope/silu/residual 等必做算子），不是可实现的杠杆。手写 causal −6.2% TTFT → 1.020*；packed 算子 +5.4% → ceiling 1.017*。旧的 1.0280* **作废**：它开在 1356.6 ms 的 pre-091641、8 线程锚点上（`093004.json`），属本表「VOID 锚点」族 | 门仍关，理由改为**它不是一个变量**（~15 个必做算子，删 100% 不可实现），不再是「数字差一点点」；可实现单变量 ≤1.017* | `121236`、`104154`、`102001.json`、`113036.json`、`093004.json`（仅作历史，其 1.0280 不作分母） |
| 13 | 删 key_mask / 死分支清理 | 门禁 8 条 prompt 全 128 token，mask 恒真；删 0.0 ms | 0.0 ms（只算正确性清理） | 115006 attention_kv.key_mask |
| 14 | **解码前缀 ATen dispatch 削减（`Qwen3Attention` 前导 q/k RMSNorm+RoPE 合并成一次调用；b1 每层 `block_tables[0].tolist()`/`context_lens[0].item()` 提前取出）** | 合并后每层 dispatch 49→36（−13，×28 = −364/step），交错 min-of-9：T=1 **+1.77 ms/step**、T=8 **+2.36 ms/step**（另两轮 2.80/2.80、3.28/3.66），T=128 合并无益（−0.04 ms），**T=512 合并路径反向 −51.7 ms/step**（每层 17.25→19.10 ms）：q\|k 是 32 头缓冲区里的跨步视图，长 prefill 上跨步读代价超过省下的 dispatch，TTFT 379→431 ms 会**破 0.95 地板**，故必须按 T≤8 加护栏（加护栏后 T=128/512 的 dispatch 39→39 不再变化；逐位性只在 T=1/2/8 上验过 6/6，T=128/512 没有逐位探针）。正确性：合并路径与拆分路径 q/k/v/out **逐位相同**（T=1/2/8 × use_qk_norm 真/假，共 6/6，maxdiff 0.0），真实 Qwen3-0.6B 上 12/12 exact、token_agreement 1.0000，468 项基线测试绿（加 4 项候选 pin 后 472） | b1 1.029–1.056、b8 1.021–1.034（三轮 1.77/2.80/3.28 ms 与 2.36/2.80/3.66 ms；比值取 `step/(step−Δ)`；**分母口径已按 103024 corr 更正：记录值 1.0296 用的是同轮 61.95/112.3 ms，按门禁自己的 63.4455/99.69 ms 重算是 1.03066 raw、去 +0.736 pp bias 后 ~1.025，仍 < 1.03；61.95/112.3 只作该轮 in-run step，不再作归一化分母**）⇒ **index 1.017–1.03066\* raw（~1.025 de-biased）< 1.03；1.030 不是“接近 1.03”的读数，勿引**，最有利的一轮 b1·b8 = 1.0915 距 1.0926 仍差 0.1%；prefill 实测比值 1.0001 是**计时噪声**，不等于护栏路径的逐位值；1.03 要求 **b1·b8 ≥ 1.03³/1.0001 = 1.0926**，本杠杆三轮都够不着。leverage 天然只作用于解码，与本表 #13 同属"门由测量关闭"：要重开须先改仪器（perf_index 的 prefill 项使纯解码收益不可测），不是重测本杠杆 | `gates/192001`（`probe_merge_ceiling.py` 交错 min-of-9 + `probe_bit_exactness.py` + `probe_prefill_crossover.py`；可用补丁与 pin 测试存于同目录 `candidate_dispatch_merge.patch`/`candidate_pin_test.py`；**`git apply --check` 已不再通过**（2026-12-02 实测 `error: patch failed: mini_vllm/layers/layernorm.py:21` / `patch does not apply` / `error: patch failed: mini_vllm/models/qwen3.py:64`，exit 1；与 103024 corr 的“082254 之后失效”一致），重开需先重做补丁） |

| 15 | **b1 小算子/写法级微优化（RMSNorm/RoPE 等「改写法省 dispatch」类）** | 在位把 16.9 ms 小算子类量成 dispatch 计数：RMSNorm 每调用 36.7 µs = 6 次 dispatch × ≈6 µs，单个 `mul [1,1024]` 在位 9.7 µs、孤立 2.6 µs，`empty_like` 4.0 µs；且**不是线程唤醒**（0.09 ms 的 8 线程 bmm 之后紧跟的 tiny op 仍 3.7 µs，`big+tiny` 0.085 ms vs `big` 单独 0.091 ms），线程数 1/2/4/8 下 tiny op 全是 2.4–2.6 µs。在位换写法实测：`F.rms_norm` 4.84→4.33 ms / 113 次（−0.5 ms = 4.4 µs/次），去 `cat` 的 RoPE 反而 +0.4 ms（2.50→2.89），两者都落在 0.65 ms 的轮间噪声内（baseline 55.92 vs recheck 55.27）。同一轮测到读取上界：1.76 GB `sum` = **70.3 GB/s**（25.0 ms），0.6223 GB head 的 panel8 bmm = **69.4 GB/s**（8.97 ms = 上界 99%），而 b1 在位是 linear_small 62 GB/s（88%）、head 58 GB/s（83%）；单层 25 MB 的 273 GB/s 是 L3 驻留，一步流 2.38 GB 用不上 | **1.0277\***（两变量都砍的投影：norm 2.9 + rope 1.5 ms）；单变量最好（norm 6→2 次 dispatch，2.9 ms）**1.0179\***；写法级实测 **1.003**。要过 1.03 需 b1 不高于 51.16 ms，即砍掉 4.74 ms = 小算子类的 28.1%，单变量规则下不存在这样的杠杆；**机制表述的更正见作废登记 BC1-E1**（成本不是 dispatch 数 × 6 µs 的可削减项，而是每个 op 约 5 µs 的环境税） | `benchmarks/results/gates/063015/b1_headroom.json`（汇总）、`bw_ceiling.json`、`b1_smallop_probe.json`、`dispatch_cost.json`、`transition_cost.json`、`insitu_norm_decomp.json` |
| 16 | **b8 解码的线程/内核接线（16 线程只给 GEMM；MKL `F.linear` 换 panel bmm）** | 先做**在位归因**（071007，8 线程，`b8_breakdown.json`）：b8 一步 101.3 ms = 线性 54.35 ms（7.05 GFLOP → **129.6 GFLOP/s**）+ LM head 17.20 ms（2.49 GFLOP → **145 GFLOP/s**）+ Attention 13.19 + RMSNorm 6.63 + RoPE 3.53 + Silu 1.97 + 其他 4.4 ⇒ **GEMM 占 70.7%**，且已在 M=8 sgemm 平台（139.2）的 **93–104%**，非 GEMM 只剩 29.3%。再看内核级：**孤立**同进程交错 min-of-5×30 里，同一 panel bmm 在 16 线程下快 **1.28–1.76×**（qkv 0.28→0.17 ms、gate_up 0.54→0.31、down 0.51→0.29、head 16.87→13.14 ms），MKL `F.linear` 则慢 **1.4–3.8×**（head 39.94 ms，8 线程）。但这些孤立小形状多数 L3 驻留（在位是逐层流 2.38 GB），**在位实测与之相反**：把 16 线程**只包在 GEMM 调用外**（真实 `_linear` 入口，非 GEMM 仍 8 线程）8 线程/16 线程同进程交错 6 臂（B A B A B A，两种顺序同号）：step **107.42 vs 98.89 ms，比值 0.9206**（−8%），b1 以外的其它 case 未测。线程切换本身不是原因：一次 8↔16 切换 7.5/32.3 µs，85 次/步 = **0.63 ms/步**（`thread_switch_cost.json`，该假设被自己的测量否掉，留档以免再被引用）。与 045010（全局 16 线程 b8 −1.2%）和 003246（20/24 线程 b8 0.9747/0.9709）合起来：**内核级 1.3× 的收益在引擎里拿不到**，孤立→在位的落差正是「重开规则 #2」警告的那种误判 | **0.9206 实测（−8%，在位，两种顺序）**；MKL 路线 0.42–0.69×（更差）；孤立内核 1.28–1.76× 不可用作 index | `benchmarks/results/gates/071007/{b8_breakdown.json,b8_gemm_ceiling.json,b8_scoped_threads.json,thread_switch_cost.json}` 与三个生成脚本 |

不占行但同样关闭：低精度/量化（bf16 权重、低精度 KV）不是被实测否决，而是被
`docs/RELEASE_STANDARD.md` §3.3 与门禁资格挡在门外（`docs/SCHEDULED_CYCLE_PROMPT.md` 109–119 行）；
它的入口是单独改门槛的提案，不是重测。

这条门在别处被引用为 **`prec`**（`docs/BRANCH_TRIAGE.md` 的 §4 表与
`benchmarks/results/gates/093001/branch_triage.json` 的 `doors` 都写 `prec`，本表记
`"prec": 1`，即 132037 那一条）。它**不占上表的 1–16 编号**，因为它不是"实测关闭"的门：
没有成对测量，也没有 ceiling，判据是资格（RELEASE_STANDARD §3.3），所以按上面那段
话处理——重开的入口是改门槛的提案，不是重测。读 `prec` 时按本条读。

## 计数口径登记（不是作废：只把「命中率」的测量条件写死）

本表里凡是写成「`_cache_view` N/N 命中 = 0 ms」的读数，都只在**下面这套口径**下成立。引用前先读这一节，
否则会得出「b1 的分页 KV 读结构上免费」这种过度结论。这段口径被写错过两次，两次都是同一个错——
**把一条只在单序列分支上的计数当成通用命中率**——只是第二次把主语从 b1 换成了 b8，反而离事实更远：

| 说法 | 出处 | 判定 |
| --- | --- | --- |
| 「b1 已经零拷贝，`0 / 2100` 次命中」 | `225740` lane D（b8 步内计数器） | 主语错：计数器没跑在 b8 上，见下条 |
| 「`0 / 2100` 是 **b8** 的层-步数」 | `000158` §7.384 的更正 | **错**：2100 是 **decode_b1** 的层-步数（1 序列 × 15 步 × 28 层 × 5 轮）。b8 上这个函数的调用数是 **0**，所以 b8 从来数不出命中率，也就数不出 2100 |
| 「b1 前缀缓存打开时第 1 个请求全中、后续全落空」 | `052002` | 对，且本轮在门禁几何上复现为 **420/2100** |

- **调用点唯一**：`mini_vllm/layers/attention.py:300`，在 `_naive_decode` 的 `if batch == 1`（`:290`）分支里。
  `b8` 走 `:312` 之后的 batch>1 分支（镜像行 `:326-339` 或分页 gather `:340-346`），**根本不进这个函数**：
  门禁几何实测 **0 次调用**，前缀缓存开/关都是 0（`012114`）。**在 b8 上能数出来的只有层-步数
  15 × 28 = 420（单轮），不是命中率**。
- **`2100` 是 decode_b1 的层-步数**：`225740` 自己的探针记录写着「0 hit / 420 miss on each of the 5
  baseline runs（420 = 15 decode steps × 28 layers）」（`gates/225740/proposals.json` 的
  `instrumentation`），即 **1 序列 × 15 解码步 × 28 层 × 5 轮**。门禁 `decode_b1` 是 1 条 prompt × 16 token，
  首 token 来自 prefill ⇒ 正好 15 个解码步。所以那个 0 是**真命中率，只是测在 prefix-ON 下**。
- **命中条件**：`attention.py:196` 的 `_cache_view` 只在块表是**一段从 `ids[0]` 开始的连续升序游程**时
  返回视图；遇到 `-1` 填充、前缀缓存复用、或块表被碎片化成两段（如 `[0,1,2,5,6]`）都返回 `None`，
  由调用方（`:301-302`）回落到 `_gather_cached`。填充只按 `length` 覆盖到的块检查，
  所以「表宽 > 序列」本身不导致落空（`tests/test_cache_view_scope.py` 钉住这三种形状）。
- **门禁口径（`--no-prefix-cache`，`scripts/run_gate.py:475`）下实测全中**：`012114` 用真引擎在门禁几何上
  重做 225740 的探针——`decode_b1` **5 个连续请求 2100/2100 命中、0 次回落**（每轮都 420/420，
  块表恒为 `[0,1,2,3,4]`）；`115006` 812/812、`133419` 1680/1680、`052002` 3 个顺序 `decode_b1`
  请求 1260/1260；`000158` 140/140（28 层 × 5 步）、tiny 几何 14/14；b8 0 调用。
  **注意 `812/812` 的出处是 `gates/115006/no_gate.json` 的
  `lane_summary.attention_kv.b1_correction` 字段（顶层 `b1_correction` 是 `null`，裸字段名解析不到它），
  不是 `110009`**——
  `110009` 是个 618 字节、既没有 `812` 也没有 `_cache_view` 的文件，`000158` 引错了。
- **同一份代码打开前缀缓存就不是全中**：`012114` 同一探针在 `enable_prefix_caching=True`（引擎默认，
  `mini_vllm/config.py:47`）下是 **420/2100**——第 1 个请求 420/420，第 2–5 个请求各 0/420 并各自
  回落 **476** 次（= 420 次 decode 回落 + 56 次 prefill 的 `_gather_cached`，prefill 走 batch>1 分支、
  不调 `_cache_view`，所以不计入 1680 = 4 × 420；全轮 gather 总数 1904）；`052002` 是 420/1260。
  补跑的块表探针（`prefix_on_tables_probe.json`，3 个连续 b1 请求，length 129→143）记下了失败形状：
  第 1 轮 `[0,1,2,3,4]`（hits 28 / misses 0），第 2 轮 `[0,1,2,5,6]`、第 3 轮 `[0,1,2,7,8]`
  （**hits 0 / misses 28**）——缺口在下标 3，连续游程一断就整步落空。原因是 `free_block_ids` 是 FIFO deque
  （`block_manager.py:57,115,138`）：前一个请求释放的块被 append 到队尾，下一个请求拿到前缀块 + 新块。
  **即「b1 零拷贝」由配置 + 分配器历史共同保证，不是结构保证**：块表碎片化只需要一次多请求复用。
  225740 连第 1 轮就是 0/420，说明它开跑前引擎已经被别的请求暖过、块表一开始就不连续。
- **命中值多少钱**：`051007`（经 `052002` 引用）定价视图成功 60.7 ms/step vs 失败 62.2 ms/step，
  即约 **1.5 ms/step**（≈ 63 ms b1 步的 2.4%）。所以 #8 的「0 ms」应读作「门禁口径下已没有可回收的时间」，
  **不能**读作「分页 KV 读本身不花时间」；块表一旦碎片化，b1 立刻掉回 gather 并为此付这 ~1.5 ms。
- **由此推出的一条「不许提」**：因为门禁是 prefix-OFF 而生产默认 prefix-ON，**「让 b1 命中率恢复到 100%」
  在门禁里收益恒为 0**（门禁里本来就 100%），它只影响生产；而生产侧这 ~1.5 ms/step 又小于 A/A 空带。
  任何以「修碎片化 / 提前 merge 块表 / 复用块表」为名的提案，都是拿生产现象冒充门禁变量。

## 作废登记（ledger 与 no_gate 原样保留；冲突以本表为准）

- **SC1-E1：`000158` §7.384 的「`0/2100` 是 b8 的层-步数」作废（主语是 decode_b1，配置是 prefix-ON）**：
  `225740` 的计数器只在 `_naive_decode` 的 `if batch == 1` 分支里存在（`attention.py:300`），b8 上调用数
  恒为 **0**（`012114` 实测，prefix 开/关都是 0），所以 b8 数不出 2100；2100 = 1 序列 × 15 解码步 × 28 层 × 5 轮，
  与 `225740` 自己 `proposals.json` 里的「420 = 15 decode steps × 28 layers」逐字吻合。§7.384 里随之写的
  「#1/#8 关在一个不复现的前提上」（更早一句）与「b8 走 `:327` 之后」两处一并更正：
  行 #1/#8 的结论**仍然成立**（门禁 prefix-OFF 下确实全中：`012114` 5 个连续请求 2100/2100），
  而 `000158` 的 140/140 探针测的是 prefix-OFF，**并没有复现 225740 所用的配置**，所以它不能用来解释那个 0。
  另两处引用错误同时更正：`812/812` 出自 `gates/115006/no_gate.json`（非 `110009`）；行号是 `:300` /
  `:301-302`（非 `:302` / `:305-307`）。机制详见「计数口径登记」，pin 见 `tests/test_cache_view_scope.py`。
- **DW1-E1：`gates/130009` 的 b8 linear「54.83 ms / 43.5 GB/s」是 L3 驻留读数（作废为 b8 线性分母）**：
  `105040` 在同一块内复扫：单层 body 权重 62.9 MB 对 64 MiB L3，**重复单层** 37.89 ms / 46.50 GB/s，
  2 层对照塌到 20.2 GB/s，**整栈 28 层 1.7616 GB** 为 57.29 ms / **30.75 GB/s**。任何拿 43.5 GB/s
  当 b8 线性分母的表都把 1.76 GB 的流乐观约 20 ms。b8 步内可信线性速率是 **32.5–34.9 GB/s**
  （105040 四条通道独立一致：sched 32.3/34.9、lin 32.7/35.3、mem 32.5、samp 31.61 总线性）。
  同轮**确认** #3 的因果句「33–35 GB/s 是 M=8 sgemm 效率」成立：M=1→M=8 时 head 0.66x、body 0.56x，
  等 M 下 head/body = 0.93–1.11，2× 差距全部来自算术强度（M=8 为 2 FLOP/byte），不是流式缺陷；
  b8 的 GEMM 窗口已跑在同块读墙的 0.47–0.60，M=8 sgemm 峰值实测 139.2 GFLOP/s（P64）。
  故 #3 的路由图不变，但**不得再用 64.6 GB/s（M=1 地板）#5 数**去推 b8 body 的缺口。
- **G4-E1：23 条历史条目记录 `G4_reproducibility: true` 却没有任何 gate 证据**：
  `131730` 之前的记账器只扫 `failure_reasons` 里有没有 `cv` 两个字母，于是 `metrics` 为
  `null`/`{}` 的轮次也记了绿点。ledger 只追加、不得回改，故以派生表
  `benchmarks/results/GATE_REGISTRY.md`（`scripts/gate_registry.py` 生成，`--check` 逐字节比对，
  `tests/test_gate_registry.py` 钉住）为准：这 23 条是 `recorded_g4=true` / `structural_g4=—`，
  **不算 G4 通过**；可引用的绿点以该表「汇总」的 `measured_clean` 行为准（写这条时是 24 条，这一行只增不减，
  别当定值引用）。0 条有 `metrics` 的条目改变判定，
  0 条 true→false。此后任何新条目再记 `G4=true` 而 `metrics` 为空，`--check` 与测试直接失败。
- **DD1-E1：#1 的 `1.0397*` 与由它推出的「结构上永远过不了线」（ceil 与结论作废，门仍关）**：
  两处错。**(a) 拼接**：12.2 ms 是 `091006` attn-kv 提案里 588 MB/step ÷ ≈48 GB/s 的**投影**，
  不是实测块，却被当成"整块免费"的分子；同 run 同形状的实测块是 23.07 ms（gather 12.83 +
  store 5.33 + SDPA 5.11，`133419` step-clock），`115006` 自己的每层 571.0 µs×28 = 15.99 ms
  也大于 12.2。`091006` 写的 "matches 073004" 是假的：`073004` 实测 b8 gather 0.069 ms/层 =
  1.26 ms/step（见 `ledger/073004`）。分母 110.9 ms 是 v007 manifest 的 step，与 12.2 ms 不同轮。
  **(b) 非序列推论**：`1.0397 > 1.03`，把它当"过不了线"的论据是算术错误；单 case 比值 1.1236
  也超过 1.0927 的单 case 线。真话只有一句：可实现的 4.3–7.9 ms 折算 1.013–1.024，低于门槛。
  修正后的算术包络是 1.051–1.087（中心 1.083），所以这门**必须重新进去量一次**，不能靠算术封；
  `133419` 已量：in-situ 同进程交错 A/B 最优 1.0901（b8 单 case），3 case 折算 **1.0278 < 1.03**，
  故门**由测量关闭**，不再由拼接关闭。#1 的 ceiling 记为 **1.0278（实测）**。`RELEASE_STANDARD.md`
  的 step 分母仍取 114.75/115.12（`gates/130009` 同轮探针）；110.9 是 v007 遗留值，勿再引。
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
- **GOV-E1：六个 `no_gate` 的 `b8_tok_s` 71.2455 是 172002 的 BASELINE，不是被接受的 79.2357（低 11.2%）；203001 引用的 192001 无任何 b8 测量**：
  `benchmarks/results/gates/{200001,201005,203001,204001,205057,210002}/no_gate.json` 的 `b8_tok_s` 全是 `71.2455`，
  而 `ledger/172002.json` 的 `metrics.decode_b8.baseline.primary_tok_s` 正是 `71.2454897290686`；该条目
  `decision` = `accepted`、`perf_index` = 1.0436，其 **candidate**（本表口径的 accepted v008 级，已并入 prerelease）
  是 `79.23574815981877`。即这六个字段抄的是**被比较的基线**，不是**被接受的候选**：
  79.2357/71.2455 = **1.1122**，真值比它高 **11.2%**（以真值为分母则是低 10.1%；1.1122 与
  `benchmarks/results/versions/v008/metrics.csv` 的 `decode_b8` 比值列一致）。
  口径并不统一，不能当成同一句话引：只有 204001 写 “last accept-era b8 (run 172002)”，
  200001/201005/203001 写的是 “last measured b8 (run 192001)”，205057/210002 根本没写 run。
  而 `ledger/192001.json` 是 `kind: no_gate`、`metrics: null`、`perf_index: 1.0`、`decision: rejected`，
  **没有任何 b8 测量**，故那三处对 192001 的引用无源可依。**没有改变任何门判定**：六轮都是
  `no_gate`/`rejected`，`perf_index` 恒为 1.0 哨兵，`b8_tok_s` 不进判定路径；ledger 与 no_gate
  原样保留，冲突以本表为准。`versions/v008/metrics.csv:3` 里的 71.2455 是**基线列**，正确，不作废。
  211001 起已改：`gates/211001/no_gate.json` 记 78.7567（`gates/204001/endpoint_ab.comparison.json`
  候选臂）并注明 172002 的候选是 79.2357。**此后各轮必须写**：`b8_tok_s` 取该轮所引 accepted 候选的
  实测值，`b8_basis` 同时写明来源 `ledger/<run>` 与 baseline/candidate 角色；没有新测量就写
  “未改动；沿用 accepted v008 的 79.2357（`ledger/172002` candidate）”，不得再抄 baseline，也不得
  引用 `metrics: null` 的轮次充当依据。

### 141216 新登记

- **#5-b LM-head 面板 B 操作数改成 load-time 连续拷贝（141216 samp-141 提案，算术关闭，未烧门）**：
  提案是"同一组分块（P=4）、同一批数值，只把每步的 strided B（`weight.view(P,n,K).transpose(1,2)`）
  换成 load 时一次性连续拷贝 `[P,K,n]`"，本机在 loadavg 45 的探针里报 M=1 比值 1.31–1.39（4 面板）
  到 2.17（8 面板）。**这台机器上量不出来**：同一探针里 shipped view4 是 41.4 ms，而 #5 在
  loadavg 2 下实测同一块是 11.63 ms（53.5 GB/s），同进程 `torch.sum` 读地板 9.22–9.53 ms
  （67.5 GB/s）；也就是说 41.4 ms 是争用放大 3.6 倍的结果，两个臂都在同一放大下，比值不可换算成
  门禁收益。**算术上界只有 #5 的 1.2616**（11.63/9.22；相对当前 shipped 路径是 11.63/9.86 = 1.1795）；
  1.1963 是 130009 记录的**实测同进程真交错 A/B（B/A）**，不是算术界，
  折算 index 1.0085–1.0147，因为 shipped 路径已经在读地板的 79%（53.5/67.5 GB/s），
  没有 3% 可拿。另外该改法**不是逐位相同**（探针观测 maxdiff 4.29e-06），而 golden 精度是 12/12 硬门，
  且 M=8（b8）臂在同一探针里是 0.939（负）。结论：**不重开**；若将来要重开，唯一的合法形式是
  空闲机（loadavg < 3）上的同进程逐步交错 A/B，且必须同时给出 M=1 / M=8 / prefill last-token 三个形状，
  并重跑 golden 精度。
- **API `top_k=0` 与 `min_tokens` 静默失效（141216 samp-141 登记；142146 samp-142 修正诊断，143001 已修）**：
  正确诊断不是 500 —— `api_server.py` 注册了 `@app.exception_handler(ValueError)` → 400，四条路由
  实测都是 shaped 400。真正的洞有两个：(a) vLLM 首选的"关闭"写法 `top_k=0` 被
  `SamplingParams.__post_init__` 拒绝，而 schema 与 sampler kernel（`_apply_top_k` 的 `top_k <= 0`）
  都当它是"关闭"，全栈只在 0 这一个值上互相矛盾；(b) README:26/195/246 宣传的 `min_tokens`
  在两个请求模型里都没声明，pydantic `extra=allow` 把它收进 `model_extra` 后丢弃，
  HTTP 传 `min_tokens=8` 静默 no-op（`mini_vllm/engine/scheduler.py:179-180` 的 `_finish_reason()` 其实早就实现了它：`:179` 比 `params.min_tokens`、`:180` 未到就 `return None`（不判 stop），`:177-178` 才是 `length` 分支；
  计数没到 `params.min_tokens` 就不返回 `stop`）。
  143001 修：`top_k==0 → -1` 归一化（`< -1` 仍拒，`sampling_params.py:125-126`）、两个模型加
  `min_tokens: int = Field(default=0, ge=0)`（`protocol.py:19`、`:63`）并在 `api_server.py:165` 的
  `_build_sampling_params` 透传。门禁惰性（采样参数不进门禁路径；gate 是 greedy，`model_runner.py:577`
  的 `prepare_sample()` 已把 `top_k` 覆盖成 -1、`top_p` 覆盖成 1.0）。
- **流式 `include_usage` 记账错误（141216 corr-141 登记 / 142146 corr-142；142146 已修，两条都落地）**：
  `/v1/completions` 每个 choice 各发一个 usage chunk，`/v1/chat/completions` 把 usage 挂在带 choice 的
  chunk 上；`n>1` 时 prompt_tokens 被重复计 n 次，且与非流式响应自相矛盾（实测 chat n=2：
  流式 prompt 合计 14 / total 18，非流式 7 / 11）。OpenAI 语义是**整请求一个** usage chunk、
  `choices == []`、在 `[DONE]` 之前。142146 已按此形状修好两条路径（`_stream_completions` 按
  `index % n == 0` 只计一次 prompt；`_stream_chat` 取首个完成 choice 的 prompt_tokens），
  两条测试 `test_stream_usage_with_multiple_choices_is_billed_once` /
  `test_chat_stream_usage_matches_non_stream_and_has_no_choice`。
  落地后 sha256：`mini_vllm/server/api_server.py` =
  `a70aeb702f288cbca42525c98b1d48c0e569e1513ee65ede8ca5548441f7aa93`、
  `tests/test_api_server.py` =
  `6eaf74f25fb79ff5eb32b1ab332a366560d96b096634a6e14149a232860cc09e`
  （141216 时记的 `f1d5aa7d… / 822e9d09…` 不是同一快照，后者在 200 个历史 rev 里零命中）。
  - **2026-12-16 跟补（124836，形状补全）**：上面两条只修了 usage 的**记账**，没修**键的有无**。开了
    `stream_options.include_usage` 之后，OpenAI 的形状是「整请求一个 usage chunk + 其余每个 chunk 都带
    `usage` 键且为 `null`」，而本服务把所有非末 chunk 的这个键**整个省掉**：客户端用 `chunk["usage"]`
    （而不是 `chunk.get("usage")`）逐帧读就会在第一个 token 上 `KeyError`。更糟的是
    `tests/test_api_server.py:526` 当时用 `assert all("usage" not in c …)` 把这个缺失**钉成了绿**，
    而同一个测试的 docstring 写的是「必须符合 OpenAI 形状」——绿测试钉的是它自己声称的反面。
    修法：`mini_vllm/server/api_server.py:645-647`（completions）与
    `mini_vllm/server/api_server.py:758-760`（chat 的 `chunk()` 帮助函数）在 `include_usage` 为真时
    给非末帧补 `"usage": None`；**未开 include_usage 的流一个字节都不变**（键仍然完全不存在），
    这条由 `tests/test_api_server_stream_usage_null.py:94-108` 单独钉住。
    原先钉反面的三处断言改成按**值**判断：`tests/test_api_server.py:526-531` 改成
    `c.get("usage") is None` 且要求键存在；`tests/test_api_server_fatal_stream.py:236`、`:258` 与
    `:303` 的 `"usage" in event` 改成 `event.get("usage") is not None`——死引擎不许开票，但可以发
    `null`，语义没有被放松。红测先跑在未改的源码上：新文件的 3 条里 2 条红（chat、completions）
    + 1 条绿对照（不开 include_usage 时键仍然缺席）。改后
    `tests/test_api_server_stream_usage_null.py` + `tests/test_api_server.py` = 40 passed；
    再加 `tests/test_api_server_fatal_stream.py`、`tests/test_api_server_error_envelope.py`、
    `tests/test_api_server_router_envelope.py`、`tests/test_api_server_gather_abort.py`、
    `tests/test_api_server_public_paths.py` 共 73 passed。落地后 sha256：
    `mini_vllm/server/api_server.py` =
    `c950acd57a710a6e4c612eb503848416bcbfe5ec40675c141e423a8eb0407e0f`、
    `tests/test_api_server.py` =
    `3d5680c88af13996c6197567fd317e5e2972b27e560b981032d5df595e864d0e`、
    `tests/test_api_server_fatal_stream.py` =
    `ae9745c1fe5a5a13ce4a7556292f3fb5c9e1da8be706befddf301f1bd14bf220`、
    `tests/test_api_server_stream_usage_null.py` =
    `b2814df9582c6d8c5d6597984d5c4694ebb591ac45398de075e9d6881cbd6ac5`
    （上面 142146 记的那对就是历史快照了，别再当成 HEAD 的摘要读）。
  门禁惰性（门禁从不构造 API server）。

- **pre-091641 的 prefill 基准锚点（`132037` 的 1326.672 ms / `231304` 的 1325.240 ms；作废，勿再用作分母）**：
  这两个 gate 建于 `091641` **之前**（`132037` created_at `2026-12-01T13:39:07`；`091641` created_at
  `2026-12-02T09:58:30`）。`091641`（accepted，perf_index 1.1659）把 prefill forward 期间的
  `torch.set_num_threads` 抬到 16（当前树上是 `mini_vllm/engine/model_runner.py:718` 抬宽、`:722` 在 finally 复原，宽度由 `:714` 的 `prefill_threads(...)` 决定），
  ledger 原文记 `prefill_512 ttft 1335.4 -> 876.6 ms（1.523x）`。当前树上的 prefill TTFT 是
  **≈876.6 ms**，不是 1326。故：任何以 1326/1325 ms 为分母的 Amdahl 表都是 8 线程/pre-091641 口径，
  **绝对 ms 与由其推得的 index 一律作废**（同一份额在该锚点上被高估 ≈1.51×）；只有按 TTFT 份额
  归一到 876 ms 的**比值**可用。104154 meth lane 的"门禁自身 prefill 基准是 1326.672 ms"即此错，
  其 1.0123/1.0310/1.0650 与它自己重算的"非 GEMM 全删 1.0280"全表随之作废（#12 的 1.0280 同样开在 1356.6 ms 这族 8 线程/pre-091641 分母上，
  **一并作废**，现行 876.6 ms 锚点下的重算见 :21）；份额本身可留，须与 `104154` sched lane 的 876 归一分解对照使用。

- **BC1-E1：#15 的「成本 = dispatch 数 × 6 µs，所以砍 dispatch 就能按比例拿回」是投影，不是机制**：`064018` 在**安静机器**上（loadavg 0.65，排除 co-tenant 抢核）把引擎解码步里真正用到的张量原样抓出来，同一个 `mul_` 在步内 10.24 µs、在步外回放同一张量 4.21 µs（新张量 4.31 µs inference_mode / 4.94 µs 普通模式），张量本身是 contiguous fp32、strides 正常；`empty_like` 孤立 1.76 µs vs 在位 3.95 µs，只占一次 norm 调用（35.86 µs）的 6.1%。也就是说 ~5–6 µs/op 是**每个 op 的环境税**（频率/抢占/指令缓存），不是分配、不是布局、不是 dispatch 数；而 #14 已经实测过相反方向：解码每层 dispatch 49→36（−13，×28 = −364/step，bit-exact）反而让 b1 **+1.77 ms**、b8 **+2.36 ms**。故 #15 的 ceiling（实测 1.003、单变量投影 1.0179\*、两变量投影 1.0277\*）**全部不变、门仍然关**，但不得再引用「2800 次 dispatch × 6 µs 可削减」这一因果句；唯一能减的只是 op 数，而减 op 数是负收益。证据 `benchmarks/results/gates/064018/{alloc_vs_kernel,tensor_vs_env,b1_env_tax}.json`。

- **BC1-E2：「门禁噪声大是因为每轮采样太少，加 `--reps` / 给 b1 更长 prompt 就能压低」——`074047` 用 `073009` 的原始样本否掉**：
  `run_gate` 把每次采样都写进 `raw.json`，而轮内每臂恰好 2 个连续样本，故 4 轮 = 4 个 round-group × 2。log 空间一元随机效应分解：样本内 sd 只有 1.1–2.3%，轮级 sd 2.0–4.6%，**样本散差只占两臂独立预测方差的 10–46%，82–90% 是 cell 级漂移**。因此每轮采样翻倍（`--reps 2`，门禁时长 ×2）只能把逐轮比值 sd 压低 **2–12%**（b1 0.98、b8 0.95、prefill 0.88）——不是杠杆。b1 之所以是噪声源，是它两臂的轮级漂移**几乎不相关**（ρ=−0.14），比值无法像 b8（ρ=0.82，抵消 82%）与 prefill（ρ=0.68，60%）那样约掉共同漂移；能压这一项的只有**轮数**（即标定提案 E/H 已在买的东西）。`073009` 里我写的「想便宜地压低噪声就去加 b1 采样」这条线索据此作废。证据 `benchmarks/results/gates/074047/{variance_decomposition.py,variance_decomposition.json}`（4 个 group、组内 4 df，属指示性）。

- **BC1-E3：「把 b1 的测量窗口拉长 / 在轮内加样本，b1 就稳了」——`080017` 用单进程无臂漂移曲线否掉**：
  去掉两臂、一个 engine 连测 10 圈（54.6 s），b1 单样本 sd **6.04%**、两个一组 5.80%、极差 16.2%，
  lag-1/2/3 自相关 **0.669 / 0.348 / 0.052** ⇒ 相关时间 ≈ **11 s**，远长于一个 b1 样本（≈1 s）和
  一次 round（≈5.6 s）。所以「窗口内多采样」只是在同一个相位里多采几口气：`074047` 的 `--reps 2`
  实测只买到 2–12% 正是这个机制的数值版本（BC1-E2）。同一轮的对照把 b8/prefill 的散差定性为
  **快**噪声（单样本 2.25%/0.97% → 两个一组 0.59%/0.39%，lag-1 为负），这解释了它们 ρ=0.82/0.68
  的共模抵消，也说明 b1 的 ρ=−0.14 不是「两臂不同」而是「一个 round 短于相关时间」。宿主 loadavg
  54.6 s 内 2.11→9.03 而 b1~b8 同期相关 −0.05，故游走不是宿主负载共模项，是 b1 路径自身。
  **结论**：b1 的 4.59% 轮级漂移只能靠**跨相位平均（轮数）**压，即标定提案 E/H 正在买的东西；
  任何「加长 b1 窗口 / 轮内加采样」的降噪提案不得再提。证据
  `benchmarks/results/gates/080017/{b1_window_drift.py,b1_window_drift.json}`（10 圈、无 `run_gate`）。

- **BC1-E4：「b1 的噪声是 Python GC / 分配抖动，`gc.disable()` 或 `gc.freeze()` 能压」——`081007` 用 `gc.callbacks` 直接否掉**：
  一个 engine 进程跑 18 个门禁 case 窗口 / 120 s，**一次 `start` 事件都没有**（三代皆 0），稳态解码
  不触发任何代际回收，故 `gc.disable()`/`gc.freeze()` 对计时路径是空操作。同一轮还把 b1 的
  「慢游走」（`PROPOSAL_GATE_CALIBRATION.md` §2.7；本文件没有编号章节）看清形状：b1 在进程活了 **22.7 s / 22.8 s**（两个独立进程）处从 18.04/18.09 阶跃
  到 16.05/16.40（**−11.0% / −9.3%**），段内 sd 仅 0.4–2.6%，而同一时刻 b8 与 prefill **无**对应变化
  （+0.9% / +1.2%，方向相反）⇒ 不是频率/整机 boost 掉档，是 b1 路径自己进入第二态；「相关时间 11 s
  的慢游走」是单次阶跃在 10 点序列上造出的假象。方法学附注：同轮 A-B-A 的 B 臂是空操作，仍造出
  3.3% 均值差与 5.5× sd 差 ⇒ 对 b1 **禁止**用单块前后对比证明任何降噪/提速。证据
  `benchmarks/results/gates/081007/{b1_gc_probe.py,b1_gc_probe.json,b1_gc_probe_summary.json}`。

- **BC1-E5：`081007` 的「b1 两态阶跃（进程活约 22 s 后到第二态）」是短序列假象，且「加长预热跨过阶跃」的选项 J 一并作废——`082007` 用 20 窗口同进程序列否掉**：
  同一条 b1 序列拉长到 20 个窗口后没有阶跃：第 3–7 个窗口（约 16 s）掉到 14.65–15.78（−15% 到 −30%），
  随后**完全恢复**到 17.9（比开头还高）。所以 `081007` 的 10 点序列是在恢复前就结束，把一次**发作期**
  看成了持久第二态；`081007` 里那个 lag-1 = 0.669 的「相关时间 11 s」同理作废。发作期长约 16 s ≈ 3 个
  round，4 轮 median **压不掉落在发作期的 3 轮**，这就是 b1 逐轮 sd 6.16 pp / ρ=−0.14 的直接通道；
  而「每臂预热 ≥30 s」的 J 挡不住随机落在测量中段的发作期，故 J 在采纳前作废。同轮线程落点证据：
  20 窗口出现 **13 种不同 CPU 落点组合**、19 次转移中 14 次有线程换核，按换核数分组 b1 均值
  17.77（0 次，sd 1.35%）→ 16.01（3 次，sd 7.67%），corr(换核数, tok/s) = **−0.38**，与 BC1-E1 的
  「每 op ~5 µs 环境税」同构（搬核后 ~2800 个小算子每个多交一点，b8 因 GEMM 占 70.7% 看不出）。
  钉核实验（`--pin`）本轮超时未完成，**无结论**。证据
  `benchmarks/results/gates/082007/{b1_step_placement.py,b1_step_placement_unpinned.json,b1_step_placement_summary.json}`。

- **BC1-E6：「把每臂钉到固定 8 个 CPU 就能消掉 b1 的搬核/发作期」——`083004` 用两次钉核实测否掉朴素形式**：
  先纠正一个会把人带偏的拓扑事实：本机 `thread_siblings_list` 是**相邻对**（`0-1`、`2-3`、`8-9`…），
  16 物理 / 32 逻辑，所以 `taskset -c 0-7` 只圈到 **4 个物理核**——`082007` 那次超时的 `--pin`
  不只是没跑完，圈本身也是错的。本轮把钉核集改成**每物理核取一个逻辑**（`0,2,4,6,8,10,12,14`），
  仍然是**12 个窗口跑 >200 s 未完成**（未钉核同一脚本 12 个窗口约 20 s，sd 4.2%、无持久阶跃，
  最大一次窗口间跌幅 −8.69% 之后净变化只有 −0.52%，再次支持 `082007` 的「发作期而非第二态」）。
  两次钉核（4 物理核 / 8 物理核）都是同一形态：**8 个线程钉在恰好 8 个 CPU 上时引擎路径灾难性变慢**，
  最像 OMP/MKL 自旋等待把驱动线程饿死（8 个自旋线程占满 8 个 CPU）。结论：**朴素钉核不是可用的仪器改动**，
  以后要测碳核必须同时给一个余量（8 线程钉 10 个 CPU）或关自旋（`OMP_WAIT_POLICY=PASSIVE` /
  `KMP_BLOCKTIME=0`），否则测出来的是自旋而不是搬运。证据
  `benchmarks/results/gates/083004/{b1_step_pinning.py,b1_step_placement_unpinned.json}`（钉核支无产物：超时）。

- **BC1-E7：「钉核」这条仪器路线整体作废：三种钉法全部灾难性变慢，而关自旋本身要付 30%** ——`084003`：
  同一 12 窗口脚本，未钉核约 20 s / sd 4.2%；钉 `0-7`（4 物理核，`082007`）、钉 `0,2,4,…,14`
  （8 物理核各取一逻辑，`083004`）、钉 `0,2,4,…,18`（**10 个 CPU 给 8 线程，留两个余量**，`084003`）
  **三种钉法全部 >200 s 未完成**。留余量也没救 ⇒ 不是「8 线程抢 8 个核」这一种配置的问题，而是
  `sched_setaffinity` + 8 线程 OMP 在这台机器上整体不可用（最像自旋线程把驱动饿死）。
  顺着这个解释做的那一支也测了：`OMP_WAIT_POLICY=PASSIVE KMP_BLOCKTIME=0`（不钉核）把 b1 打到
  **12.66 / 11.82 tok/s**（同脚本常态 17.2–17.4，即 **−28% 到 −31%**），说明 `081007`/`082007`
  反复看到的「每 op ~5 µs 环境税」里有相当一部分**正是自旋等待本身**——关掉它比噪声代价大一个量级。
  结论：**在本机上，线程落点无法用便宜手段管住（钉核饿死、关自旋 −30%）**，因此 b1 的搬核/发作期
  没有环境级修法，只剩统计手段（轮数与估计量，即标定提案 E/H）。证据
  `benchmarks/results/gates/083004/{b1_step_pinning.py}`、`benchmarks/results/gates/084003/b1_pin_spare.py`
  （三次钉核均超时无产物；passive 支的数值取自该轮 stdout：pre 12.6553 / post 11.8199 tok/s、sd 6.82%）。

- **BC1-E8：`082007`/`083004` 的「b1 约 16 s 争用发作期（连续多轮偏低）」在**真门禁档案**里不成立——`085003` 用 58 次门禁的 `raw.json`（每 case 116 条臂序列）复核**：
  同一套诊断（样本 sd、两样本一组 sd、lag-1/2 自相关、低于本臂中位数的连续长度）跑在档案上：
  b1 样本 sd **4.39%** → 两样本一组 **4.19%（只降 5%）**；b8 **1.83% → 1.52%（降 17%）**；
  prefill **2.11% → 1.40%（降 34%）**。这以 n=116 的量级坐实了「b1 的方差在 round 级、不在样本级」
  （`074047` 只有一次 run 的 4 个 group）。但**持续性**相反：b1 的 lag-1 只有 **+0.10**、lag-2
  **−0.585**（交替特征），「连续 ≥3 个样本低于中位数」的臂只占 **13.8%**，反而低于 b8 的 **37.1%**
  与 prefill 的 **36.2%**。故「3 个 round 落在发作期、4 轮 median 压不住」这句话**作废**：真门禁里
  b1 是**逐轮交替相位**而不是多轮发作，median-of-4 仍是合理的中心估计量，E（8 轮）按 √ 降方差的
  定价方向不变。`082007`/`083004` 探针里的 16 s 发作期是**单进程探针自身**的现象（与探针进程的
  搬核 churn 相关，corr −0.38），不能外推到门禁。证据
  `benchmarks/results/gates/085003/{b1_episode_archive.py,b1_episode_archive.json}`（只读分析，无新测量）。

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

- `docs/RELEASE_STANDARD.md:243`（§4.4 阈值表里「每个 round 的几何均值」那一行；`:227-233` 是 `perf_index` 的定义，不是这条规则）要求"每一轮 geomean > 1.0"，而 `scripts/run_gate.py:434-448`（判定在 `:446`）
  实际只要求 `median(round perf_index) > 1.0`；代码是更弱的规则。任何 P(pass|no change) 都必须
  说明按哪条算。修它要改门禁语义，属于单独提案，本轮不动。
- 估计量：pooled-median 的空分布 sd 2.6pp vs per-round 配对 geomean 1.9pp（来源是
  `benchmarks/results/gates/aa_calibration/summary.json` 的 `estimator_comparison`，不是任何 ledger 行）。换估计量同样是改评测口径，需单独提案；该块 `findings` 的派生数另有作废登记，见文末 `AA1-E1`。
- **门禁分辨率：1.03 这条线落在仪器自己的噪声里（`065005` `gate_resolution.json`；本轮不动阈值）**：
  用归档三次 A/A 空跑（`035008`/`113627`/`122003`）**自己的逐轮 perf_index** 反推噪声，不新跑基准：
  逐轮 log-sd 2.49%/2.32%/2.66%、pooled **2.59%**（每轮 ±2.6%）。按现行判决规则（4 轮 median>1.0 且
  perf_index ≥ 1.03）做 20 万抽蒙特卡洛：真实效应 1.000 时 P(pass)=**0.0186**（4 轮判决规则下的读数；8 轮那一列才是 0.003，
  旧文把 8 轮数写进了 4 轮句子，低估噪声风险 6 倍）、1.010→0.083、1.020→0.244、
  **1.030→0.501**、1.040→0.754、1.050→0.913；**80% power 的 MDE = 1.0423（4 轮）/ 1.0393（8 轮）**。
  即：真实效应正好等于阈值 1.03 时，门禁也只有 **50%** 概率认证它；要让 1.03 达到 80% power，
  须把 **MDE 压到 ≤1.03**，即每轮噪声从 2.59% 降到约 **1.84%（≈2× 采样量）**，或改判决规则——
  单纯降噪不能把「真效应 = 1.03」的 power 推过 50%（旧文写的「压到 1.2%/4.7× 采样量」在统计上不成立）。
  三次 A/A 的 median 分别是 0.9747/0.9831/1.0058，无一 pass，
  与 null 下 P(pass)≈1.9% 一致。**本项目所有 case 的实测可实现杠杆都在 1.003–1.028 量级**（#1/#5/#12/#15 与本轮
  b8/prefill 复核），全部落在 MDE 之下 ⇒ 阈值重标定（含 0.98 case floor 与 CV veto）升级为**人类决策项**，
  未作决定前继续在单 case 上施工等于把真实效应喂给分辨不出来的仪器。证据
  `benchmarks/results/gates/065005/gate_resolution.json`（生成脚本同目录 `gate_resolution.py`）。

- **AA1-E1：标定 `findings` 的四条派生数与同文件 `estimator_comparison` 不符（归档原句保留，冲突以本条为准）**：
  `gates/aa_calibration/summary.json` 是归档证据、不改；四条更正后的数从同文件的 `estimator_comparison` 现算。
  (1) 「narrows the spread from 6.0 pp to 4.3 pp」：6.0 pp 是 pooled-median 的 min..max（0.96945..1.02902 = 5.96 pp），对；
  配对 geomean 的 min..max 是 1.0204698−0.9781045 = **4.24 pp**，写成 4.3 是把 4.2365 往上收到 1 位（舍入方向错）。
  (2) 「sd 1.8 pp」：`per_round_geomean.sd` = 0.0189699，是 **1.90 pp**（截尾成 1.8，不是四舍五入）。
  (3) 「~1.4 sd」：(1.03−1.0050022)/0.0189699 = **1.32**，即 ~1.3 sd；1.4 是两个离散度之比 2.60 pp ÷ 1.90 pp = 1.37，
  是另一个量。门禁用哪个估计量、两种口径各差多少，本身已由 2.60 pp / 1.90 pp 这两条（见上面「估计量」bullet）钉住。
  (4) 「clears 1.03 roughly 8% of the time」：z = 1.32 的单侧正态尾巴是 **9.38%**；引用的 8% 把空跑假通过率低报 1.4 pp，
  方向恰好是让 1.03 这条线显得比仪器实际更安全。四条都朝同一方向（把噪声说得更小），故合记为一条 errata，不拆成四次措辞修订。
  同一块的引用错：`estimator_comparison` 被记在 `115006` 名下，而 `gates/115006/` 只有 `no_gate.json` 与 `pytest.json`，没有这个键
  （该块由 `34e3130e` 加进标定 summary）。可改的一处本轮已就地改到 `aa_calibration/summary.json`（「估计量」bullet）；
  另一处 `benchmarks/results/gates/072010/calibration_options.py:5,63` 是归档证据，只登记不改。
  pin：`tests/test_aa_calibration_findings_errata.py`——四条数从文件现算，归档 `findings` 若被重写，本登记自动失效并报错。
  本条追加在文末而不插进「作废登记」：插进去会把上述 `:304` 那一行整体下移，而树里有 20 处引用写的正是 `:304`。

- **CD1-E1：本轮（084149）核对四行「为什么关」，四处都查到错，但只有两处会误导下一轮**：`:10`（#1 稠密镜像读）曾把镜像写成未实现候选，实际上 `172002`（`lin-164007-kv-mirror-b8`，decision=accepted，perf_index 1.043554）已经把它上岸并在门禁路径上是活的（`mini_vllm/layers/attention.py` 的 `mirrored` 分支与 `_kv_mirror_plan`），上岸后残留只有 2.643 ms/step（`045851`）→ ceiling 1.0162，落在 4 轮 MDE 1.0423 内；`:21`（#12 prefill 非 GEMM）的 **1.0280 作废**，它开在 1356.6 ms 的 8 线程/pre-091641 锚点上，同一份额在现行 876.6 ms 锚点下是 1.0314（elementwise 77.7 ms）与 1.0445（elementwise+KV 107.3 ms）——两者都 > 1.03，所以关门理由必须从「收益不够」换成「**它不是一个变量**：~15 个必做算子，删 100% 不可实现」。另外两处数字错但结论不变，已就地更正并留旧值：`:20` 的 0.015% 实为 0.041%（b1）/0.026%（b8），`:309` 的 P(pass)=0.003 是 8 轮那一列，4 轮判决规则下是 0.0186。同一块的 `:311-312`「压到 1.2% 噪声 / 4.7× 采样量就能 80% power 认证 1.03」在统计上不成立——阈值压在 1.03 上时 power 恒 ≈50%，要 80% 须把 MDE 压到 ≤1.03，即每轮 log-sd 从 2.59% 降到约 1.84%（≈2× 采样量）。旧读数（1.0280、1.052、1.083、0.015%、0.003、1.2%/4.7×）一律保留为历史，只标作废，不删除。新写的 1.0314 与 1.0445 都能在归档里逐字查到（`121236` 与 `104154` 的 `no_gate.json`），不是本轮重算的新数。

- **CD-echo：`POST /v1/completions` 的 `echo: true` 不是「未实现的参数」，是「静默丢掉后返回半个 body」（124836 立，130743 关闭）**：
  这条门直到 130743 才关，理由值得留下，因为它说明 `extra='allow'` 的代价不是 422 而是**看起来成功的错答案**。
  (1) **形状**：`mini_vllm/server/protocol.py` 的 `CompletionRequest` 在 130743 之前没有 `echo` 字段，
  而它的 `model_config = _LENIENT`（`extra='allow'`）是**必须**保留的——OpenAI 客户端会送
  `presence_penalty`/`logit_bias`/`best_of`/`suffix` 等本服务不实现的字段，收紧成 `forbid` 会让这些请求 422。
  于是 `{"echo": true}` 作为未知 extra 被接受、生成照跑、响应 200，而 `choices[0].text` 里**只有续写**。
  (2) **实测红态**（base `49279a0a`，tiny fixture，`temperature=0`、`max_tokens=4`、prompt `w3 w4 w5 w6`）：
  `echo=true`、`echo=false`、以及不带该键三者返回的 `choices[0].text` **逐字节相同**（`'w62 w46 w67 w27'`，
  `prompt_tokens=4`/`completion_tokens=4`），即该标志完全惰性；流式下首帧就已经是续写 token，没有 prompt 增量。
  一个把 prompt 和 `choices[i].text` 拼起来打分的客户端**因此在对半截文本打分，且无法察觉**。
  (3) **为什么修法是 400 而不是补上 prompt**：prompt 允许是 `list[int]`，而线上唯一的解码路径
  `tokenizer.decode(..., skip_special_tokens=...)` 会把特殊 token 丢掉，于是「补回去的 prompt」与客户端送来的字节不同，
  等于把一种静默错误换成另一种；且流式 `echo` 必须在每个 choice 的首个 delta 里塞 prompt，正好会动 124836
  刚修好的 SSE 分片形状。所以结论是**拒**：`mini_vllm/server/protocol.py:32` 只声明 `echo: bool = False`（从不使用），
  `mini_vllm/server/api_server.py:138` 新增 `_refuse_unsupported_echo`，由 `mini_vllm/server/api_server.py:525`
  作为 `create_completion` 的**第一条语句**调用——放在 `if body.stream:` 之前，与 `_refuse_fatal_stream` 同理：
  生成器里的检查只能产出 200，拒必须发生在状态行之前。
  (4) **不该再被当候选的东西**：`logprobs: 3` 同样是 200 + `null`（本轮明确**不**碰，用一条测试钉住现状）；
  把 `_LENIENT` 收紧成 `forbid`（会 422 真实客户端）；「把 prompt 真的拼进去」（需要先决定 `list[int]` 的字节口径与流式首帧语义，
  是另一个变量，目前无归档需求支撑）。pin：`tests/test_api_server_echo_refused.py:51`（红转绿）、`:61`（流式拒在状态行之前）、
  `:73`（`echo=false` 与缺键逐字节相同）、`:87`（`extra='allow'` 未被收紧）、`:94`（`logprobs` out of scope）。
  证据 `benchmarks/results/gates/130743/no_gate.json`。

- **K5-E1：rows 相关的面板计划（body rows<=2 用 8 / rows>=8 用 32；head rows<=2 用 32 / rows>=8 用 4）不构成重开 #3/#5/#6 的证据，因为它没有成对测量**：
  该提案声称 bit-identical 且 r_b8 1.0531-1.1065。按「重开规则」第 1 条（`:316-318`），重开只能靠**新的成对**测量（同形状、8 线程、同门禁参数，或同进程 interleaved A/B），raw/JSON 必须落在 `benchmarks/results/gates/<run>/`，且 ledger 写明「超过 CLOSED_DOORS #3 的 1.019」及超出量，否则 TL 直接拒；第 2 条（`:319-321`）还要求同时给该 case 比值与按 step 归一的折算 index，单点微基准不能替代 gate。`192448` 是只读 no_gate 轮，**归档里没有这两个数**（`benchmarks/`、`docs/` 全文检索无 1.0531 / 1.1065 作为读数出现），故它不是测量，而是提案。
  因此 #3（`:12`，ceiling 1.019；实测 P8->P32 省 5.65 ms = step 的 5.1%）、#5（`:14`，index 1.0085-1.0147；8/16/32 是 0.997-1.002 的平台）、#6（`:15`，b1 body 8 panel 已饱和、8 >= 16 >= 32、无 index 价值）**全部保持关闭，ceiling 与证据列一个字都不改**：第 3 条（`:322`）写明算术/措辞/方法更正不算重开，第 4 条（`:323`）写明只有被新测量超过时才更新 ceiling 与证据、且不删行；第 5 条（`:324-325`）写明绝对值 ms 不是测量、只认比值并记 loadavg。
  另：该计划同时动 body 与 head 两个旋钮、并按 rows 分档，落地前必须各自先成为一条单变量成对测量（本表每行只登记一个旋钮）；而且共享计划缓存的键 `(weight.data_ptr(), bias is None)`（`mini_vllm/layers/linear.py:109`）是 row-blind 的，只在「计划与 rows 无关」时才成立，改成按 rows 分档就必须把 rows 并进键，否则 b1 先跑时缓存的 8 面板计划会被 b8 静默复用——数值仍然正确（面板只是重切输出列），所以整套 5219 个测试会保持全绿，而那一轮的 b8 读数测的是错的配置。这是「测量标签错」而不是「功能坏」，正是本表存在的理由。
  本条追加在文末而不插进 1-16 的表格：插入会把 `:304` 那一行整体下移，而树里有多处引用写的正是这些行号（见 `:362` 的同一条理由）。

- **K5-E2：`193744` 跑了三次成对 gate，全部没给出重开 #3/#5/#6 所需的数——门保持关闭，ceiling 与证据列一个字不改**：
  三份归档都在 `benchmarks/results/gates/193744/`（`attempt1/`、`attempt2/`、以及根目录＝第 3 次，每次各带 `comparison.json`/`raw.json`/`accuracy.json` 与四份 `*_server_p*.log`）。`baseline.sha=5b905199`（`prerelease`）三次相同；`candidate.sha` 前两次 `fb9f9f4d`、第三次 `2a5c1f39`（＝把前两次归档下来的那次 commit，所以第 3 次起动时工作树是干净的）。逐轮 `perf_index`：第 1 次 `0.9829/0.9824/0.9841/1.0308`（总 **1.0128**，loadavg 16.6/9.6/5.8，`failure_reasons` 含 prefill_512 两侧 CV 0.12–0.27 与 decode 两侧 ttft_cv 0.10–0.115）、第 2 次 `1.0802/1.0254/1.0389/0.9927`（总 **1.0368**，loadavg 14.6/11.3/7.2，`failure_reasons=[candidate_worktree_dirty, decode_b8.baseline.ttft_cv=0.119, decode_b1.baseline.ttft_cv=0.090]`）、第 3 次 `1.0307/0.9913/0.9971/1.0167`（总 **1.0107**，loadavg 15.7/12.2/8.4，`failure_reasons` 含 `perf_index=1.011<1.03` 与四个 ttft_cv 0.081/0.083/0.091/0.082）。三次 accuracy 全部 `12/12 exact`、`token_agreement=1.0000`。
  按**重开规则第 2 条**（`:319-321`）ceiling 是 **index**，故先各自归一：decode_b8 四轮比值中位数 1.0534 / 1.0696 / 1.0276（折算 index `1.0175` / `1.0227` / `1.0091`），decode_b1 1.0342 / 1.0291 / 1.0160（`1.0113` / `1.0096` / `1.0053`），prefill_512 0.9285 / 0.9997 / 0.9909（`0.9756` / `0.9999` / `0.9970`）。**只有第 2 次的 b8 折算 index 1.0227 超过 #3 的 1.019**（超出 0.37 pp），而那一轮恰恰是不可采纳的：`candidate_worktree_dirty`（第 1 次自己的产物还没入版本）＋两个 baseline `ttft_cv` 0.119/0.090 破 0.08——按第 5 条（`:324-325`）只能比比值并记 loadavg，而一轮 dirty 树的读数连「候选代码是这份」都不成立，不能当测量标签。第 3 次是在干净树上、机器负载已回落到 loadavg 8.4 时跑的，它的 b8 折算 index 只有 **1.0091 < 1.019**；12 轮 b8 比值合池中位数 1.0500 → 折算 **1.0164 < 1.019**，即三 case 合池也**没有**超过 #3 的 index ceiling。故 #3（`:12`）**保持关闭，ceiling 与证据列不动**。
  **#5 与 #6 更不重开**：本 run 的 b1 case 同时移动 body（rows<=2 → 8，即 #6）与 head（rows<=2 → 32，即 #5），单个 b1 比值是两个旋钮之和，按第 1 条（`:316-318`）要求的单变量无法归属；且 #5 的 ceiling 是 **1.0374\***（`:14`），要超过它需 `r_b1 >= 1.0374³ = 1.1165`，本轮三次 b1 中位数最好的是 1.0342，差 8.2 pp。故 #5 只在证据列记「实测 band 由 1.0085–1.0147 未见收窄」（同 `:18`/#9 的写法：读数更新、门仍关），#6 一个字不改。要重开 #5/#6 须分别另跑 head-only / body-only 成对测量（另一个旋钮钉死在 shipped 值）。
  **为什么没有第 4 次**：第 2 次已经出现「指数过线但读数不可采纳」，第 3 次在干净树上回落 1.0107；三次总读数 1.0128 / 1.0368 / 1.0107 跨在 A/A 空分布（mean 1.008、sd 0.0121）上，合池效应约 1.02 < 1.03。继续重跑到 CV 与 index 同时过关，按第 3 条（`:322`）正是「算术/措辞之外的选择性重测」，不是新测量；同一实验在无新测量时不得重跑（第 4 条 `:323`）。`docs/RELEASE_STANDARD.md:189` 也写着 1.02 量级的 `perf_index` 属噪声。
  顺带记一条**方法**结论（不改任何 ceiling）：`run_gate.py` 记录 `candidate.sha` 与 `baseline.sha`，但**没有任何 arm 比较这两者**，`candidate_worktree_dirty` 是唯一的树检查（`scripts/run_gate.py:580` 取值、`:718` 追加失败原因）——本轮的第二次就是这个缺口的实例：指数 1.0368 已经过线，成果报告里若不读 `failure_reasons` 就会把它写成一次绿门。

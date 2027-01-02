# mini-vllm CPU 压测标准（v0.1 讨论稿）

> 目的：不是"跑个数字"，而是给出**可复现、可比较、能定位瓶颈**的 CPU 性能上限结论。
> 本文只定义"怎么测、测什么、交什么"，不含结果。结果落在 `benchmarks/RESULTS.md`。

---

## 1. 要回答的问题

| # | 问题 | 对应产出 |
| --- | --- | --- |
| Q1 | 单请求最坏延迟是多少？（TTFT、每 token 间隔） | S3 / S4 / S9 |
| Q2 | 这台机器上 mini-vllm 的 **decode 吞吐上限**是多少 tok/s？ | S1 / S2 / S8 |
| Q3 | **prefill** 能跑多快？长 prompt 的 TTFT 由什么决定？ | S3 / S7 |
| Q4 | 瓶颈到底在哪：内存带宽 / 算力 / Python 与框架开销 / 调度 / KV 拷贝？ | S10 / S11 |
| Q5 | 和理论 roofline 差多少倍？差距里有多少是可优化空间？ | S10 + RESULTS 的 roofline 章节 |

**明确不做**：GPU 压测、多机、与 vLLM 官方 CPU 后端的横向对比（后者需另起环境，先不混进来；
如果要做，作为附录单独一节，避免污染主结论）。

---

## 2. 环境基线（必须随结果一起记录）

### 2.1 硬件（已探测）

| 项 | 值 |
| --- | --- |
| CPU | AMD EPYC 7K62（Zen2），16 核 / 32 线程，单 socket，单 NUMA |
| 频率 | 2.595 GHz，容器内无 cpufreq（`scaling_governor` 不可读） |
| 指令集 | AVX2 + FMA + F16C，**无 AVX-512、无 BF16 原生指令** |
| 内存 | 62 GiB，压测时实际可用约 52 GiB（`available`） |
| cgroup | `cpu.max` 未设置（未限核），`nproc=32` |
| 内核 | 6.6.119-49.27.tl4.x86_64 |

### 2.2 软件

| 项 | 值 |
| --- | --- |
| Python | 3.11.6 |
| torch | 2.15.0+cpu（默认 `torch.get_num_threads() == 16`） |
| transformers | 5.17.0 |
| attention 后端 | `naive`（纯 PyTorch SDPA），CPU 上唯一可用 |
| dtype | 默认 `float32`；`bfloat16` 为软件模拟，单独测 |

### 2.3 模型（固定一个，避免变量）

`Qwen/Qwen3-0.6B`，本地 `/data/home/lucasbai/models/Qwen3-0.6B`：

- 28 层，hidden 1024，16 heads / 8 kv heads（GQA），head_dim 128，vocab 151936，tie embeddings
- 参数量 596,049,920（tie embeddings 只算一次）→ 唯一权重 fp32 **2.38 GB** / bf16 **1.19 GB**
- 但**这个 checkpoint 的 safetensors 把 `lm_head.weight` 和 `model.embed_tokens.weight` 存成了两份**
  （`model.safetensors` 里 `data_offsets` 是两段，311 个张量合计 751,632,384 个元素），文件本身
  1,503,300,328 B（bf16 1.50 GB）：按**文件**算，这些元素折成 fp32 是 3.01 GB
- 但**加载之后它们是同一块存储**，一步只读一遍：`Qwen3ForCausalLM.__init__`
  （`mini_vllm/models/qwen3.py:170`）在 `tie_word_embeddings` 为真时把 `lm_head.weight.data` 指向
  `embed_tokens.weight.data`，loader 再把文件里那两个张量 `copy_` 进这块共享存储（`tests/test_loader_tied_alias.py:1-18`）。
  在真模型上实测：加载前后 `lm_head.weight.data_ptr() == model.embed_tokens.weight.data_ptr()` 都为真，
  `state_dict()` 只有 **226 块不同存储、596,049,920 个元素 = fp32 2.384 GB**
  （`dsh_output/cycle-164004/scratch/`），这才是**一步真正流过的权重**
- 所以 roofline 的分母是 **2.384 GB**（RESULTS 的单流上界 `68.1 GB/s ÷ 2.38 GB ≈ 28.1 tok/s` 用的就是它）。
  拿文件字节数 3.01 GB 当分母会把单流利用率从 54% 抬到 68%、把 B=8 上界从 205.3 压到 166.3 tok/s，
  那 26% 的差是**重复存储**，不是余量

### 2.4 环境记录方式

每次压测由 harness 自动写进 `results/env.json`：CPU model、核数、torch 版本、
`torch.get_num_threads()`、`get_num_interop_threads()`、OMP/MKL 环境变量、
`/proc/meminfo` 快照、git commit、模型 config 摘要。**没有 env.json 的结果视为无效。**

---

## 3. 被测边界

分两层，结论分开汇报，不混在一起：

| 层 | 入口 | 衡量什么 | 用途 |
| --- | --- | --- | --- |
| **L1 引擎层** | `LLMEngine` 手驱 `step()` 循环 | 纯模型前向 + 调度 + KV 管理 | 定位瓶颈、算 roofline 效率 |
| **L2 服务层** | `mini-vllm serve` + HTTP 客户端 | 含 FastAPI、SSE 反解、asyncio 转发 | 用户实际感知的吞吐/延迟 |

L1 与 L2 的差值 = 框架开销（反解、序列化、线程/协程切换）。这个差值本身是交付指标之一。

另外区分两种执行路径，用来看反解开销：

- `step-loop`：手驱 `step()`，**不**做增量反解 → 接近"纯计算"
- `generate()`：走完整 `LLM.generate`，含 `IncrementalDetokenizer` → 接近真实离线用法

---

## 4. 负载定义（合成，token 级可控）

prompt 一律用**固定语料切片再 tokenize**，不用随机 token（随机 token 的 embedding 分布不真实，
但对算力无影响；这里选真实语料以保证可读、可核对）。语料用 `README.md` 正文循环拼接。

| 参数 | 取值 | 说明 |
| --- | --- | --- |
| `L_in`（prompt token 数） | 128 / 512 / 1024 / 2048 | 精确按 token 数截断 |
| `L_out`（输出 token 数） | 32 / 128 | 用 `ignore_eos=True` + `temperature=0` 固定步数 |
| `B`（批/并发） | 1 / 2 / 4 / 8 / 16 / 32 | L1 用批量 `generate`，L2 用并发客户端 |
| 前缀共享率 | 0% / 100% | 100% 时所有请求共用同一段前缀，用于前缀缓存场景 |
| KV 预算 | 显式 `--num-kvcache-blocks`，不靠自动推导 | 保证跨场景可比 |

**为什么用 `ignore_eos`**：真实输出长度随机，吞吐数字会抖。固定 `L_out` 后
`output_tok/s = B*L_out / wall` 才可复现比较；真实场景的 EOS 分布另有 S9 覆盖。

---

## 5. 指标定义（公式写死，避免口径争议）

设：请求 $i$ 的首 token 时刻 $t^{\text{first}}_i$、末 token 时刻 $t^{\text{last}}_i$、
提交时刻 $t^{\text{sub}}_i$，输出 token 数 $L^{\text{out}}_i$，整批墙钟 $W$。

| 指标 | 公式 | 说明 |
| --- | --- | --- |
| **TTFT** | $t^{\text{first}}_i - t^{\text{sub}}_i$ | 含排队 + chunked prefill 的全部步数 |
| **纯 prefill 时间** | 该请求 prefill 各 step 耗时之和 | 与 TTFT 的差 = 排队时间 |
| **ITL**（inter-token latency） | 相邻两次输出之间的间隔，逐请求逐次记录 | 报 p50/p90/p99/max，不报平均了事 |
| **TPOT** | $(t^{\text{last}}_i - t^{\text{first}}_i)/(L^{\text{out}}_i-1)$ | 单请求视角的解码速度 |
| **E2E 延迟** | $t^{\text{last}}_i - t^{\text{sub}}_i$ | 报 p50/p99 |
| **输出吞吐** | $\sum_i L^{\text{out}}_i / W$ | 主口径，tok/s |
| **总吞吐** | $(\sum_i L^{\text{in}}_i + \sum_i L^{\text{out}}_i)/W$ | 含 prefill |
| **请求吞吐** | $N / W$ | req/s |
| **Goodput** | 在 `ITL p99 ≤ 50 ms` 约束下的输出吞吐 | 需要 SLO 才能比"快但没用"，见 §11 待确认 |
| **CPU 利用率** | 进程 `/proc/self/stat` utime+stime 差分 ÷ 墙钟 ÷ 核数 | 单线程饱和 ≈ 1/16 |
| **峰值 RSS** | `/proc/self/status: VmHWM` | 权重 + KV + 激活 |
| **KV 占用** | `engine.stats()["kv_cache_usage"]` 的峰值 | 判断是否触发抢占 |
| **抢占次数** | 调度器计数（本轮可能需新增埋点） | 吞吐拐点的解释变量 |

**roofline 派生指标**（RESULTS 里直接算）：

- decode 下界：$T_{\text{decode}} \ge \frac{\text{权重字节}}{BW_{\text{eff}}}$，fp32 = **2.384 GB**（226 块不同存储 / 596,049,920 元素，运行时实测，口径见 §2.3；不是文件字节 3.01 GB，也不是 §2.3 修好前的旧值 2.43 GB）
- prefill 下界：$\text{FLOPs} \approx 2 N_{\text{params}} L_{\text{in}}$，除以实测有效算力
- **利用率** = 实测 tok/s ÷ roofline 上界 tok/s（这是 Q5 的核心数字）

---

## 6. 测量协议（可复现的关键）

1. **预热**：每个场景先跑 1~2 个完整请求丢弃（覆盖 lazy 初始化、内存池、线程池）。
   模型加载时间单独记 `load_s`，**不计入**吞吐口径；cold start 单独一条。
2. **重复**：每场景 `R` 次重复，报 **中位数**（偶数次取中间两个的均值），并给出
   `max/min` 离散度（列 `discrepancy`）；离散度 > 15% 视为环境干扰，重测。
   实测：`core` 档用 `R=2`（压到 20 分钟预算内的唯一办法），`full` 档用 `R=3`。
   相关场景（S5/S6/S7）用 `R=1`，因为它们比较的是同机两组配置的**比值**，
   离散度已经在 S1/S2 的 `R=2` 上量过了。
   **独立性的前提**：`R` 次重复共用同一个 engine、同一批 prompt（`_point` 里
   `build_prompts` 在循环外），所以前缀缓存必须关——否则第 2 次重复只 prefill
   缓存未命中的那部分，`R` 次变成了两种实验。`Ctx.enable_prefix_caching`
   因此默认 `False`（`--enable-prefix-cache` 显式打开，S6 自己打开），
   `env.json.extra.enable_prefix_caching` 记录这次跑的是哪种口径。
   判别方法不用看时钟：`raw/*.jsonl` 里每次重复的 prefill `n_tokens` 应该等于
   `prompt_len`；小于它就是从上一次重复里缓存命中了。
   另外，同一 sweep 内 `L=128/512/2048` 的 prompt 是彼此的**前缀**
   （`build_prompts` 都从 `stream[0]` 切），所以缓存打开时跨场景点也会串味：
   已提交的 `results/raw/S3_B1_L2048_*_r0.jsonl` 只 prefill 了 1536 个 token
   而不是 2048（`L=512` 的 r0 是 384 / 512），`RESULTS.md` 里那条
   "2048 token → 4000 ms TTFT" 其实是 1536 个新 token 的 TTFT。
   这一条已在本轮修掉（harness 默认关缓存 + 真中位数 + 速率列重算），`results/`
   也已用 `--fresh` 按新口径重跑（`env.json.extra.enable_prefix_caching=false`
   就是这次重跑的标记）。
   **速率列不是"中位数的均值"**：`out_tok_s` / `total_tok_s` / `req_s` 都是比值，
   两次重复的速率均值不等于其 wall 均值所对应的速率（32/10.0 与 32/6.0 的平均是
   4.267 tok/s，而 32/8.0 是 4.0，差 6.7%）。所以 `median_row` 先取各测量列的
   中位数，再用中位 `wall_s` 和 `n_requests*output_len` 重算这三列，让 `summary.csv`
   的每一行都满足自己的恒等式 `out_tok_s == n_requests*output_len/wall_s`。
   `--reps 1` 的点不走这条重算（`median_row` 对单次重复是早退），所以 `summarize`
   自己先把 wall 圆到表里打印的精度再用它算三个速率列：否则单次重复的行会带着一个
   与自己的 `wall_s` 对不上的速率列进表，而复核恒等式的两条臂（`A319` 的凭据、
   `A185` 的逐格复算）读的正是这两列。
   这不是口径松动而是口径收紧：跨重复拼接列正是 A319 凭据复算的那条恒等式要
   拒掉的东西，重跑后 `--reps 2` 的 `core` 表 0 违反（旧表在 S3 L=2048 上是
   4.04 对 2.747）。
3. **隔离**：同一时刻只跑一个压测进程；`OMP_NUM_THREADS`、`MKL_NUM_THREADS`、
   `torch.set_num_threads()` 三者显式对齐并记录（默认 16，之前用 32 是超订）。
4. **时钟**：`time.perf_counter()`；每 step 打点，不靠"总时长 ÷ token 数"倒推。
5. **KV 预算固定**：所有场景 `--num-kvcache-blocks` 相同（除非场景本身在扫它），
   避免"内存多所以快"的假象。
6. **随机性**：`temperature=0` 全 greedy，`seed=0`，输出可复现；不做采样类压测。
7. **失败判据**：出现 OOM / 抢占 / 报错，记为 `status=failed` 并保留现场，不吞掉。
8. **硬件探针要抗噪**：S0 的每个指标取 15 次里的**最小值**（=最大带宽/算力），
   并把 `max/min` 记进 `hw.json` 的 `gemm_noise`；噪声 > 1.15× 时报告会明确写出来，
   说明 roofline 分母取的是最宽松上界、利用率百分比偏保守。
   共享机器上抖动可达 1.5×，所以派生产物里的 `hw.json` 是**多次 S0 里最优的一次**。
9. **慢 dtype 自动降规模**：bf16 在无原生指令的 CPU 上是 fp32 模拟，2048² 的 GEMM
   要跑 ~60 秒。S0 先用 256² 探一次，按立方外推把矩阵缩到 3 秒内能跑完的尺寸，
   实测值连同 `matmul_size_bf16` 一起落盘——否则一个探针能吃掉整个 core 档预算。

---

## 7. 场景矩阵

`S` 编号在 RESULTS 里一一对应。标 ⏱ 的是耗时大头，先用 `smoke` 档跑通再上 `standard`。

| # | 场景 | 自变量 | 固定量 | 目的 | 档位 |
| --- | --- | --- | --- | --- | --- |
| S0 | 硬件探针 | — | — | 实测内存带宽（copy/read）、fp32/bf16 matmul GFLOPS，给 roofline 提供分母 | 必做，快 |
| S1 | **线程数扫描** | `T ∈ {1,2,4,8,16,32}` | B=1/8，L_in=128，L_out=32 | 找最优线程数；验证 32 是否超订掉速 | ⏱ |
| S2 | **批大小扫描** | `B ∈ {1,2,4,8,16,32}` | L_in=128，L_out=32，T=最优 | decode 吞吐上限；找饱和点 | ⏱ |
| S3 | **输入长度扫描** | `L_in ∈ {128,512,1024,2048}` | B=1/8，L_out=32 | TTFT 随长度的增长曲线；prefill 吞吐 | ⏱ |
| S4 | 输出长度 | `L_out ∈ {32,128}` | B=1/8 | 验证 ITL 稳定、E2E 线性 | 中 |
| S5 | dtype | fp32 / bf16 | B=1/8 | bf16 在这颗无 BF16 指令的 CPU 上到底赚不赚 | 中 |
| S6 | 前缀缓存 | on/off × 共享率 0%/100% | B=4，L_in=512 | 前缀缓存对 TTFT 与 prefill 吞吐的实际收益 | 中 |
| S7 | 分块 prefill 预算 | `max_num_batched_tokens ∈ {512,2048,8192}` | B=8，L_in=2048 | 长 prompt 下 chunk 大小对 TTFT 与公平性的影响 | 中 |
| S8 | **容量上限** | 并发 8→64 递增，扫 `num_kvcache_blocks` | L_in=512，L_out=32 | 找"不抢占"的最大并发；观察抢占后吞吐塌陷曲线 | ⏱ |
| S9 | API 服务层 | 并发 `C ∈ {1,4,16,32}`，流式/非流式 | L_in=128，L_out=32 | L2 吞吐与 L1 的差；SSE 开销；p99 | ⏱ |
| S10 | **分层耗时拆解** | B=1/8 下把每 step 拆成 调度 / 前向 / 采样 / 反解 | 同 S2 | 回答 Q4：Python 开销占比多少 | 中 |
| S11 | 算子级 profile | `torch.profiler` 抓 20 个 decode step | B=1，fp32 | 找 top-5 热点算子（是否 SDPA / GEMM / KV gather） | 中 |

**core 档（已定稿，空载实测 ≈7 分钟，共享机器上 7–13 分钟）**——回答 Q1/Q2/Q4，L1 为主、L2 一档：

| 序 | 场景 | 点数 | 预算 | 实测 |
| --- | --- | --- | --- | --- |
| 1 | S0 硬件探针 | 4 个数 | 1 min | 20 s |
| 2 | S1 线程 {8,16,32} × B{1,8} | 6 | 3 min | 3.6 min |
| 3 | S2 批大小 {1,2,4,8,16} | 5 | 3 min | 2.4 min |
| 4 | S3 输入长度 {128,512,2048} @B=1 | 3 | 3 min | 1.4 min |
| 5 | S6 前缀缓存 on/off @B=4 | 2 | 1 min | 0.6 min |
| 6 | S8 容量：并发 {8,32}、KV 固定 128 块 | 2 | 2 min | 1.7 min |
| 7 | S9 API 并发 {1,8} 非流式 | 2 | 2 min | 0.9 min |
| — | S10 分层拆解（复用 `raw/` 里所有 run 落盘的 `steps`，不额外跑） | 0 | 0 | 0 |

smoke 档（先验证 harness 能跑，空载 ≈2 分钟、满载 ~6 分钟）：S0 + S1{16,32}×B{8} + S2{1,8} + S3{128}。
full 档：加上 S4/S5/S7（S5 在本机会自动跳过 bf16），预计 20–30 分钟。

> 预算按 16 线程、单流 decode 约 5 tok/s、`L_out=32` 估的，跑完已回填实测值
> （`--num-kvcache-blocks 128`、`--reps 2`）。`L_out=32` 而不是更大，是因为
> CPU 上 128 token 的 E2E 已经 25 秒，翻倍会把 core 档顶出 20 分钟。

---

## 8. 瓶颈定位方法（Q4 的具体手段）

1. **分层计时**：在 `LLMEngine.step()` 内部用 `perf_counter` 打点
   （`schedule` / `model_runner.run` / `postprocess`），由 harness 聚合；
   需要给 engine 加一个**可选的、零开销关闭**的 `trace` 钩子（默认 None，不影响现有测试）。
2. **per-step 序列**：把每个 decode step 的耗时、batch 大小、context 长度落盘，
   画"context 长度 vs step 耗时"散点，验证是否被 KV gather 拖慢（naive decode 目前
   每层对每个请求都做一次 `_gather_cached`，怀疑是热点）。
3. **roofline 对照**：实测 tok/s vs `BW_eff / 权重字节`。差距 > 2x 说明不是纯带宽受限。
4. **thread scaling 效率**：$E_T = \frac{\text{吞吐}_T}{T \cdot \text{吞吐}_1}$，
   掉到 0.5 以下说明内核并行度不够（小 batch 下 GEMM 分块切不开）。
5. **`torch.profiler`**：确认 top 热点是 `addmm` / `baddbmm` / `index_select` / `copy_`。

---

## 9. 交付产物清单（契约）

```
benchmarks/
├── BENCHMARK.md          # 本文：标准
├── bench_cpu.py          # harness：--scenario all|S1..S11|smoke, --tier, --json-out
├── make_report.py        # 由 results/*.json 生成 RESULTS.md + SVG 图
├── results/
│   ├── env.json          # 环境快照（§2.4）
│   ├── raw/S1_T16_B8.jsonl   # 每次重复的原始样本（含每 step 耗时）
│   ├── summary.csv       # 一行一个场景点，可直接丢进表格
│   └── RESULTS.md        # 结论：数字 + 图 + 瓶颈分析 + 优化建议
└── results/figs/*.svg    # 无 matplotlib 依赖，手写 SVG
```

`summary.csv` 字段（固定，缺列视为不合格）：

```
scenario,tier,model,dtype,device,threads,batch,prompt_len,output_len,
n_requests,wall_s,ttft_p50_ms,ttft_p99_ms,itl_p50_ms,itl_p99_ms,
tpot_p50_ms,e2e_p50_ms,e2e_p99_ms,out_tok_s,total_tok_s,req_s,
cpu_util,peak_rss_mb,kv_usage_peak,preemptions,status
```

`raw/*.jsonl` 每个点一个文件（`S2_B8_L128_out32_T16_r1.jsonl`），三种行：

```
{"type":"summary",  ...27 个字段，与 summary.csv 同构 }
{"type":"request",  req_id, prompt_len, out_tokens, ttft_ms, e2e_ms, prefill_ms,
                    finish_reason, itl_ms:[...] }
{"type":"steps",    steps:[{i, is_prefill, n_seqs, n_tokens, schedule_ms,
                            forward_ms, postprocess_ms, step_ms, kv_usage}] }
```

`steps` 是 S10 分层耗时的唯一数据源（`make_report.py` 从 `raw/` **全部 run** 反推，
不是只取 S2 的，不额外跑场景；所以 §10 的步数是各场景 step 数之和）。

**RESULTS.md 必须包含**（`make_report.py` 逐条生成，缺项视为不合格）：

| # | 内容 | 生成位置 |
| --- | --- | --- |
| 1 | 结论摘要：实测峰值 tok/s、单流 vs roofline、单流 ITL、最长 prompt 的 TTFT | §1 |
| 2 | 环境快照 + 一条复现命令 | §2 |
| 3 | 硬件探针与 roofline 分母（含 bf16 模拟告警） | §3 |
| 4 | S1/S2/S3/S8/S9 每条曲线的表 + SVG 图 | §4–§8 |
| 5 | 分层耗时：schedule / forward / postprocess 在 prefill 与 decode 的占比 | S10 |
| 6 | SLO 视角：ITL p99 ≤ 50 ms 下的最大吞吐与达标配置数 | SLO |
| 7 | 瓶颈证据：MFU 表 + 线程扩展效率 $E_T$ | 瓶颈 §.1/.2 |
| 8 | **优化建议清单 R1–R5**（收益 ÷ 成本排序，每条带验证方法） | 瓶颈 §.3 |
| 9 | 已知偏差与不可比之处 | 最后一节 |

图固定三张（`figs/*.svg`，无 matplotlib）：`s1_threads`、`s2_batch`、`s3_prompt`。

---

## 10. 复现

```bash
cd mini-vllm
export MINI_VLLM_BENCH_MODEL=/path/to/Qwen3-0.6B   # 或者每次传 --model

python benchmarks/bench_cpu.py --scenario smoke    # 2-6 分钟，先确认能跑
python benchmarks/bench_cpu.py --scenario core     # 7-13 分钟，交付用
python benchmarks/bench_cpu.py --scenario full     # 20-30 分钟，多 S4/S5/S7
python benchmarks/make_report.py                   # 生成 RESULTS.md + figs/*.svg
```

`--fresh` 会清空 `results/`（含上次的 `RESULTS.md`/`figs`），保证产物只对应一次运行。
`--reps N` 控制重复次数（默认 2，报中位数且偶数取中间两个的均值；速率列见 §6
第 2 条，按中位 wall 重算而不是取速率的均值），
`--enable-prefix-cache` 打开前缀缓存（**默认关**：重复共用同一个 engine，
开着缓存时第 2 次重复只 prefill 未命中的部分，重复就不独立了；S6 场景自己开），
`--threads N` 控制 torch intra-op 线程数（默认跟随 torch，本机 16）。

harness 只依赖 torch / transformers / 本项目，**不引入 matplotlib / psutil**
（RSS 与 CPU 直接读 `/proc`，图用手写 SVG），保证在任意 CPU 机器上可复现。

---

## 11. 已定 / 待议

### 已定（v0.2）

| 项 | 结论 |
| --- | --- |
| 压测时长 | **core 档 ≤20 分钟**，先跑通再谈扩展 |
| 主口径 | **L1 引擎层 + `generate()` 路径为主**；L2 服务层只出"框架开销"副表 |
| 优化 | **本轮只测不改**，代码不动；优化建议写成清单，下一轮再改 |
| 图依赖 | 不引入 matplotlib / psutil，RSS/CPU 读 `/proc`，图手写 SVG |

### 待议（本轮已逐条落地，记录结论）

| 原议题 | 本轮结论 |
| --- | --- |
| **SLO 门槛** | 用 `ITL p99 ≤ 50 ms`。实测**没有任何配置达标**（最宽松的 B=1 也有 186 ms），所以 goodput 恒为 0；报告因此改成"只报原始吞吐 + p99 并标注达标情况"，不再算复合 goodput，避免口径吵架。门槛值保留，等优化后再看。 |
| **`ignore_eos` 固定输出长度** | S1–S4 / S6 / S8 全部 `ignore_eos + temperature=0`，长度严格可控、数字可复现。自然 EOS 的对照放在 S9（走 HTTP 真实请求），已验证停得下来。 |
| **KV 预算固定值** | 定为 `num_kvcache_blocks = 128`、`block_size = 32`（4096 token）。**这个池子并不宽裕**：L=512 时 B=8 就已 `kv_usage=1.0` 并触发抢占，S8 因此正好测到容量塌陷——比"放大到不会满"更有信息量，故维持 128 不变。 |
| **跟 vLLM CPU 后端横向比** | 本轮不做（需另搭环境、编译久）。报告里改用 **roofline + 峰值 GFLOPS 的 MFU** 做绝对标尺，代替横向对比；横向比留作附录。 |
| **`trace` 钩子** | 已加：`LLMEngine(..., trace=callable)`，默认 `None` 时零开销（有单测覆盖 `test_engine_without_trace_is_untouched`）。每 step 吐 `schedule_ms / forward_ms / postprocess_ms / step_ms / is_prefill / n_seqs / n_tokens / kv_usage`，报告的"分层耗时"章节直接由它生成。 |

### 本轮新增的两条硬约束

1. **S6 必须先预热一次同前缀请求**再测。否则并发下发的同前缀请求会一起进 prefill、
   谁也没命中缓存，测出来"前缀缓存无收益"是假的。预热后 TTFT 3,849 → 467 ms（8.2×）。
2. **bf16 要先探测再决定测不测**。本机 bf16 GEMM 只有 fp32 的 0.04%（无原生 BF16
   指令，torch 走模拟），此时跑 bf16 场景只会得到误导性数字，S5 自动跳过并在报告里告警。


## 性能历史看板

单轮门禁回答"这一轮值不值"，但不能回答"这条线整体长什么样"。历史视图统一在这里：

| 入口 | 内容 |
| --- | --- |
| `benchmarks/results/dashboard/index.html` | 全部周期的 perf_index 曲线、分项曲线、比值热力、版本卡、明细表（单文件，`file://` 可开） |
| `benchmarks/results/versions/vNNN/` | 每个合入版本的冻结产物（manifest / ledger / metrics.csv / trend / 看板快照 / README） |
| `benchmarks/PERF_TREND.md` + `figs/*.svg` | 给 `RESULTS.md` 内嵌的轻量趋势图 |

一条命令刷新全部产物：`python scripts/prelease_publish.py --run-id <id>`。
口径、目录结构与改动方法见 `benchmarks/DASHBOARD.md`。

# b8 一步归因：`mm` 是 prefill 残影、decode 由 `bmm` 主导 —— 仍无新杠杆（v2，151003 更正）

环境/调度层的门（GC、钉核、自旋、分配器）都关了，剩下唯一还值得复核的是**这一步自己的
算子构成**：如果现行代码里冒出一块 `071007` 没记过的非 GEMM 时间，那才是新候选。
本文 v1 用 `torch.profiler` 对 shipped 的 `decode_b8` / `prefill_512` 取证，**不改引擎、不跑门禁**；
v2 按算子**调用次数**把同一个窗口无损拆开，更正 v1 把窗口构成当成一步构成的两处方向性错误。

复现：`benchmarks/results/gates/135001-r2/step_profile.py` → `step_profile.json`。
**更正（151003）**：v1 说"占比是尺度无关的"——占比对**尺度**不变，对**窗口构成**并不不变；
下面两张表证伪了 v1 的映射。绝对 ms 带 profiler 开销，仍不作分母。

## 1. 该窗口不是一步：里面含着一次 1024-token prefill

`decode_b8` 的 profiled window 3531 ms 是 `run_case` 的**整段生命周期**（`step_profile.py:43-44`
把 `profile(...)` 包在 `run_case` 外面，而 `run_case` 先 prefill、再循环 15 个 decode step），
其中 prefill 约占 2.0 s、decode 本体约 1520 ms。这里的 prefill 不是小 prefill：
`golden.json` 记 `decode_b8` 是 **8 条 seq × 128 prompt token = 1024 行**，
`max_num_batched_tokens=16384` 让它们合成**一个** 1024 行 forward。三个调用计数同时精确闭合，可无损拆分：

| 计数 | 实测 | 分解 | 含义 |
|---|---|---|---|
| `aten::mm` | **112** | 28 层 × 4 个线性 = **恰好一次 forward** | **一次 prefill forward，零个 decode forward** |
| `aten::bmm` | **1696** | 1（prefill 的 LM head）+ 15 × 113（28 层 × 4 线性 + 1 head） | decode 的**线性**走 panel bmm |
| SDPA | **644** | 8 seq × 28 + 15 × 28 | prefill 8 条 + decode 15 步 |

对照实验：`prefill_512` 只有 prefill、零 decode step，`mm` 也是 **112**、`bmm` 只有 **1**——
同一个 `mm` 计数出现在两个窗口，故 `mm` 是 prefill 的签名。机制在
`mini_vllm/layers/linear.py:81,93`：`0 < rows <= _BMM_PANELS(8)` 走 `torch.bmm`，
只有大 M 的 prefill forward 才落到 `F.linear` → `aten::mm`。**decode 的 `aten::mm` 次数为 0。**

因此 v1 的 `aten::mm` **49.5% 全部属于 prefill**；v1 §1 表不能当作一步的构成。
量纲也自洽（`step_attribution.json`）：用 `prefill_512` 的每行 `mm` 成本外推到本窗口的 1024 行
预测 **1250 ms**，实测 **1748 ms**（1.40×，即 M 从 512 涨到 1024 后每行成本上升）；
若窗口里只有 64 行 prefill，预测只有 **78 ms**，与实测差 22×，故 `mm` 既不可能属于小 prefill、
也只能属于 prefill 而不可能是 decode。

## 2. decode-only 构成（按 `071007` 的 101.3 ms/步）

| 块 | ms/步 | 占比 | 算子 |
|---|---|---|---|
| body linear（112 次/步） | 54.35 | 53.7% | **bmm** |
| LM head（1 次/步） | 17.20 | 17.0% | **bmm** |
| attention | 13.19 | 13.0% | bmm + SDPA |
| **`aten::mm`** | **0.00** | **0%** | prefill only |

即 `bmm` ≈ **70.6%**、SDPA ≈ **13.0%**、GEMM+attention ≈ **83.7%**，与
`docs/CLOSED_DOORS.md:26` 记的"GEMM 占 70.7%"一致（那份记录本来就是对 decode 说的）。
v1 §3 把 `mm` 认作"线性"、把 `bmm` 只认作"LM head 面板 + attention"，两处方向都反了；
"差异只有几个点"的说法也就失去了依据——v1 §1 表不是那张分母。

## 3. 更正后的距离：不在读墙，而在 M=8 sgemm 内核效率

b8 body linear 每步搬 2.3839 GB，`071007` 的 54.35 ms 对应 **≈ 43.9 GB/s**；
按整步 101.3 ms 折算是 23.5 GB/s。相对 70.3 GB/s 的纯读墙这就是 **0.62× / 0.36×**，
`142609` 独立测得 b8 linear 31.8–33.1 GB/s（**0.47–0.50×**）。所以 v1 引以为据的
"已在 roofline"不成立：decode 线性确实**离带宽墙还有约 2×**，其性质是
**M=8 小 sgemm 的内核效率上限**（8 线程 ~139 GFLOP/s，`#16`），不是带宽饱和。

但**关闭结论不变，理由换成实测**：`142609` 把 b8 linear 的可得收益界在 index ≤ 1.02–1.03，
`#16` 把 decode GEMM 定价在 M=8 sgemm 平台的 93–104%，两者都 < 1.03。

## 4. 关闭结论只依赖 in-situ 配对测量，不依赖本文这张表

`#1`（attention/KV 镜像，实测 1.0278 < 1.03）、`#5`（LM head 面板，1.0085–1.0147）、
`#12`（prefill 非 GEMM，1.0280\*）、`#16`（16 线程只给 GEMM，0.9206）都是**同代码配对 A/B**
（`133419` n=28、`115006` 三臂、`110009`）得出的，与 profiler 窗口的构成无关，故全部仍然成立。
本轮更正的是**归因文字**，不是任何一个门的结论；也没有出现 `071007` 没记过的算子族
（`index_copy_` 在窗口里是 77.35 ms，摊到 1 次 prefill + 15 步 = 16 个 forward 约
**4.8 ms/步**，与 `#1` 记的 KV store 5.33 ms 同量级——注意 v1 §3 把 2.2% 直接当成 5.33 ms
也是错的，2.2% 是 77 ms）。

## 5. 遗留（本轮不改，登记备查）

1. `benchmarks/results/gates/135001-r2/step_profile.py:84` 把 `steps` 硬编码成 `2`（16 token 有
   15 个 decode step），且分母含 prefill，于是 `implied_decode_bw_gbs` 报 **1.4 GB/s**，
   比真实值低约 17×。正确值：2.3839 GB / 101.3 ms ≈ 23.5 GB/s。
2. `benchmarks/bench_gate.py:182-187` 其实已经算出 decode-only 窗口（`decode_wall`，就是为了
   防止"prefill 的赢面冒充 decode 的赢面"），但它只喂给返回的 `decode_tok_s`，**没有暴露给
   profiler**；要彻底消除本节第 1 条，应让 `run_case` 把该窗口交给 `step_profile.py`，而不是
   再按 op 计数反推。

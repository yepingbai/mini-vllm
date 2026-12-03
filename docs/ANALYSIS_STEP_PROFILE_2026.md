# 现行代码的 b8 一步归因：与 `071007` 差几个点，没有新增非 GEMM 块 —— 也就没有新杠杆

环境/调度层的门（GC、钉核、自旋、分配器）都关了，剩下唯一还值得复核的是**这一步自己的
算子构成**：如果现行代码里冒出一块 `071007` 没记过的非 GEMM 时间，那才是新候选。
本轮用 `torch.profiler` 对 shipped 的 `decode_b8` / `prefill_512` 取证，**不改引擎、不跑门禁**。

复现：`benchmarks/results/gates/135001-r2/step_profile.py` → `step_profile.json`
（`aten::mm`/`bmm`/SDPA 的自 CPU 时间占比是尺度无关的，绝对 ms 带 profiler 开销，不作分母。）

## 1. `decode_b8`（profiled window 3531 ms，占比）

| 算子 | 占比 |
|---|---|
| `aten::mm` | **49.5%** |
| `aten::bmm` | **30.6%** |
| `_scaled_dot_product_flash_attention_for_cpu` | 6.1% |
| `aten::mul` | 2.4% |
| `aten::index_copy_`（KV 写入） | 2.2% |
| `aten::copy_` | 1.2% |
| `aten::silu` | 1.0% |
| `aten::pow` / `add` / `cat` / `sum` | 0.9 / 0.9 / 0.35 / 0.4% |

## 2. `prefill_512`（854 ms）

`aten::mm` **73.2%**、SDPA 12.0%、`mul` 4.1%、`index_copy_` 1.6%、`bmm` 1.4%、其余 <1.5%。
prefill 的 bmm 只占 1.4%，与 `#12` 记的"非 GEMM 107.7 ms、全删也只有 1.0280\*"一致。

## 3. 与 `071007` 的在位归因对照

`071007` 的 b8 一步 101.3 ms = 线性 54.35（53.7%）+ LM head 17.20（17.0%）+ attention 13.19（13.0%）
+ RMSNorm 6.63 + RoPE 3.53 + Silu 1.97 + 其他 4.4。本轮占比：`mm` 49.5%（对应线性）、
`bmm`+SDPA 36.7%（对应 LM head 的 panel bmm + attention）、`mul` 2.4%（norm/rope 的逐元素部分）。

差异只有几个点，方向也可以解释：profiler 逐 op 记账会把 Python 侧的小算子摊薄，而 `bmm`
一项同时含 LM head 面板读（0.6223 GB/步）与 attention 两次 bmm；没有出现任何
`071007` 没记过的算子族，也没有出现新的大块（`index_copy_` 2.2% 就是 #1 记的 KV store 5.33 ms 那一块）。

**结论：现行代码的步内构成与决策表里那张分母一致，`#1`（attention/KV 镜像，实测 index 1.0278 < 1.03）、
`#5`（LM head 面板，1.0085–1.0147）、`#12`（prefill 非 GEMM，1.0280\*）、`#16`（16 线程只给 GEMM，
0.9206）的关闭结论都仍然成立。本轮没有找到新的非 GEMM 块，因此也没有新候选。**

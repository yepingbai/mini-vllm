# 分支三分类（DRAFT 证据文件）：`093001`

`090007` 量到 355 条循环分支里有 **83 条仍携带未落地代码**，但只给了数字，没有回答
"这 83 条里到底是什么"。合同规定失败也保留分支、不许删，所以这个堆只会长；能让人类
动手收缩它的唯一方式，是逐条说清**它当时在改什么**、以及**这个改动是否被一个对它无效的
判据否决过**。

本文件给出该表。生成器：`benchmarks/results/gates/093001/branch_triage.py`
（只读 `git` plumbing + `benchmarks/ledger/*.json`，产物 `branch_triage.json`）。

## 1. 方法

1. `git cherry prerelease <branch>` 的 `+` 行 = 该分支还有未落地的补丁（patch-id 判等，
   cherry-pick 过的算已落地）——与 `090007` 同一判据；
2. 只看代码路径（`mini_vllm/`、`benchmarks/bench_gate.py`、`scripts/run_gate.py`）的 diff，
   用 `-U0` 的 hunk 头把改动归约成 `(文件, 所在 def/class)` 的签名；
3. 签名相同的分支归为一簇（同一杠杆的不同尝试）；
4. 按台账 `run_id` 关联判决与 `perf_index`；
5. 用一张手写的关键字表（`DEAD_ROUTES`，逐条对 `docs/CLOSED_DOORS.md` 的 #1–#16 与
   `BC1-E*` 作废登记）判"是否是已关闭的门"；
6. 按提交主题把每条分支分成 **perf 杠杆 / 门禁工具 / 正确性修复 / API / 纯记账** 五类。

## 2. 结果：82 条带代码的分支，只有 35 条是"性能杠杆"

| 分类 | 条数 | 它当时在做什么 | 被什么判据否决 |
| --- | --- | --- | --- |
| **性能杠杆** | **35** | 想推 `perf_index` 过 1.03 | 门禁（合适） |
| **门禁工具** | **5** | 修 `run_gate.py` 的判定口径（判据域、样本数对齐、样本下限） | **门禁（判据错位）** |
| **正确性修复** | **19** | 修 eos/stop/min_tokens、block_size=1 的块分配、`top_k` 钳位、客户端断连、detokenizer 冻结…… | **门禁（判据错位）** |
| **API 行为** | **13** | `/health` 探活、`max_tokens` 预算拒绝、不服务的 model 串、SSE `include_usage`…… | **门禁（判据错位）** |
| 纯记账残留 | 10 | 只有 ledger/看板提交，代码来自同分支更早的尝试 | — |

**这是本文件的主要结论：这堆分支不是 82 次失败的实验，而是 35 次失败的实验 + 37 件
"被一个和它无关的判据否掉的工程活"。** 后者永远不会因为门禁跑得更多而落地：门禁的
`perf_index` 对 "eos 归一化" 或 "/health 是否探活" 没有任何分辨率，它们跑 100 次也还是
`rejected`，而它们的价值只在 `pytest` 与行为测试里。

## 3. 37 件判据错位的活（建议单开一条 `fixes` 通道）

### 3.1 正确性修复（19）

| run_id | 改的是什么 | 疑似的门 | 判决 | pi |
| --- | --- | --- | --- | --- |
| `002004` | fix(registry): pin 001005 in MEASURED_UNSTABLE (append-only) | cd#16 | rejected | 1.0629 |
| `053641` | bound an explicit num_kvcache_blocks and make the CUDA memory probe reachable | cd#2,cd#3,cd#11 | rejected | 1.0237 |
| `120804` | fix(gate): non-finite/zero samples are a hard failure, not a silent pass (120804) | cd#16,cd#11 | rejected | 1.0076 |
| `124848` | perf(linear): shape-tabled prefill panels above the decode guard | cd#3,cd#16 | rejected | 1.0138 |
| `135205` | fix(sampler): per-row top_k guard so a disabled row is not clamped to k=1 | cd#2,cd#11,cd#12/#13 | rejected | - |
| `140001` | fix: honour repetition_penalty < 1 as a boost (D2) + docs errata | cd#2,cd#11 | rejected | - |
| `152002` | fix(sampling): keep eos/stop out of the completion while min_tokens is unmet | cd#16,cd#10,cd#11 | rejected | - |
| `153137` | fix(async): let a client disconnect actually abort its sequence | cd#11 | rejected | - |
| `154326` | fix(block): allocate a decode block for every token when block_size is 1 | cd#16,cd#11 | rejected | - |
| `160003` | fix(160003): stop the detokenizer freezing when a tokenizer rewrites emitted text | cd#16 | rejected | - |
| `161533` | fix(161533): publish kv block size to Sequence before warmup; pin real preemption | **未登记** | rejected | - |
| `172746` | wip(engine): judge token-id integrality, not only ordering, at admission | cd#14,cd#16 | rejected | 1.0000 |
| `175001` | fix(kv-mirror): read the rows the decode plan assigned, not the first B | cd#1,cd#2,cd#11 | rejected | - |
| `175339` | fix(block-manager): guard double allocation with a RuntimeError, not an assert | cd#11 | rejected | 1.0000 |
| `180643` | fix(kv): charge the paged pool before sizing the dense mirror | cd#1,cd#2,cd#11 | rejected | 1.0000 |
| `182416` | fix(eos): normalise the tokenizer's eos declaration at its single write point | cd#16,cd#11 | rejected | 1.0000 |
| `183626` | fix(platform): credit reclaimable clean page cache in the cgroup KV headroom | cd#14,cd#11 | rejected | 1.0000 |
| `220932` | wip(detok): make the min_tokens stop search start-aware so a straddling stop is honoured | cd#16 | rejected | 1.0000 |
| `224237` | wip(detok): make the min_tokens stop search start-aware so a straddling stop is honoured | cd#16 | rejected | 1.0000 |

其中若干是**用户可见的 bug**，不是性能优化：`182416`（eos 声明归一化）、`152002`
（`min_tokens` 未满足时 eos/stop 泄漏进补全）、`154326`（`block_size=1` 时按 token 分配块）、
`135205`（关闭的 `top_k` 被钳到 1）、`140001`（`repetition_penalty < 1` 当惩罚而非提升）、
`153137`/`022616`（客户端断连不中止序列）、`160003`/`220932`（detokenizer 遇到改写的
stop 会冻住）、`232002`/`222029`（拒绝服务不了的 model 串 / 预算不够的 `max_tokens`）。

### 3.2 门禁工具（5）

| run_id | 改的是什么 | 疑似的门 | 判决 | pi |
| --- | --- | --- | --- | --- |
| `112453` | tooling(a15): stage in_flight.json from gate-dir creation to record | cd#16,cd#11 | rejected | 1.0000 |
| `214206` | wip(gate): judge every case on its own field, not the longest vector | cd#16,cd#11 | rejected | 1.0000 |
| `223004` | wip(gate): single-source the judged-field map and record metrics[case].judged | cd#16 | rejected | 1.0000 |
| `225002` | wip(gate): fail a round whose two sides contribute different sample counts to the judged field | cd#16,cd#11 | rejected | 1.0000 |
| `230001` | wip(gate): floor the judged field's usable sample count, not only the throughput count | cd#16,cd#11 | rejected | 1.0000 |

这 5 条修的是**测量本身**：判据域按 case 取（`214206`、`223004`）、两臂样本数不等时判
失败（`225002`）、判据域可用样本数下限（`230001`）、`in_flight` 标记的清理（`112453`）。
它们被"自己修的那个门"否决，属于自指错位。

### 3.3 提议（不生效，需人类批准）

> 增设 `fixes` 通道：不跑 `run_gate.py`，判据是 `pytest` 全绿 + 该修复对应的行为测试
> （新增用例），不参与 `perf_index`、不占版本号、不要求 1.03。台账 `kind` 记
> `correctness`，`decision` 记 `landed`（或保留 `rejected` 但加 `lane: fixes` 字段）。

理由：现状下这 37 条按合同永远不会落地，而其中至少 10 条是用户可见的 bug；而门禁对它们
的判决既不是"错"，也不是"对"，是**没有定义**。风险：`fixes` 通道可能被用来偷渡性能改动
——缓解是只允许 `mini_vllm/` 中非热路径文件 + 必须附行为测试，且 `perf_index` 一律记 `-`。

## 4. 35 条性能杠杆：34 条已登记，1 条未登记

| run_id | 改的是什么 | 已登记的门 | 判决 | pi |
| --- | --- | --- | --- | --- |
| `001005` | wip(threads): widen prefill to 1.5x physical cores (24 on 16c/32t) | cd#16 | rejected | 1.0594 |
| `001511` | mem-001511: charge the dense KV mirror to the CPU auto-size budget | cd#1,cd#2,cd#11 | rejected | 1.0000 |
| `003246` | wip(threads): widen prefill to physical + a quarter SMT siblings (20 on 16c/32t) | cd#16 | rejected | 1.0507 |
| `004224` | wip(threads): widen prefill only for a long single-sequence prefill | cd#16 | rejected | 1.0672 |
| `010139` | detokenizer: make min_tokens a delay, not a veto, on stop strings | cd#16 | rejected | 1.0000 |
| `010202` | wip(threads): widen prefill only for a long single-sequence prefill | cd#16 | rejected | 1.0529 |
| `011837` | wip(threads): widen prefill only for a long single-sequence prefill | cd#16 | rejected | 1.1006 |
| `015004` | perf(head): store tied embed/LM-head as [hidden,vocab] so logits GEMM uses contiguous B | cd#3,cd#16 | inconclusive | 0.9941 |
| `021011` | wip(attn): reuse scratch buffers for decode KV gather (approved attn-kv-021011) | cd#2,cd#11,cd#12/#13 | rejected | 0.9313 |
| `023005` | wip(head): N-tile the LM-head vocab GEMM to keep MKL B-pack in L3 | cd#3,cd#4 | inconclusive | 1.0353 |
| `033007` | wip(gemm): 4 column panels for the 622MB LM head (34->52 GB/s) | cd#3,cd#16 | rejected | 1.0022 |
| `034009` | perf(attn): drop redundant KV-store mask and per-layer metadata rework in decode | cd#2,cd#14,cd#16,cd#11,cd#12/#13,cd#8 | rejected | 1.0065 |
| `041002` | wip(linear): key the large-weight panel count on rows — 16 panels for one row, 4 wider (E2) | cd#3,cd#5,cd#6,cd#16 | rejected | 0.9965 |
| `044045` | detokenizer: make min_tokens a delay, not a veto, on stop strings | cd#16 | rejected | 1.0000 |
| `045003` | perf(attn): gather decode KV into a reused scratch buffer via index_select(out=) | cd#2,cd#11,cd#12/#13 | rejected | 0.9186 |
| `051009` | wip(linear): 8 column panels for the large LM head at M=1, 4 at M>=2 | cd#3,cd#5,cd#14,cd#16 | rejected | 1.0131 |
| `053002` | wip(block_manager): hand out the lowest free block id so prefix-cached tables stay one ascending run | cd#2 | rejected | 1.0105 |
| `053005` | wip(rope): fuse q\|k rotary embedding into one call, drop fp32 no-op casts | cd#3,cd#15,cd#14 | rejected | 0.9916 |
| `054005` | wip(linear): rows>=4 decode panel GEMM with weight as A operand | cd#3,cd#16 | rejected | 0.8996 |
| `055510` | settle the abort/close path's bookkeeping so /metrics cannot freeze | cd#16 | rejected | 0.9993 |
| `061001` | perf(linear): pick head panels by row count (8 at M=1, 4 at M=8) | cd#3,cd#5 | rejected | 1.0016 |
| `agent1` | wip(attn): fuse per-layer K/V store into one index_copy_ | cd#14,cd#11,cd#12/#13,cd#8 | - | - |
| `074008` | wip(runtime): madvise huge pages for weight and KV storages before first touch | cd#2,cd#3,cd#9,cd#11 | rejected | 1.0240 |
| `080007` | perf(linear): head bmm weight-as-A operand orientation | cd#3,cd#16 | rejected | 1.0244 |
| `111014` | wip(111014): bmm-native packed projection weights (pack after load, LinearBase only) + docs/calibration bookkeeping | cd#2,cd#3,cd#4 | rejected | 1.0051 |
| `112001` | wip(112001): keep batch-1 on the dense weight (strided operand 0.72-0.77x faster at M=1), packed operand only for M>=2 | cd#2,cd#3,cd#4 | rejected | 0.9996 |
| `132037` | RMSNorm: use fused F.rms_norm instead of the decomposed chain | cd#3,cd#15,cd#14,cd#16,prec | rejected | 0.9926 |
| `170725` | linear: choose decode bmm panel count from rows as well as weight size (gemm-linear-170725) | cd#3,cd#6,cd#16 | rejected | 1.0278 |
| `200739` | linear: contiguous panel copies built once at load (200739) | cd#3 | rejected | 1.0274 |
| `204426` | perf(204426): take 8 narrow bmm panels at rows==1, keep 4 wide panels for rows>1 | cd#3,cd#5 | rejected | 1.0099 |
| `210135` | perf(activation): activate the SwiGLU gate in place in the fused gate_up buffer | cd#3,cd#14,cd#11 | rejected | 1.0311 |
| `212458` | perf(layernorm): fold the residual add and the weight scale into their buffers | cd#15,cd#10,cd#11 | rejected | 0.9738 |
| `215701` | wip(threads): widen prefill to 1.5x physical cores (24 on 16c/32t) | cd#16 | rejected | 1.0609 |
| `231304` | perf(loader): hoist the fp32 weight payload into one huge-page arena (gem-231304) | cd#3,cd#9,cd#16,cd#11 | rejected | 1.0177 |

按门聚合（同一门被反复重试的次数，正是"重开规则"该看的东西）：

| 已登记的门 | 分支数 |
| --- | --- |
| cd#16 | 19 |
| cd#3 | 18 |
| cd#11 | 9 |
| cd#2 | 8 |
| cd#14 | 6 |
| cd#12/#13 | 4 |
| cd#5 | 4 |
| cd#4 | 3 |
| cd#15 | 3 |
| cd#8 | 2 |
| cd#6 | 2 |
| cd#9 | 2 |
| cd#1 | 1 |
| prec | 1 |
| cd#10 | 1 |

**唯一未登记的一条**：`025005` — wip(embed_head): pad batch-1 LM head to 2-row GEMM (skip serial GEMV)。
它和 `cd#5`（b1 head panel 宽度）相邻但不同：`cd#5` 改的是**列面板数**，这条改的是
**行数**（把 M=1 的 GEMV 补成 M=2 的 GEMM）。算术上它不乐观：b1 head 读 0.6223 GB、
在位 62 GB/s ≈ 10 ms，补行不减少任何字节，只把 GEMV 换成 GEMM 路径（多一倍 FLOP，
2.49→4.98 GFLOP，相对 8 线程 sgemm 的 139 GFLOP/s 仍是 0.036 ms 级，可忽略）；
`cd#5` 与 `cd#15` 已经量到同族写法收益在 ±3% 以内，折算 index 上限约 1.01。所以它
**不值得再烧一次门禁**，值得的只有一次微基准（`025005` 当时 `inconclusive`，没有读数）。

## 5. 口径与局限

- **关键字判门是粗的**：`attn`/`mask`/`threads`/`sampler` 这些词在 `mini_vllm/` 里到处都是，
  所以"已登记"是**上界**（宁可误判成已关闭，不可误判成新杠杆）；`DEAD_ROUTES` 表里每一行
  都写了对应的门号，人类可以逐条否掉。
- 签名只到 `def/class` 粒度：同一函数里的两个不同实验会被合成一簇（54 簇对 82 条分支），
  簇内条数不代表"重试了 7 次"，只代表"改的都是那个函数"。
- 分支未落地的原因未区分"被门禁否决"与"cherry-pick 冲突丢掉了"：`192001` 那条
  `candidate_dispatch_merge.patch` 已经 `git apply --check` 失败（见 `cd#14`），属于后者。
- 10 条"纯记账残留"里可能藏着被 cherry-pick 吞掉的代码改动，未逐条追（要追得算
  `git log --all --source` 的补丁等价性，本轮没做）。

## 6. 复跑

```bash
python benchmarks/results/gates/093001/branch_triage.py   # ~35 s，只读
```

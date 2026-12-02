# 发现：预填充加宽线程在出厂配置下不可达（并由此重算累计收益）

轮次：`015313`（7 个只读 lane，提案见 `.orchestrator/proposals/015313-v{A..G}.json`）。
本文只登记结论与证据，不改任何阈值、门禁用例、评测口径，也不改 `RELEASE_STANDARD.md`（政策修订以 vD 的草案形式留待人工决策）。

## 1. 事实

`prefill_threads()` 的加宽支路只有在 `target > 当前 torch 线程数` 时才会执行：

- `mini_vllm/engine/model_runner.py:714-722`：`target = prefill_threads(wide=...)`；`configured = torch.get_num_threads()`；`if target <= configured: return ...`（提前返回，不设线程）。
- `mini_vllm/platform.py:98-124`：`narrow = min(16, logical//2)`；`wide = min(24, logical, 1.5*(logical//2))`。两者都 ≤ `logical`。
- `mini_vllm/` 全树没有任何初始化阶段的 `torch.set_num_threads`；`server/cli.py` 不暴露 `--threads`；`config.py` 无线程字段；`engine/llm_engine.py` 不碰线程。

因此在出厂默认下 `configured == os.cpu_count() == logical`，于是 `target <= configured` **恒成立**，加宽永不触发。这不是本机特例，是结构性的（`wide <= logical == configured`）。
能触发加宽的只有两处：门禁（`benchmarks/bench_gate.py:55-58` 在 import torch 前导出 `OMP_NUM_THREADS=8`，`:298-301` 再 `set_num_threads(8)`，`scripts/run_gate.py:96,457-460` 传 `--threads 8`）与显式设小线程数的测试。

## 2. 对已登记收益的影响

`benchmarks/results/versions/v001..v010` + 账本重算：

| 口径 | 数值 |
| --- | --- |
| 按账本（v001..v010 连乘） | **2.580304890857378**（与记录值差 0，< 1e-6） |
| 剔除线程族（仅 v001..v009） | **2.21309818056774**（等于 v009 的累计值） |
| v010（091641，1.1659243）占比 | **14.23%** |

v001–v009 的 diff 均不含 `set_num_threads` / `prefill_threads` / `--threads`，属于真实算子收益；v010 是唯一的线程族版本（`2753a9a`）。
也就是说：**2.58x 里约 0.37x 发生在“基线 8 线程 / 候选 24 线程”这一门禁配置差上，而出厂进程跑在 32 线程，永远走不到 24。**

补充：`platform.py:81` 自己记录 32 线程解码是 56.7 ms 的超订阅悬崖，所以“出厂什么都不做”并非等价无害——它意味着解码停在悬崖工况，预填充也没有加宽。

## 3. 门禁测的不是出厂产品

| 维度 | 门禁 | 出厂（`server/cli.py`） |
| --- | --- | --- |
| 线程 | 8（OMP/MKL/OPENBLAS/NUMEXPR 预置 + `set_num_threads(8)`，inter-op 1） | torch 默认 = 32 |
| dtype | fp32（`--accuracy`） | `auto` → checkpoint bf16 |
| eager | `enforce_eager=True` | False |
| prefix cache | `--no-prefix-cache` | 开 |
| block / seqs / batched | 32 / 16 / 2048 | 256 / 512 / 16384 |
| 采样 | greedy + `ignore_eos` | temperature 1.0（`protocol.py:16,60`） |

结论（vF）：差异里唯一被“已接受收益”实际吃掉的是线程一项；其余差异只是让门禁读数和产品读数不能互相引用。

## 4. 为什么最近 8 次同变量都死在 CV 上

vB 对 51 个历史 `comparison.json` 的统计：

- 纯 CV 违规（无任何比值破底）只有 **2** 例，两例 perf_index 都 ≥1.03（1.1006、1.0717），loadavg 12.7 / 15.0，而全体中位数 7.26。
- 25 个 CV 越界行里，“丢掉最大样本后回到 0.08 以下”只有 11 行（44%），**没有任何一个 run 能被单点异常完整解释**。
- loadavg ≥12 的 10 个 run 里 9 个 CV 违规、9 个 perf_index ≥1.03 —— 主要变量是主机负载，不是样本离群。
- 预登记的“单点剔除后重测”规则在 51 个 run 里能救 **0** 个。

即：连续 8 次 `perf_index` 1.05–1.10 且零破底、零精度失败的拒绝，全部是“测不准”，不是“更慢”。现行规则把两者编成同一个 `passed=false`，这是本阶段真正的瓶颈。

## 5. 待人工决策（本轮不实施）

1. `015313-vD`：新增第三结论 `inconclusive: validity`（零阈值/零用例/零公式变更，独立数值判据保证任何破底或 `perf_index<1.03` 都不能被判为 inconclusive）。阻塞：需要人工批准修订 `docs/RELEASE_STANDARD.md`。
2. `015313-vA`：让线程宽度在产品里可达（暴露 `--threads` 或启动时按物理核钉住），并让加宽相对“钉住后的值”生效；这需要重测解码侧（32 线程是悬崖），不能和加宽混成一个变量。
3. 门禁记录 `comparison.json` 的 `loadavg` 采样点在测量之后（`scripts/run_gate.py:700-703`），因此“低负载准入”只能作为操作要求，不能作为可执行阈值。

## 6. 本轮不动的东西

`CLOSED_DOORS` 的 ceiling、门禁用例与阈值、`--sentinel-cases`（依旧禁止）、精度口径、`main` 分支。本轮候选提交（`114a54a`，加宽补丁）留在 `bench-dev-improved-015313-agent1`，**未合入** `prerelease`；落到 `prerelease` 的只有本文件、账本行与发布产物。

## 7. 本轮门禁读数（20261203-020455）

`perf_index=1.0935306`、`passed=false`、12/12 exact、零破底、零 `perf_index` 不足；6 条原因全是 CV：
`decode_b8.baseline.ttft_cv=0.095`、`decode_b8.candidate.ttft_cv=0.093`、`decode_b1.baseline.primary_tok_s_cv=0.085`、`decode_b1.baseline.ttft_cv=0.088`、`prefill_512.baseline.primary_tok_s_cv=0.093`、`prefill_512.baseline.ttft_cv=0.086`。

**新证据：轮次先后顺序本身是 ±5% 的系统偏差。** 四轮 decode_b8 比值按起始方分组：
- baseline-first（第 1、2 轮）：**1.0511 / 1.0531**
- candidate-first（第 3、4 轮）：**0.9513 / 0.9474**

ABBA/BAAB 只交换了每轮内部的顺序，而 `start_order` 每两轮翻转一次，于是同一个二值补丁先跑就被“看快” ~5%、后跑就被“看慢” ~5%。历史上 8 次加宽拒绝里 `decode_b8` 的 0.9709–0.9747 与这里的 0.947–0.951 同量级，**这批“回归”至少有一部分是首发惩罚，而不是补丁属性**。这条读数对仪器的意义大于对补丁的意义：现有四轮设计没有抵消首发偏差，只把它劈成了两半。

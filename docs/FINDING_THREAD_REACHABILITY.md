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

**疑似顺序效应（下一节已证伪）。** 015313 四轮 decode_b8 比值按起始方分组恰好劈开：
- baseline-first（第 1、2 轮）：**1.0511 / 1.0531**
- candidate-first（第 3、4 轮）：**0.9513 / 0.9474**

单看这一 run 像是"谁先跑谁被看快 ~5%"。**该解读在 021313 轮被 52 个归档 run（208 轮）的普查否定**：

- `start_order` 是**每个 pass** 的标签（`scripts/run_gate.py:512-536`），不是每轮的；默认 4 轮 = 2 pass × 2 轮，ABBA/BAAB 在 pass 内交替，所以设计**已经是 2×2 平衡**。
- 实测首发偏差：decode_b8 **−1.198%**（95% CI [−1.881, −0.516]，t=−3.40，n=52，40/52 同号）；decode_b1 −1.446%；prefill_512 −0.235%（t=−0.40，无效应）。即"先跑那方"约慢 0.60%，**不是 5%**。
- 2+2 设计把它抵消掉了：全体 208 轮的 b8 均值 0.9998，两个 pass 的均值对称地跨在 1.0 两侧。015313 的 −10.27% 是该 run 的离群漂移（≈3.6σ），不是系统性质。
- 因此按 pass 分层做"顺序校正"是数学恒等变换（每 run 2+2，`(mean_bf+mean_cf)/2` 就是四轮均值）：9 次加宽的 decode_b8 校正后仍是 **0.9864**（CI [0.9715, 1.0014]），prefill **1.1985**（CI [1.1685, 1.2286]，t=15.2）。**"加宽让解码慢 2.5–3%"的说法不成立，残差是 −1.4%（不显著）；"加宽提速预填充 ~20%"成立。**

真实存在的仪器缺陷是另一件事：`perf_index` 用的是**每侧 8 个样本的 pooled 中位数**（`run_gate.py:687-693`），当同一 pass 内的样本池是快/慢双峰时，中位数不会像平衡设计那样抵消 pass 常数，015313 的 pooled b8 1.0069 与分层 0.9924 就是这样分叉的；prefill 更明显（1.2396 vs 1.1818）。修正方案（改统计量、不改执行、零墙钟代价）见 `.orchestrator/proposals/021313-vC.json`，属人工决策。

## 8. 021313 轮读数（20261203-021545）

同一候选（`b85dfe6`，树与 56058ae 相同）：`perf_index=1.0812932`、`passed=false`、12/12 exact、零破底、零 `perf_index` 不足，只有 3 条 CV：
`decode_b8.candidate.ttft_cv=0.085`、`decode_b1.baseline.ttft_cv=0.081`、`prefill_512.baseline.primary_tok_s_cv=0.081`。
四轮 perf_index 1.0762 / 1.0935 / 1.0669 / 1.0180，loadavg [12.98, 8.76, 7.12]，210–213 s。
十次同变量、十次零破底、十次被 CV 拦下；解码比值 0.9935（015313）与 0.9940（021313）稳定，预填充 1.2246 / 1.2628。

## 9. A/A 对照：同一份代码也被同一规则拒绝（022341）

做法：2026-12-03 02:23 起一轮门禁，候选臂**不打任何补丁**，与基线臂同一棵树（`10d3b42`）。判读规则在跑之前写进 `.orchestrator/prereg/022341.json`。

读数（run `20261203-022341`，210 s，loadavg [14.53, 9.67, 7.61]）：

| case | 基线 tok/s | 候选 tok/s | 比值 | 基线 CV / 候选 CV | ttft CV |
| --- | --- | --- | --- | --- | --- |
| decode_b8 | 79.345 | 80.328 | **1.0124** | 0.019 / 0.031 | 0.085 / 0.084 |
| decode_b1 | 15.740 | 15.284 | **0.9710** | 0.066 / 0.078 | 0.057 / 0.078 |
| prefill_512 | 0.965 | 0.968 | **1.0026** | 0.087 / 0.086 | 0.087 / 0.087 |

- 6 条 CV 越界（b8 双侧 ttft、prefill 双侧 primary+ttft）；
- **`decode_b1_regressed:0.971`**：同一份代码被判"回退 2.9%"，越过 0.98 地板；
- 四轮比值 **1.0642 / 0.9493 / 1.0061 / 0.9528** —— 同一个二进制、同一轮次内漂移 **7.5%**；
- `rounds_not_consistent`、`perf_index=0.995<1.03`（A/A 的预期值，不是发现）。

结论（与预注册一致）：**被用来拒绝十次加宽的那条规则，对完全相同的代码同样拒绝，并且能在零代码差异下凭空造出 2.9% 的"回退"。** 因此十次加宽的拒绝不能归因于补丁；`perf_index` 1.05–1.10 与 0.995 的对照说明，在 8 样本/侧、单轮漂移 7.5% 的仪器上，3% 的判据不可分辨。`decode_b8` 的 1.0124 与 `decode_b1` 的 0.9710 也说明单 case 地板（0.98）随时会被 A/A 噪声击穿。

这条读数把政策修订从"建议"变成了"阻塞项"：在仪器修好之前，继续烧门禁不会产生可合入的版本。

## 10. A/A 复现（023149）：n=2，2/2 被拒

同设计、与 `022341` 相隔 7 分钟、loadavg [13.79, 9.46, 7.75]，210–213 s：

| run | perf_index | CV 越界 | 伪造的地板破底 | 四轮 perf_index |
| --- | --- | --- | --- | --- |
| 022341 | 0.9950 | **6** | `decode_b1_regressed:0.971` | 1.0642 / 0.9493 / 1.0061 / 0.9528 |
| 023149 | 0.9891 | **3**（含 `decode_b8.baseline.ttft_cv=0.132`） | `decode_b1_regressed:0.976` | 1.0691 / 1.0119 / 1.0012 / 0.9993 |

2/2 次"同一份代码被判不合格"，且 2/2 次都在 `decode_b1` 上凭空造出 **0.971 / 0.976**（2.4–2.9% 的"回退"）。两次的 decode_b1 比值都系统性小于 1.0，而两次的 `decode_b8` 是 1.0124 / 0.9864（跨在 1.0 两侧），`prefill_512` 1.0026 / 1.0051（贴 1.0）。

这提示一个比"仪器噪声大"更具体的问题：**候选臂在 decode_b1 上可能有一笔 ~2.5% 的结构性惩罚**（例如候选 worktree 的路径/页缓存/构建差异），n=2 还不足以下结论，但方向一致。若成立，则加宽实测的 `decode_b1` 1.0116 / 1.0300 不是"勉强过 1.0"，而是**背着一笔 2.5% 的 handicap 仍过了 1.0**，其真实效应应更正为 1.03 上下。

这条对记账很重要：它意味着 `decode_b1` 的 0.98 地板在这套 harness 上自带约 2.5% 的偏向，任何解码类补丁都会先被打掉 2.5% 再参与比较。需要一次**臂交换**（把两臂的 worktree 路径互换后再跑 A/A）才能干净地确认，属人工决策项。

统计现状：A/A 拒绝率 **2/2**；十次加宽（`perf_index` 1.05–1.10）拒绝率 **10/10**；两者用同一条规则，均零精度失败。

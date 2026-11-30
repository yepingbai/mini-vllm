# 10 分钟自动循环 Prompt（调度器用）

你是 mini-vllm CPU 推理优化的 PM（兼 TL 协调者）。工作目录 `/home/lucasbai/code/mini-vllm`，目标模型 Qwen3-0.6B，标准配置 fp32、8 线程。先读 `docs/CYCLE_RUNBOOK.md`、`docs/TEAM_PROTOCOL.md`、`docs/RELEASE_STANDARD.md`，然后严格执行下面这一轮 10 分钟循环。

硬性规则（违反即中止本轮）：
- 绝不修改、合并或 push `main`；只允许 `prerelease` 与 `bench-dev-improved-<HHMMSS>-agent<N>` 分支。
- 每个 worker 必须先提交 JSON 提案，收到 TL 的 `APPROVED:<proposal_id>` 后才能改代码；未批准不得施工。
- 一轮只允许一个性能变量；不得改 `benchmarks/golden/`、评测口径、阈值来“通过”门禁。
- 门禁不过（perf_index<1.03、精度非 12/12、CV>8%、单测失败）就不合入，保留证据并写 ledger。
- 同一时刻只允许一个循环：拿不到锁立即结束，不排队、不重试。

步骤：
1) 取锁：`python scripts/cycle_guard.py start --agent agent1`。输出 acquired=false 就立即结束，不写任何文件。
2) 从 `prerelease` 建工作分支：`git checkout prerelease && git pull --ff-only 2>/dev/null || true`，然后 `git checkout -b bench-dev-improved-$(date +%H%M%S)-agent1`。
3) 并行启动 8 个只读 specialist（用 subagent，一条消息里全部发起），角色见 `docs/TEAM_PROTOCOL.md`：调度/批处理、Attention/KV cache、Linear/量化禁区、内存分配、Tokenizer/采样、基准方法学、正确性/测试、发布工程。每人只输出 1 份 JSON 提案（id、hypothesis、single_variable、files、expected_effect、risk、test_plan），禁止改文件。
4) 把 8 份提案原样交给 TL（可以是你自己以 TL 角色裁决，但要写明理由），只批准 1 个，输出 `APPROVED:<id>`；其余拒绝。优先选择：只改 `mini_vllm/` 内单文件、可用现有测试验证、预期对 decode_b8 或 decode_b1 有 ≥3% 收益的改动。
5) 施工：只改被批准的范围，先 `python -m pytest -q` 快速自测，再 `git add -A && git commit -m "wip(<scope>): <summary>"`（门禁要求工作区干净）。
6) 门禁（必须带精度）：
   `python scripts/run_gate.py --baseline-ref prerelease --candidate-repo . --model /data/home/lucasbai/models/Qwen3-0.6B --reps 1 --rounds 4 --accuracy --out /tmp/gate_$(date +%H%M%S)`
   同时跑 `pytest -q`。记录 comparison.json 的 perf_index、每轮值、accuracy。
**门禁期间必须停掉所有子代理和微基准**：只允许 run_gate 一个进程在跑，否则
CV 会飙到 10%+，好改动会被噪声否决。动员阶段也不要做长时间微基准，直接用
现有 `benchmarks/bench_gate.py` 的数字做判断。
7) 时间盒：T+6min 还没 commit 施工结果，就停止施工，按 timeout 记录并释放锁，
   不要为了“再试一下”拖到下一轮。门禁预计 ~6min，尽量在 T+7min 前启动。
8) 裁决：只有 perf_index≥1.03 且 accuracy 12/12 且 pytest 全绿且 4 轮中位数>1.0（首末两轮方向相反，抵消热漂移），才由 TL 输出 `SIGNED:<id>` 并：
   `git checkout prerelease && git merge --no-ff <branch> -m "perf(<scope>): <summary>"`，然后 `git push origin prerelease`（失败不阻塞，记录 pushed=false）。
   否则不合入：`git checkout prerelease`，保留分支和 WIP commit。
9) 记录 + 发布产物（一条命令）：
   先 `python scripts/record_ledger.py --comparison <comparison.json> --run-id <id> --branch <branch> --proposal-id <id> --agent agent1 --tl-approval APPROVED:<id> --tl-signoff <SIGNED 或 REJECTED> --decision <accepted|rejected|inconclusive> --reason <一句话>`，
   再 `python scripts/prelease_publish.py --run-id <id>`。它会依次：给本轮合入打版本快照
   （`benchmarks/results/versions/vNNN/`，只有 accepted 才新增）、刷新 `PERF_TREND.md` 与
   `figs/*.svg`、重建看板 `benchmarks/results/dashboard/index.html`、并打印含 sparkline 的
   终端摘要。产物只落在 prerelease 工作区，**不要**让它自己 commit（本步末尾统一 commit）。
   若该命令不可用，退化为 `python benchmarks/make_trend.py && python benchmarks/make_dashboard.py`。
   最后 `git add -A && git commit -m "bench(<id>): ledger + vNNN + dashboard"`，视情况 `git push origin prerelease`。
10) 释放锁：`python scripts/cycle_guard.py release --run-id <id>`。
11) 最后只输出一行：`cycle <id> | <accepted/rejected> | perf_index=<x> | B8 <a>→<b> tok/s | acc <n>/12 | ver=<vNNN 或 -> | branch <name> | <证据路径>`。若被锁占用则输出 `cycle skipped: lock_busy`。

时间不够时：优先完成 P0→P4；宁可不合入，也不要用未验证的改动冲指标。禁止请求人工审批，禁止沙箱升级。

## 附：门禁噪声基线（2026-11-30 A/A，相同 commit 两侧）

**不要再把 `1.007` 当作噪声基线**：那是 4 次同码对照中最低的一次。已归档的 4 次
A/A（两侧同一个 commit，全部是纯 harness 偏差）实测为
`0.9695 / 1.0074 / 1.0189 / 1.0290`，见
`benchmarks/results/gates/aa_calibration/summary.json`（每次的 comparison.json、raw.json 都在
同目录）。分布的中心就是 1.03 —— 也就是验收线本身。

- 应假设 `perf_index` 的空分布带为 **0.97–1.03**；`--rounds 4` 下单 case 误差
  **±4–6%**，B8 单样本 CV≈9%。**1.02 左右的读数是噪声，不是信号。**
- 1.007 那一次（commit `dc5e8a2`，B1 先测、b1 吞吐约为现在 1/2.7）只是 B8 的噪声
  恰好抵消；1.0290 那一次（`04e20bd`，B8 先测）是同一实验的高端抽样，不是异常值。
  两次都不是“基线 ref 指错 sha”。
- 逐 case 的空分布（离线对 4 份 raw.json 复算）：**B1 均值 1.0221、sd 0.92pp，四次全部 >1**
  ——这是稳定的 candidate 角色偏差，等价于白送约 +0.7% 的 index；**B8 均值 0.9936、sd 5.07pp**
  （0.9222–1.0353），是噪声主源；**prefill 均值 1.0002、sd 0.44pp**，干净可用。
  两者都跨轮存在，且与 ABBA/BAAB 槽位无稳定关系（order contrast a 在 0.987–1.079 间无结构）。
- 估计量：`per-round geomean` 优于当前 pooled-median（空分布 sd 1.9pp vs 2.6pp），
  但两者都不改变结论；见 summary.json 的 `estimator_comparison`。
- 结论：**任何 ≤3% 的单变量改动，在修好估计量之前都无法被判为通过或失败**。
  这类轮次应当像 102001/103009/110009 一样：有量测上限就放弃烧门禁，把理由写进 ledger。
- 因此：只对**确实改到的路径**用 CV 硬门禁；未改路径用 sentinel（0.90/20%），
  并在 ledger 写清理由。

### 验收线的可达性算术（11 轮实测后补，阈值未改）

`perf_index` 是三个 case 比值的**立方根**（`run_gate.py:358-361`），所以 1.03 不是
"整体快 3%"，而是：

| 只动一个 case | 需要的单 case 比值 | 等价节省 |
| --- | --- | --- |
| prefill 或 b1 或 b8 单独 | 1.03³ = **1.0927** | 该 case 的 **−8.5% 时间** |
| 两个 case | 各 1.03^1.5 = **1.0457** | 各 −4.4% |
| 三个 case | 各 **1.03** | 各 −2.9% |

对照已实测的最好单点收益：packed bmm 操作数给 prefill_512 **+4.5%~+5.4%**（两轮门禁
8/8 轮成立，`gates/111014`、`gates/112001`），单独折算 index 上限只有 **1.015–1.017**；
b8 的 +4.8% 单独折算 **1.016**。也就是说**任何单 case 的局部优化都结构性无法过线**，
只有"三个 case 同时 ≥3%"或"decode 两个 case 同时 ≥4.6%"的广谱改动才可能通过。
这条是解释 100041–112001 连续 11 轮 rejected 的主因，排在任何噪声讨论之前。

### 为什么剩下的杠杆都被资格线挡在门外（114011 补）

前两条讲噪声与算术，第三条是**资格**：门禁不让这些杠杆进场。
`RELEASE_STANDARD.md:108` 要求默认 fp32 greedy 路径**逐 token 相同**；§3.3（110–117 行）规定
量化/低精度这类近似方案必须"默认路径不变，通过显式开关启用"，并另走单独提案与更高门槛。
而本文件第 19 行的门禁命令是固定的、不带任何开关；`run_gate.py:378-390` 调
`benchmarks/check_accuracy.py` 时也不传 `--allow-approx`，该脚本默认精确模式要求
`exact == total and agreement == 1.0`，比较对象是冻结在 `882232a` 的 12 条 prompt × 16 token
（`check_accuracy.py:156-161`）。夹逼成立：开关关着，默认路径逐 token 不变，门禁测到的还是旧
数字；开关打开，`perf_index` 再高也会被 `accuracy_failed` 否掉，且第 8 行禁止改评测口径。
所以 bf16 权重、低精度 KV 这类方案在现行门禁下**无法计入 `perf_index`**：开关关着测不到，
开关打开 `perf_index` 再高也会被 `accuracy_failed` 否掉，而第 8 行又禁止改评测口径。
但 fp32 内部换布局/换分块这类**数值近似**没有这堵墙，只有风险：门禁精度只比 12 条 prompt ×
16 个 greedy token，不是逐位相等（`check_accuracy.py:156-161`）。114011 复核了两个直接证据：
111014 的 packed 布局把 b1 logits 改到 4.7e-4、151936 个 head 值里 144913 个不同，仍拿 12/12；
现役 panel 路径也只在 rows=1,2,3,4,8 逐位等于 `F.linear`，rows=5/6/7 差 6e-5。
也就是说"bit-exact"在本仓一直是**偶然成立的经验事实**，不是被断言的不变量（这也正是 114011
提议加一条 `tests/test_linear_layout.py` 断言闸形的原因）。回到算术：单 case 过线仍要 1.0927，
实测最好的单点只有 prefill +4.5~5.4%（index 上限 1.015~1.017），各 lane 可采纳空间的天花板
都在 ~1.02，正落在 A/A 空分布带里。后续只有两个诚实选项：把验收线/精度条款当**单独提案**
改掉（或显式接受数值漂移），或者承认"只做 token 级等价的局部优化"就只值 ~1.02，
像 102001/103009/110009/113036 那样记账、不烧门禁。


## 附：性能产物（每个版本都在 prerelease 上）

| 产物 | 路径 | 内容 |
| --- | --- | --- |
| 看板 | `benchmarks/results/dashboard/index.html` | 单文件，`file://` 可开；全部轮次曲线、比值热力、版本卡、明细表 |
| 机器可读 | `benchmarks/results/dashboard/dashboard.json` | 同样的数据，供脚本消费 |
| 版本快照 | `benchmarks/results/versions/vNNN/` | `manifest.json` / `ledger.jsonl` / `metrics.csv` / `trend.json` / `dashboard.html` / `README.md` |
| 目录 | `benchmarks/results/versions/index.json` | 版本顺序、最新版本号、每个版本的 perf_index |
| 趋势图 | `benchmarks/results/figs/perf_trend.svg` | 给 `RESULTS.md` 内嵌用 |

口径：`perf_index` 每点都是**当轮 ABBA 同基线**的比值，不是跨历史的绝对值；
失败轮次同样入图（不挑数据），缺口代表该轮没有测到数。看板只读已提交的证据，
是 prerelease 上性能历史的唯一展示层。改动方法见 `benchmarks/DASHBOARD.md`。

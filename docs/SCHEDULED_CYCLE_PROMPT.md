# 10 分钟自动循环 Prompt（调度器用）

你是 mini-vllm CPU 推理优化的 PM（兼 TL 协调者）。工作目录 `/home/lucasbai/code/mini-vllm`，目标模型 Qwen3-0.6B，标准配置 fp32、8 线程。先读 `docs/CYCLE_RUNBOOK.md`、`docs/TEAM_PROTOCOL.md`、`docs/RELEASE_STANDARD.md`，然后严格执行下面这一轮 10 分钟循环。

硬性规则（违反即中止本轮）：
- 绝不修改、合并或 push `main`；只允许 `prerelease` 与 `bench-dev-improved-<HHMMSS>-agent<N>` 分支。
- 每个 worker 必须先提交 JSON 提案，收到 TL 的 `APPROVED:<proposal_id>` 后才能改代码；未批准不得施工。
- 一轮只允许一个性能变量；不得改 `benchmarks/golden/`、评测口径、阈值来“通过”门禁。
- 门禁不过（perf_index<1.03、精度非 12/12、CV>8%、单测失败）就不合入，保留证据并写 ledger。
- 同一时刻只允许一个循环：拿不到锁立即结束，不排队、不重试。

步骤：
1) 取锁：`python scripts/cycle_guard.py start --agent agent1`。`acquired=false` **不等于**本轮结束，先看 `reason`（`CYCLE_RUNBOOK.md:31-42`）：只有 `lock_busy` 输出 `cycle skipped: lock_busy` 后退出、不写任何文件；`prerelease_stale` 按 payload 的 `hint` 对齐本地 `prerelease` 后**重跑一次** `start`（会拿到新的 `run_id`，旧 id 没留下任何产物）；`dirty_worktree` 以及缺分支/耗尽的 id 等环境问题原样报告，不要自己 stash/reset。
2) 工作分支已由上一步建好：`cycle_guard.py start` 从 `prerelease` 切出 `bench-dev-improved-<run_id>-agent1` 并打印在 `branch` 字段里（`scripts/cycle_guard.py:310`）。**不要自己 `git checkout -b`**：手搓的 `$(date +%H%M%S)` 与 guard 的 `run_id` 可能不一致（`prerelease_stale` 重跑会换 id，撞归档还会追加 `-r2`），而台账行、`benchmarks/results/gates/<run_id>/` 和 `.orchestrator/proposals/<run_id>/` 全都按这个 id 命名。只需确认当前分支名等于 start 返回的 `branch`（`git status` 首行会打印）、`HEAD` 等于 `base_sha`。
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
   `git checkout prerelease && git merge --no-ff <branch> -m "perf(<scope>): <summary>"`，然后 `git push origin prerelease`（失败不阻塞：保留本地 commit 与分支，下轮再推；台账没有 `pushed` 字段，要留痕就写进 `notes`，见 `CYCLE_RUNBOOK.md:163`）。
   否则不合入：`git checkout prerelease`，保留分支和 WIP commit。
9) 记录 + 发布产物（一条命令）：
   先 `python scripts/record_ledger.py --comparison <comparison.json> --run-id <id> --branch <branch> --proposal-id <id> --agent agent1 --tl-approval APPROVED:<id> --tl-signoff <SIGNED:<proposal_id> 或 REJECTED> --decision <accepted|rejected|timeout> --reason <一句话>`，
   `timeout` 就是第 7 步时间盒用尽的那种收尾（归档 834 行里 17 行是它）：台账行写 `timeout`、`no_gate.json` 仍写 `rejected`、`failure_reasons` 写 `construction_timeout`，对照表在 `RELEASE_STANDARD.md:361`；只有 accepted 的行才会被冻成版本，而且冻结目标是「最新的、还没 bundle 的 accepted 行」，不是 `--run-id` 指的那一行（`scripts/prelease_publish.py:379`），所以 rejected 轮次跑 publish 也可能顺带补出旧 accepted 轮的 vNNN。`--decision` 的 `choices` 有 5 个（`record_ledger.py:326`），能写的是这三个：`inconclusive` 只为复述旧行保留，`skipped` 在归档里零命中、簿记层没有对应物（`RELEASE_STANDARD.md:369-373`），两者都不要写。
   `inconclusive` **不在**这个集合里：`record_ledger.py:326` 仍然接受这个词，只是为了能复述旧行，新写的行写进产物会直接吃 `B1-verdict`（`scripts/check_evidence.py:279`），写进行里则留下永久的 `A52-ledger-artifact-decision` 警告（`RELEASE_STANDARD.md` §6.1 的那 3 行就是这样留下的）；门禁噪声仍按 `rejected` 记，把噪声写进 `reason`/`failure_reasons`（`TEAM_PROTOCOL.md` §6），
   再 `python scripts/prelease_publish.py --run-id <id>`。它会依次：给本轮合入打版本快照
   （`benchmarks/results/versions/vNNN/`，只有 accepted 才新增）、从 ledger 重建派生登记表
   `benchmarks/results/gate_registry.json` 与 `GATE_REGISTRY.md`、刷新 `PERF_TREND.md` 与
   `figs/*.svg`、重建看板 `benchmarks/results/dashboard/index.html`、动态页
   `dashboard/live.html`（运行时读 `versions/`）与轮次页
   `dashboard/live-cycles.html` 的数据包 `dashboard/live-cycles-data.js`（静态外壳只在改代码时变）
   及 `ledger-index.json` 轻量索引——内嵌/外置的数据都需随本轮刷新、
   并打印含 sparkline 的终端摘要。产物只落在 prerelease 工作区，**不要**让它自己 commit（本步末尾统一 commit）。
   ledger 是只追加的，所以**每轮记账都会让登记表过期**；重建是发布步骤的一部分，不能靠“记得再跑一次”。
   若该命令不可用，退化为 `python scripts/gate_registry.py && python benchmarks/make_trend.py && python benchmarks/make_dashboard.py && python benchmarks/make_live_dashboard.py && python benchmarks/make_live_cycles.py`。
   提交前跑 `python scripts/check_evidence.py`：只读校验本轮证据——必填键、`decision` 与 `passed`、散文里的
   `perf_index`/比值与字段、`test_suite` 计数与 `pytest.json`。非零就先把证据改对再提交，别把自相矛盾的
   记录写进历史（192001 的「14 fewer / 392 per step」与 1.037 比值就是这样混过两轮审计的）。
   最后 `git add -A && git commit -m "bench(<id>): ledger + vNNN + dashboard"`，视情况 `git push origin prerelease`。
10) 释放锁：`python scripts/cycle_guard.py release --run-id <id>`。
11) 最后只输出一行：`cycle <id> | <accepted/rejected> | perf_index=<x> | B8 <a>→<b> tok/s | acc <n>/12 | ver=<vNNN 或 -> | branch <name> | <证据路径>`。若被锁占用则输出 `cycle skipped: lock_busy`。

时间不够时：优先完成 P0→P4；宁可不合入，也不要用未验证的改动冲指标。禁止请求人工审批，禁止沙箱升级。

## 附：门禁噪声基线（2026-11-30 A/A，相同 commit 两侧）

**不要再把 `1.007` 当作噪声基线**：它不是最低的一次（最低是 `0.9695`；`1.0074` 在 8 次里
排第 3）。已归档的 4 次真·同 sha A/A（两侧同一个 commit，全部是纯 harness 偏差）实测为
`0.9695 / 1.0074 / 1.0189 / 1.0290`，见
`benchmarks/results/gates/aa_calibration/summary.json`（每次的 comparison.json、raw.json 都在
同目录）。分布的中心是 **≈1.008**，不是 1.03 —— 1.03 在样本 sd 的 ≈1.26 倍之外。

120804 又补了两次同代码对照（`benchmarks/results/gates/120804/`）：**1.0076**（提交后、干净树，
candidate `a4b89dd` ≠ baseline `07ce192`）与 **1.0146**（提交前、同 sha、脏树）；123839 再补
**1.0037**（测试-only）。样本扩到 8 次：`0.9695 / 1.0037 / 1.0074 / 1.0076 / 1.0129 / 1.0146 /
1.0189 / 1.0290`，均值 **1.0080**、样本 sd **1.75pp**（总体 1.63pp），0/8 达到 1.03 ——
中心贴着 1.008，而不是 1.03。

- 应假设 `perf_index` 的空分布带为 **0.97–1.03**；`--rounds 4` 下单 case 误差
  **±4–6%**，B8 单样本 CV≈9%。**1.02 左右的读数是噪声，不是信号。**
- 1.007 那一次（commit `dc5e8a2`，B1 先测、b1 吞吐约为现在 1/2.7）只是 B8 的噪声
  恰好抵消；1.0290 那一次（`04e20bd`，B8 先测）是同一实验的高端抽样，不是异常值。
  两次都不是“基线 ref 指错 sha”。
- 逐 case 的空分布（离线对 4 份 raw.json 复算）：**B1 均值 1.0221、sd 0.92pp，四次全部 >1**
  ——这是稳定的 candidate 角色偏差，等价于白送约 +0.7% 的 index；**B8 均值 0.9936、sd 5.07pp**
  （0.9222–1.0353），是噪声主源；**prefill 均值 1.0002、sd 0.44pp**，干净可用。
  两者都跨轮存在，且与 ABBA/BAAB 槽位无稳定关系（order contrast a 在 0.987–1.022 间无结构）。
- 估计量：`per-round geomean` 优于当前 pooled-median（空分布 sd 1.9pp vs 2.6pp），
  但两者都不改变结论；见 summary.json 的 `estimator_comparison`。
- 结论：**任何 ≤3% 的单变量改动，在修好估计量之前都判不准**：真值 +3% 只有 ~0.59 通过率、零改动有 ~0.185 通过率（见下文），所以是"判不准"，不是"无法判"。
  这类轮次应当像 102001/103009/110009 一样：有量测上限就放弃烧门禁，把理由写进 ledger。
- 因此：只对**确实改到的路径**用 CV 硬门禁；未改路径用 sentinel（0.90/20%），
  并在 ledger 写清理由。

### 验收线的可达性算术（11 轮实测后补，阈值未改）

`perf_index` 是三个 case 比值的**立方根**（`scripts/run_gate.py:418` 的 `perf_index = (r_b1 * r_b8 * r_pre) ** (1.0 / 3.0)`；逐轮同式在 `:701`），所以 1.03 不是
"整体快 3%"，而是：

| 只动一个 case | 需要的单 case 比值 | 等价节省 |
| --- | --- | --- |
| prefill 或 b1 或 b8 单独 | 1.03³ = **1.0927** | 该 case 的 **−8.5% 时间** |
| 两个 case | 各 1.03^1.5 = **1.0453** | 各 −4.34% |
| 三个 case | 各 **1.03** | 各 −2.9% |

对照已实测的单点收益（按 index 排序，全部 < 1.03）：

| 实测单点 | 该 case 比值 | 折算 index | 出处 |
| --- | --- | --- | --- |
| b8 KV/attention 密排镜像（**133419 已 in-situ 实测**） | b8 1.0901 | **1.0278**（3 case 折算） | `gates/133419`（mirror-ab 同进程逐步交错 A/B，n=28；step-clock 分解） |
| 删掉 b8 attention+KV **全部**（删除上限，不可实现） | — | 1.052 | `gates/133419`：gather 12.83 + store 5.33 = 18.17 ms / 128.2 ms step |
| THP 权重+KV（已烧，不可再提） | — | 1.0240 | `ledger/074008` |
| LM head rows==1 换 8/16 panel（bit-exact） | b1 +2.5~4.3% | 1.0085–1.0147 | 115006、122800；130009 真交错 B/A 1.1963（125347 分块微基准作废，见 CLOSED_DOORS 作废登记） |
| packed bmm 操作数（prefill） | +4.5~5.4% | 1.015–1.017 | `gates/111014`、`112001` |

**这一行曾经是错的，且错在算术上（133419 更正）**：旧表写"删掉 b8 attention+KV 全部 = 1.0397"，
并据此断言"专心优化 b8 的 KV/attention **结构上永远过不了线**"。但 `1.0397 > 1.03`，用它当
"过不了线"的论据是非序列推论；而且那个 12.2 ms 是 588 MB/step ÷ ≈48 GB/s 的**带宽投影**，
不是实测块（同 run 同形状的块是 23.07 ms：gather 12.83 + store 5.33 + SDPA 5.11）。所以这条
路线**必须真进去量**。133419 量了：门禁配置的真引擎，同进程逐步交错 A/B（n=28 对），
b8 成对比值 1.0901，但 b1 无收益（`_cache_view` 1680/1680 命中、0 gather）、镜像填充还让
prefill TTFT 涨 0.4–0.7%，3 case 立方根**只有 1.0278**。门由**测量**关闭，不再由拼接关闭；
详见 `CLOSED_DOORS.md` #1 与作废登记 DD1-E1。

真话是：**已实测的任何单 case 局部优化都过不了线**（单 case 需 1.0927，即该 case −8.5% 时间；最好的 b8 镜像是 1.0901，折算 1.0278）。
注意这不等于"结构性不可能"：把 b8 的 attention+KV 18.17 ms **全删**折算 index 是 1.052 > 1.03（上表），算术上单 case 可以过线，只是不可实现。
只有"三个 case 同时 ≥2.9%"或"decode 两个 case 同时 ≥4.34%"的广谱改动才可能通过（1.03 与 1.03^1.5，见上表；≥3%/≥4.5% 会高估所需幅度）。
这条是解释 081008（最后一次 accepted）之后连续 rejected 的主因，排在任何噪声讨论之前。

### 为什么剩下的杠杆都被资格线挡在门外（114011 补）

前两条讲噪声与算术，第三条是**资格**：门禁不让这些杠杆进场。
`RELEASE_STANDARD.md:108` 要求默认 fp32 greedy 路径**逐 token 相同**；§3.3（110–117 行）规定
量化/低精度这类近似方案必须"默认路径不变，通过显式开关启用"，并另走单独提案与更高门槛。
而本文件第 19 行的门禁命令是固定的、不带任何开关；`scripts/run_gate.py:760-768` 调
`benchmarks/check_accuracy.py` 时也不传 `--allow-approx`，该脚本默认精确模式要求
`exact == total and agreement == 1.0`，比较对象是冻结在 `882232a` 的 12 条 prompt × 16 token
（`check_accuracy.py:156-161`）。夹逼成立：开关关着，默认路径逐 token 不变，门禁测到的还是旧
数字；开关打开，`perf_index` 再高也会被 `accuracy_failed` 否掉，且第 8 行禁止改评测口径。
所以 bf16 权重、低精度 KV 这类方案在现行门禁下**无法计入 `perf_index`**。

但 fp32 内部换布局/换分块**不等于免票**：`RELEASE_STANDARD.md:108` 的"默认 fp32 greedy 路径
逐 token 相同"同样管它们，区别只在**可测性**——门禁只比 12 条 prompt × 16 个 greedy token
（`benchmarks/golden/golden.json` 的 `generation.git_commit=882232a`，逐条读在
`check_accuracy.py:122-138`，判定在 `:156-161`），**不是逐位相等**，所以**小于一次 argmax
翻转的漂移测不到**。测不到 ≠ 获准：这类改动不能事前宣称合规，也不能算 §3.3 的"已批准近似"
（§3.3 要显式开关 + 98%/10-of-12，且只管非默认路径），只能作为**风险登记 + 事后由 12/12 兜底**。
114011 的两个直接证据（原始记录 `.orchestrator/tl/114011.json`）：111014 的 packed 布局把 b1
logits 改到 4.73e-4（151936 个 head 值里 144913 个不同），仍拿 12/12；现役 panel 路径
（`linear.py:58`，覆盖 rows 1–8）只在 rows=1,2,3,4,8 逐位等于**同 M** 的 `F.linear`，
rows=5/6/7 差 6.1e-5，而 `F.linear` 自身也随 M 变（同一行在 M=1 与 M=8 相差 5.7e-5），
所以只有**同 M 的 fast-vs-slow 比较**才是有意义的等式检验。115006 已把这件事变成断言：
`tests/test_linear_layout.py`（14 条，1.7 s；115006 时点整套 256 passed / 5.3 s，174002 时点整套 445 条）钉住五种真实权重形状在
rows=1/8 的 `torch.equal`、rows=5/6/7 的 1e-3 上界（最小 golden top1−top2 margin 4.38e-3，
margin/2 = 2.19e-3 之下不可能翻 token）、rows=512 的直落路径，以及强制的 4-panel 分支
（monkeypatch `_LARGE_WEIGHT_ELEMS`，不分配 64M 元素张量）；变异测试（打乱 panel 列序 /
跳过 panel 分支）各挂 10 条，不会靠"静默直落"混过去。

回到算术：单 case 过线仍要 1.0927，各 lane 可采纳空间的天花板都在 ~1.02–1.04。115006 把三条
上限钉死：head 在 rows==1 的 shipped 4 panel 只有 52.4–53.5 GB/s，换 8/16 panel 到 63.5–65.0 GB/s
（同进程只读复扫同一 0.6223 GB 是 67.5 GB/s ⇒ panel 路径已 ~97–100% 读墙），8/16/32 是平台、
64/128 失去 bit-exact；2.0–3.42 ms 按产生 3.42 ms 那次同 run 的 79.74 ms step 归一，只值
b1 +2.5~4.3%、index 1.0085–1.0147（把 115006 的 3.42 ms 除以更快的 63.4455 ms step 会虚高到
1.019，属跨负载拼接，作废；见 `docs/CLOSED_DOORS.md` #5）。130009 记录的真交错 A/B（每对交替、8 次/臂）
复现了同向：B/A=1.1963，4p/8p 最小值 11.275/9.231 ms（bit-exact；另一个 loadavg 点，只比值可比）；
125347 的 4<8 微基准是 4→8→16 连续分块、臂内漂移 +12.5%，已作废（见 #5 作废登记）；
body 在 rows==1 已是 8 panel = 8 线程饱和，
换 16/24/32 panel 的差值低于可分辨下限（原“0.11 ms”由作废的 0.311 ms/层 推得，见 #6）；b8 linear 的 33–35 GB/s 是 M=8 sgemm 的效率（同一份代码 rows=1 达
0.82–0.89 流墙、rows=8 只有 0.50–0.57），换 panel / oneDNN / 转置全在 ±3% 噪声内。
后续只有两个诚实选项：把验收线/精度条款当**单独提案**改掉（或显式接受数值漂移），
或者承认"只做 token 级等价的局部优化"就只值 ~1.02，像 102001/103009/110009/113036 那样
记账、不烧门禁。

### 门禁自身的缺陷（115006 复核；第一条已于 120804 修复，第二条仍未修）

- ~~**非有限值不会失败**~~ **已修（120804，commit a4b89dd）**：`collect()` 现在只收有限正值样本，
  非有限/非正样本由 `sample_failure_reasons()` 逐条写进 `failure_reasons`
  （`unusable_sample:<case>.<side>.<field>_<i>=<v>`；G4 由 `scripts/record_ledger.py` 的
  `reproducibility()` 按结构判定：`no_gate` 记 `null`，缺 `metrics` 的 `gate_comparison`、
  CV 违约、样本不可用、CV 字段缺失/非有限记 `false`，措辞不再影响 G4），
  非有限 `perf_index` 本身直接判失败。对全有限输入判决逐字节不变（10 份归档 gate、
  12 万随机场景、8 个参数化用例）；`tests/test_gate_finite_guard.py` 18 条，在未修的 HEAD 上 18/18 失败。
  原缺陷记录（原文引的是当时的行号，那个文件此后增长过，下面按**构件**重述并给当前锚点）：
  `run_gate.py` 的 `median()` 当时只滤 `is not None`，NaN/Inf 会进 `statistics.median`——现在是 `:279-281` 的
  `clean = [v for v in values if finite(v)]`；而当时的 case 比值与 bar 比较对 NaN 恒为 False——现在是 `decide()`
  里的 `perf_index < args.min_perf_index`（`:421`）与 `median(values) <= 1.0`（`:446`），两者都已 finite-safe，
  非有限 `perf_index` 在 `:419-420` 直接记 `perf_index_not_finite`。所以修前是 `perf_index=NaN`/`+Inf` 时
  `failure_reasons=[]` 且 `passed=True`；而 `benchmarks/bench_gate.py:125-126`、`:129-131` 的 `median()`/`cv()`
  一直丢掉非有限值，两层不一致——这才是要修的那处。
- **估计量占噪声地板 27%**：同一批 A/A 数据上，pooled-sample 估计量 sd 2.60pp，改成**同轮
  配对比值**后 1.90pp，零额外耗时；且现在约 25% 的空门禁被 CV 守卫误杀（两边同一份代码，
  b8 池化 CV 8.62%/8.99% > 0.08）。按当前估计量，真值 +3% 的改动通过率只有 ~0.59，
  零改动通过率 ~0.185。这属于改评测口径，同样必须单独提案 + 重测 A/A 包络。


## 附：性能产物（每个版本都在 prerelease 上）

| 产物 | 路径 | 内容 |
| --- | --- | --- |
| 看板 | `benchmarks/results/dashboard/index.html` | 单文件，`file://` 可开；全部轮次曲线、比值热力、版本卡、明细表 |
| 动态页 | `benchmarks/results/dashboard/live.html` | 打开时 fetch `versions/`，30s 轮询，新版本免重建；`file://` 下回退内嵌 seed |
| 轮次页 | `benchmarks/results/dashboard/live-cycles.html` | 静态外壳，无数据；`file://` 双击可用，刷新重读同目录数据包 |
| 轮次数据 | `benchmarks/results/dashboard/live-cycles-data.js` | `window.__CYCLES__`，由 `ledger/` 生成；含否决/未测轮次与缺口 |
| 轮次索引 | `benchmarks/results/dashboard/ledger-index.json` | http 模式的首选数据源，只含 `run_id` 列表 + 门禁 |
| 机器可读 | `benchmarks/results/dashboard/dashboard.json` | 同样的数据，供脚本消费 |
| 版本快照 | `benchmarks/results/versions/vNNN/` | `manifest.json` / `ledger.jsonl` / `metrics.csv` / `trend.json` / `dashboard.html` / `README.md` |
| 目录 | `benchmarks/results/versions/index.json` | 版本顺序、最新版本号、每个版本的 perf_index |
| 趋势图 | `benchmarks/results/figs/perf_trend.svg` | 给 `RESULTS.md` 内嵌用 |

口径：`perf_index` 每点都是**当轮 ABBA 同基线**的比值，不是跨历史的绝对值；
失败轮次同样入图（不挑数据），缺口代表该轮没有测到数。看板只读已提交的证据，
是 prerelease 上性能历史的唯一展示层。改动方法见 `benchmarks/DASHBOARD.md`。

# mini-vllm 上线标准（CI / 测试 / 性能回顾 / 精度回顾）

> 状态：v1.0（2026-11-30）
> 这是**门禁**，不是建议。任何一项不满足，就不能合入 `prerelease`，
> 更不能进入 `main`。

---

## 0. 两条轨道

| 轨道 | 目标分支 | 谁可以触发 | 目的 |
| --- | --- | --- | --- |
| **优化轨道** | `bench-dev-*` → `prerelease` | 10 分钟自动化 + TL | 小步、可回滚的性能改进 |
| **发布轨道** | `prerelease` → `main` | 人工 release PR | 稳定版本，审慎发版 |

自动化**永远不能**直接写 `main`。`main` 的合并必须由人发起、人审批。

---

## 1. 门禁总表

| Gate | 名称 | 通过条件 | 证据 |
| --- | --- | --- | --- |
| G0 | Scope | 有 TL `APPROVED`，diff 在批准范围内 | 提案 + TL 回执 |
| G1 | Unit/CI | `pytest -q` 全绿；GitHub CI 绿 | CI 日志 |
| G2 | Accuracy | golden 12/12 exact；无 NaN；默认 fp32 greedy 不变 | `accuracy.json` |
| G3 | Performance | 同轮成对 `perf_index ≥ 1.03`；B1/B8 ≥0.98×；prefill ≤1.0526×（`1/0.95`） | `comparison.json` |
| G4 | Reproducibility | 同模型哈希/线程/负载；CV ≤8%；无并发压测 | `gate_*.json` + env |
| G5 | Review | TL `SIGNED:<proposal_id>`；diff 已看；回滚方案明确 | review 记录 |
| G6 | Merge hygiene | 线性历史；未改 golden/阈值；分支已 push | git 记录 |
| G7 | Release | 连续 3 accepted + 全量 core + 24h soak + 人工审批 | release checklist |

G0–G6 是**合入 prerelease** 的门禁。G7 是**发布到 main** 的门禁。

---

## 2. G1：单测与 CI

### 2.1 必跑

```bash
cd /home/lucasbai/code/mini-vllm
pytest -q
```

要求：

- 0 failed；skip 必须有原因且不影响核心路径；
- 新增/修改行为必须有对应测试；
- 不允许通过 `xfail`、放宽断言、删测试来“变绿”；
- 覆盖率不强制百分比，但改动路径必须被至少一个测试触达。

### 2.2 云端 CI（GitHub Actions）

`.github/workflows/ci.yml` 在以下场景触发：

- PR 到 `main` 或 `prerelease`；
- push 到 `main`、`prerelease`、`bench-dev-*`；
- 手动 `workflow_dispatch`。

云端 CI 跑：Python 3.10/3.11/3.12 单测 + tiny model 的 CLI/harness 冒烟。
**云端 CI 不跑真实 0.6B 性能**（没有固定硬件，数字不可比）。

### 2.3 本机性能 CI

真实 0.6B 性能门禁只在 benchmark 主机上跑：

```bash
scripts/ci_local.sh --baseline-ref prerelease
```

它依次执行：单测 → ABBA 成对性能 → golden 精度 → 生成 comparison/ledger/trend。
任何一步非 0 退出即失败。

> 需要自托管 runner 时，使用 `.github/workflows/perf-gate.yml`（label:
> `mini-vllm-perf`）。没有注册 runner 时该 workflow 不会自动跑，这是刻意设计：
> 不允许用共享 GitHub runner 的数字冒充本机性能。

---

## 3. G2：精度回顾（Accuracy Review）

### 3.1 冻结数据

- 文件：`benchmarks/golden/golden.json`
- 内容：12 条固定 prompt（中/英/代码/数学/长上下文边界），每条 greedy 生成
  16 tokens 的参考 token ids；
- 元数据：模型 `model.safetensors` 的 SHA-256、tokenizer 版本、生成时的
  `prerelease` commit、prompt 集 SHA-256；
- **golden 是 TL 保护区**：干活 agent 不能改。确需扩充，走单独提案。

### 3.2 通过标准

```bash
python benchmarks/check_accuracy.py \
  --repo . \
  --golden benchmarks/golden/golden.json \
  --out /tmp/accuracy.json
```

| 指标 | 阈值 |
| --- | --- |
| `exact_match` | **12/12 = 100%** |
| `token_agreement` | **100%** |
| `nan_or_inf` | 0（120804 起由门禁强制：非有限/非正样本逐条写进 `failure_reasons`，非有限 `perf_index` 直接失败） |
| 两次运行一致性 | 完全一致 |

默认 fp32 greedy 路径必须逐 token 相同。**不接受**“文本看起来一样”代替 token 一致。

证书是**批次形状矩阵**，不是 12 次 batch-1 调用：12 条冻结 prompt 一次 batch-12 调用（顺带覆盖 gate
从不进入的 ragged/掩码分支）、三个 batch-1 锚点（保住 batch-1 `_cache_view` 分支，且锚点与 batch-12
行互相校验）、`decode_b8` 的 8 条 prompt 各一次 batch-1 参考、以及同样 8 条的一次 batch-8 调用逐 lane
比对——batch 8 是本 checkpoint 唯一 mirror-live 的解码宽度（8 == `mirror_seqs`，128+16 ≤ stride 160）。
镜像腿自带 `_mirror_step` 见证并 fail-closed：计划没被提交（`mirror_not_planned`）、行数不够、
窗口不够都算**证书失败**，不是跳过。

### 3.3 近似数值方案（量化/低精度 KV 等）

必须单独提案，且满足更高门槛：

- `token_agreement ≥ 98%`，`exact_match ≥ 10/12`；
- 额外任务级评测（至少 50 条 prompt 的 exact/ROUGE/人工抽查）；
- 默认路径不变，通过显式开关启用；
- 不满足则只能留在实验分支，不得合入 prerelease。

---

## 4. G3：性能回顾（Performance Review）

### 4.1 固定基准

| 项 | 值 |
| --- | --- |
| 模型 | `/data/home/lucasbai/models/Qwen3-0.6B`（SHA-256 记录在 gate JSON） |
| dtype | float32 |
| 线程 | `torch=8`，`OMP=8`，`MKL=8`，`interop=1` |
| KV | `block_size=32`，`num_kvcache_blocks=256`，`max_model_len=2048`（容量下限 `ceil(2048/32)=64` 块，故 256 合法；若把 `max_model_len` 抬到模型自身上限 40960 则需 1280 块，配置阶段即报错） |
| 场景 | `decode_b1`（128→16）、`decode_b8`（8×128→16）、`prefill_512`（512→1） |
| 采样 | greedy，`ignore_eos=True`，seed=0 |
| 预热 | 引擎启动时 `warm()` 对三个 case 各跑一次 `generate(max_tokens=8)` 后丢弃；每个 pass 每侧另跑 1 次 `--burn-in`（默认 1）整轮预热再丢弃 |
| 重复 | 每 variant 4 个 round × 每轮每侧 2 个样本（case 级 ABBA/BAAB 交替，共 8 个样本；每 pass 每侧 1 个常驻热引擎进程）；取中位数 |
| 噪声 | 每指标 CV ≤8%；超标时 `run_gate.py` **不会自动重测**，单次违规即 `passed=false` 退出（`run_gate.py:372-388`：`:373` 取上限、`:381` 的两个 key、`:387` 追加 `failure_reason`；`:184-214` 是残留 marker 的清理逻辑 `_clear_in_flight`，不是 CV 判定）。重测由人手工发起并把两次 comparison 都留档，再由 `record_ledger.py --decision inconclusive` 人工定性——代码里没有 `inconclusive` 状态机 |

同一个循环里还有一条**样本数地板**，文档此前只写了 CV：每个 case 每侧至少要 `--min-samples`
（默认 2，`scripts/run_gate.py:123`）个配对样本，少于它就直接进 `failure_reasons`，写的是
`<case>.<side>.insufficient_samples=<n><2`（`run_gate.py:373-379`），不是先拿 1 个样本算个 CV 再说。
`--sentinel-cases` 里的 case 免这条（`:374` 的 `exempt`），但它在 `perf_index` 里照算。按 4.1 的固定基准
（`--reps 1 --rounds 4`，每轮每侧 2 个样本＝每侧 8 个），地板 2 意味着要丢掉大半个 case 的样本
（引擎退出、case 超时）才会触发——真触发时失败原因是这一条，而不是 CV。

这条地板在命令行和两个测试里带一个规则编号 `G4-FLOOR-1`（`scripts/run_gate.py:125` 的
`--min-samples` help、`tests/test_gate_min_samples.py:1`、`tests/test_gate_finite_guard.py:51`），但
**没有任何产物会写出这个编号**：门禁进 `failure_reasons` 的字面量是
`<case>.<side>.insufficient_samples=<n><2`（`:373-379`），按 `benchmarks/results/gates/*/comparison.json`
的 `failure_reasons` 逐条数，带 `G4-FLOOR` 的是 **0** 条。所以它是个规则名，不是失败原因——要查
“这一轮是不是撞了样本地板”就 grep `insufficient_samples`，不要 grep `G4-FLOOR-1`；后者只出现在散文里
（`no_gate.json` 的 `note`、生成的看板与趋势页），和这条规则是否触发没有关系。同族的 `G4-E1` 反而有定义
（`CLOSED_DOORS.md:49` 把它登记为作废编号，`gate_registry.py:274` 会把它印进登记表），所以两个 `G4-`
前缀的编号在使用上并不对等：一个是门禁 help 里的规则名，一个是登记表里的作废标记。

### 4.2 成对比较（关键）

不允许拿“今天的 candidate”对比“昨天 RESULTS.md 里的 baseline”。每轮必须：

1. 从 `prerelease` 的**同一 base commit** 建 baseline worktree；
2. baseline / candidate 各起一个**常驻热引擎**（模型只加载一次），在同一进程
   环境、同一模型、同一线程下，按 **case 级 A B B A × 4 个 round** 交替测量，并分两段以相反的进程启动顺序
   各跑一半，抵消“后启动的引擎略快”的顺序偏差；
   每个 case 每轮每侧采 2 个样本，避免进程启动和 page-cache 抖动；
3. 用同轮全部样本的中位数计算比值，并单独检查每个 round 的几何均值；
4. 前缀缓存必须关闭（`--no-prefix-cache`），保证重复 case 相互独立；
5. 每个 round 内固定按 **B8 → B1 → prefill512** 顺序测，case 之间空闲 2s。
   M=1 提速后 B1 会显著加热 CPU，若先测 B1 会把热量算到 B8 头上（实测可
   造成 ~6% 的假回归）；B8 先测后 A/A 均值回到 1.000；
6. 两个 pass 以相反的进程启动顺序各跑一半，抵消“后启动引擎略快”的顺序偏差。

A/A 校准（2026-11-30）：8 次对照如下，每次都是同一 model sha `f47f71177f32`，每行给出唯一
路径以便复核（`gates/` 指 `benchmarks/results/gates/`）：

| perf_index | 路径 | 性质 |
| --- | --- | --- |
| 0.9695 | `gates/aa_calibration/gate_aa/comparison.json` | 同 sha，rounds=3 |
| 1.0037 | `gates/123839/comparison.json` | 测试-only |
| 1.0074 | `gates/aa_calibration/gate_aa4/comparison.json` | 同 sha |
| 1.0076 | `gates/120804/comparison.json` | candidate `a4b89dd` ≠ baseline `07ce192`，干净树 |
| 1.0129 | `gates/122800/comparison.json` | 同 sha |
| 1.0146 | `gates/120804/comparison_precommit_dirty.json` | 提交前、同 sha、脏树（**不在** `gates/120804/comparison.json` 里） |
| 1.0189 | `gates/aa_calibration/gate_aa3/comparison.json` | 同 sha，rounds=2 |
| 1.0290 | `gates/105009/comparison.json`（`aa_calibration/gate_aa105009/comparison.json` 是逐字节副本，md5 `c07b9a8…`，`run_id=aa-105009`，不是第 9 次） | 同 sha |

8 次均值 **1.00795**、样本 sd **1.75pp**（`0.017459`；总体 sd `0.016332` = 1.63pp），0/8 达到
1.03；即空分布带 **0.97–1.03**，中心 **≈1.008**，1.03 在样本 sd 的 **≈1.26 倍**之外
（`(1.03-1.00795)/0.017459 = 1.263`）。注意这 8 次并不全是 `--rounds 4`：`gate_aa` 是 rounds=3、
`gate_aa3` 是 rounds=2，其余 6 次才是 rounds=4，所以下面的 ±4–6% 只在 rounds=4 子集（n=6）上
成立，不得从全池（n=8，混协议）外推（B8 单样本 CV≈9%）。因此 B8 的单点差异 <5% 不足以判定
回归，**1.02 量级的 `perf_index` 属于噪声**；只有代码路径确实被改动时才把 B8 的 CV 作为硬失败
条件。
旧的单值 `1.007` 不可当作常量引用：它不是最低的一次（最低是 `0.9695`，commit `b2533b00`），
只是这 8 次里排第 3 的一根中位数。

```bash
python scripts/run_gate.py \
  --baseline-ref prerelease \
  --candidate-repo . \
  --model /data/home/lucasbai/models/Qwen3-0.6B \
  --reps 1 --rounds 4 \
  --out /tmp/gate
```

**A/A 只说「没改时别乱判」，不说「改了能不能认出来」（非规范性，`065005`）**：上面 8 次 A/A 给的是
*空分布*（第一次类错误）；门禁还有*功效*问题（第二次类错误）。用三次 `--rounds 4` A/A 空跑
（`035008`/`113627`/`122003`）**各自的逐轮 perf_index** 反推逐轮噪声：log-sd 2.49%/2.32%/2.66%，
pooled **2.59%/轮**；再按本表实际生效的判决规则（4 轮 `median>1.0` 且 `perf_index ≥ 1.03`，含
case floor 与 CV）做 20 万抽蒙特卡洛：

| 真实效应 | P(pass)，4 轮 | P(pass)，8 轮 |
| --- | --- | --- |
| 1.000（A/A） | 0.019 | 0.003 |
| 1.010 | 0.083 | 0.033 |
| 1.020 | 0.244 | 0.179 |
| **1.030（= 阈值）** | **0.501** | 0.498 |
| 1.040 | 0.754 | 0.818 |
| 1.050 | 0.913 | 0.965 |
| 1.060 | 0.978 | 0.997 |

80% 功效的**最小可测效应 MDE = 1.0423（4 轮）/ 1.0393（8 轮）**。即：真实效应正好等于阈值时也只有
一半概率被认证，而本项目到目前为止所有 case 的实测杠杆天花板都在 **1.003–1.028**（CLOSED_DOORS
#1/#5/#12/#15 与本轮 b8/prefill 复核），全部落在 MDE 之下。由此可得两条纪律：**(a)** 不要把
1.01–1.02 的读数当作「接近达标」，它是仪器的盲区；**(b)** 想真正提高分辨率只能改仪器（加采样/改估计量/
改判决规则），这属于改评测口径，需单独提案，**不得在单 case 施工轮里顺手改**。证据
`benchmarks/results/gates/065005/gate_resolution.json`（脚本同目录 `gate_resolution.py`，可复算）。该文件另有
两处稳健性检查：逐轮噪声模型反推的 4 轮 sd（1.31pp）与 8 次 A/A 实测 sd（1.74pp，n=8）在抽样误差内一致；
把轮噪声换成同方差 Student-t(3) 重尾后 P(pass\|1.03) 仍是 0.5012、MDE 1.0382（高斯 1.0422）⇒ 结论不由
分布形状决定，而由 **2.6%/轮 这个尺度**决定。

### 4.3 sentinel case（仅限可证明未改动的路径）

如果 diff 可证明只影响某一条路径（例如只改 `x.size(0)==1` 的分支），可把另一
case 声明为 sentinel：

```bash
--sentinel-cases decode_b8 --sentinel-min-ratio 0.90 --sentinel-max-cv 0.20
```

sentinel case 仍计入 `perf_index`，仍记录比值与 CV，但回归带放宽到 0.90、CV
只有超过 20% 才硬失败。**必须在 ledger 的 notes 里写明“为什么该路径未被改动”**，
TL 复核 diff 后才允许使用；不得用它掩盖真实回归。

### 4.4 指标与阈值

设 `T_b1`、`T_b8` 为 **decode 窗口**输出 tok/s（剔除 TTFT；否则 prefill 波动会
污染 decode 结论），`P_512` 为 prefill 512 的 TTFT（ms，越低越好）：

```
perf_index = ( (T_b1_cand/T_b1_base) *
               (T_b8_cand/T_b8_base) *
               (P_512_base/P_512_cand) ) ** (1/3)
```

| 条件 | 阈值 |
| --- | --- |
| `perf_index` | **≥ 1.03** |
| `T_b1` 比值 | ≥ 0.98 |
| `T_b8` 比值 | ≥ 0.98 |
| `P_512` 比值（base/cand） | ≥ 0.95（即 candidate 不慢于 **105.26%**；`1/0.95`，不是 105%） |
| CV（每个指标） | ≤ 0.08 |
| 每个 round 的几何均值 | 规范要求**全部** > 1.0（不允许靠单个 round 的抖动过关）；**门禁实现目前只查 `median(round perf_index) > 1.0`**（`scripts/run_gate.py:434-448`，判定在 `:446`），即默认 `--rounds 4` 时最多容忍 2 个低于 1.0 的 round（中位取中间两值均值），`--rounds 3` 时只容忍 1 个；传 `--no-consistency`（`run_gate.py:128,434`）则整条检查被跳过。这条 doc/code 差异是已知且登记在案的（`docs/CLOSED_DOORS.md` §已登记…），把实现收紧到“全部”属于改门禁语义，需单独提案；引用 P(pass\|no change) 时必须说明按哪条算 |
| 失败/超时/OOM | 0 |

`perf_index` 这一行还有第三种失败形态，字符串文档里同样没有：三个 case 比值只要有一个是空值，
`perf_index` 就保持 `null` 并追加一个**不带 case 名**的 `missing_metric`（`scripts/run_gate.py:423-424`，
判据是 `if r_b1 and r_b8 and r_pre`，所以比值恰好 0.0 也会落到这里）。要定位是谁缺，看同一次
`comparison.json` 的 `decode_b1.ratio_tok_s` / `decode_b8.ratio_tok_s` /
`prefill_512.ratio_ttft_base_over_candidate` 哪个是 `null`，以及精确版的兄弟理由
`primary_metric_missing:<case>.<side>.decode_tok_s`（`:400-401`，这条带 case 与 side）。
`missing_metric` 的轮没有中位数可查，所以 §4.2 的轮次一致性对它无从谈起。

上表那行只看 `median`，但 `decide()` 还会因为**轮次残缺**整轮失败，两个理由字符串文档里都没有：
`consistency_not_enforced:rounds=N<2`——`--rounds 1` 又没传 `--no-consistency` 时直接进 `failure_reasons`
（`scripts/run_gate.py:429-434`，`MIN_ROUNDS_FOR_CONSISTENCY = 2` 在 `:48`）；`rounds_incomplete:<n>/<rounds>`
——某一轮只要缺一个 case 的比值，这一轮就没有 `perf_index`，`values` 比 `--rounds` 短，于是**直接失败**，
而不是“少一轮就少算一轮”（`:436-443`，代码注释写明 missing rounds fail closed）。`--no-consistency` 是这两条
唯一的出口，它会把 `config.consistency.enabled` 记成 `false`，所以产物自己就能说明这条检查没生效。

`--accuracy` 这条支路有两个失败词，文档此前只认得 `accuracy_failed`（`SCHEDULED_CYCLE_PROMPT.md:125`）：
`accuracy_failed` 是 `benchmarks/check_accuracy.py` 退出码非 0（`scripts/run_gate.py:772-773`，12/12 与
`token_agreement` 不达标都在里面——脚本自己到 `check_accuracy.py:191` 才 `SystemExit(1)`，而 `:183-185`
早就把 payload 写进 `--out`）；`accuracy_missing` 是**退出码 0 但 `--out` 上没有文件**（`:774-775`）。
后一种不是“精度没测出来”的实验结果，而是竞态的保护：既然 `:185` 先写盘、`:191` 才判失败，rc=0 时文件
必然写过，能丢只剩一个原因——同一个 `--out` 目录被别的进程清掉。门禁自己在 `:757` 就会 `unlink` 这个
`accuracy.json`（`:752-756` 的注释写明：复用 `--out` 目录时上一轮的 `passed: true` 会变成这一轮从未
跑过的绿灯），于是两个共用 `--out` 的门禁可以在“A 已写完、A 还没检查”的窗口里互删，谁先看谁拿
`accuracy_missing`。所以每轮必须给自己独占的 `--out`（`SCHEDULED_CYCLE_PROMPT.md:19` 的
`/tmp/gate_$(date +%H%M%S)` 就是干这个的），这也是 `accuracy_missing` 只能靠“别共用目录”避免、不能靠
重测去修的原因。

还有一个读产物的坑：门禁**不读**精度数字。它只在 `:770-771` 把 `accuracy.json` 原样绑进
`comparison.accuracy`，判 `passed` 用的是 check_accuracy.py 的退出码和 `failure_reasons`；`accuracy`
这个 key 在 `:645` 先被初始化为 `null`，所以不传 `--accuracy`、`accuracy_failed`、`accuracy_missing`
三种情况在产物上长得一样（都是 `null`），差别只在 `failure_reasons` 里有没有那两个词。按
`benchmarks/results/gates/*/comparison.json` 的 `accuracy` 是否为 `null` 直接计数（本轮数到 69 份里
2 份为 `null`）就能看出：`passed: true` 加 `accuracy: null` 的组合意味着**这一轮根本没验 G2**，
看精度必须确认 `accuracy.total == 12`（§3.2），而不是看绿灯。

**验收函数必须随测量一起落盘**（144001 起）：`comparison.json` 的 `config` 会原样记录上表所有阈值（`min_perf_index`、`max_cv`、`sentinel_min_ratio`、`sentinel_max_cv`、`floors`、`consistency{enabled,rule,threshold}`、`burn_in`、`cooldown`、`golden`、`accuracy`），并新增 `provenance{argv,gate_script_sha256,python_version,torch_version,platform,cpu_count}`；`record_ledger.py` 的条目同时带上 `kind`、`config`、`rounds`、`model{path,sha256}` 与 `gate_artifact`。原因：此前阈值只存在于此表和命令行里，`--sentinel-cases` 之外的覆盖在产物中完全不可见——例如 ledger `011820` 是 accepted，但其 `decode_b8` 两侧 CV 为 0.128/0.115（>0.08 默认），仅凭 `reason` 里一句话声称它是 sentinel 案例；`023005` 的措辞引用“所有 round >1.0”，而实际生效的是 median 规则（1.0515 通过）。`decide()` 是只写不读，记录项不参与判定，因此不改变任何一轮结论。

这条记录的边界要说清：`rounds`/`config` 是 `144001` 才有的，因此 `144001` 之前落地的版本在归档里**没有逐轮数字**，只有版本快照 `cases` 里的三个比值。按各版本快照里归档的那一行 ledger（`versions/vNNN/ledger.jsonl`；`versions/index.json` 本身不含 `rounds`/`config` 字段）：11 个已落地版本里带 `rounds` 的是 `172002`、`091641`、`033005`、`082254` 四个，其余七个（`20261130-004831`、`011820`、`031005`、`040006`、`042006`、`044012`、`081008`）都是这两个字段整体缺席（读作 `null`）。也就是说这七个版本的 `median(round perf_index) > 1.0` 无法从归档重算——能重算的只有 `perf_index` 本身与三个 case 比值（`perf_index` 等于这三者的几何平均，已逐版核对）。引用它们的"4 轮一致"时必须标成不可复算，而不是当作已验证的逐轮证据。

### 4.5 “确认性能 OK”与“发布候选”

- **合入 prerelease**：满足 G3 即可，`perf_index ≥1.03`。
- **确认性能 OK（release candidate）**：`perf_index ≥1.05`，且在**连续 2 个独立周期**
  复现（不同 run_id、不同分支），且全量 core 基准不回归。
- **发布到 main**：见 G7。

### 4.6 性能曲线

每轮写 `benchmarks/ledger/<run_id>.json`，由 `benchmarks/make_trend.py` 生成：

- `benchmarks/results/PERF_TREND.md`：表格 + 结论；
- `benchmarks/results/figs/perf_trend.svg`：`perf_index` 随轮次变化；
- 绝对吞吐曲线（B1/B8）与 baseline 参考线。

曲线必须包含 accepted **和** rejected 轮次；只画成功点是 cherry-picking，不允许。

---

## 5. G4：可复现性

每份 gate JSON 必须包含：

- git commit / branch / dirty 状态；
- 模型路径 + `model.safetensors` SHA-256；
- Python/torch/transformers 版本；
- CPU 型号、逻辑/物理核、affinity；
- `torch/OMP/MKL/interop` 线程数；
- 开始/结束 `loadavg`、可用内存、cgroup `cpu.max`；
- 每个 case 的 repetitions 原始值、median、CV；
- 时间戳（Asia/Shanghai）。

缺任一字段的结果视为无效。禁止手工编辑 gate JSON 的数字。

---

## 6. G5：TL Review

TL 合入前必须逐项打勾：

- [ ] diff 只在 `approved_scope` 内；
- [ ] 没有修改 `benchmarks/golden/**`、门禁阈值、benchmark 负载；
- [ ] 没有新增运行时依赖；
- [ ] 没有 `main` 的直接提交；
- [ ] 性能是同轮成对比较，CV 达标；
- [ ] accuracy 100% exact；
- [ ] 有回滚方案（revert 单 commit 可恢复）；
- [ ] 失败分支已保留。

TL 回执：`SIGNED:<proposal_id>`。缺签名不 merge。

### 6.1 三种收尾，两种词汇

一轮循环只有三种收尾，但**行**和**产物**的词汇表不一样，读的人必须知道这件事：

| 收尾 | ledger `decision` | 产物 `decision`（合入轮是 `gate.json`，未合入轮是 `no_gate.json`） | `failure_reasons` |
|---|---|---|---|
| 合入 | `accepted` | **`passed`**（合入轮写 `gate.json`，没有 `no_gate.json`） | `[]` |
| 测了但没落地 | `rejected` | `rejected` | `[]` |
| 时间盒用尽 | `timeout` | **只能写 `rejected`** | `["construction_timeout"]` |

第三行不是笔误：`B1-verdict` 的动词表只有 **`passed`/`rejected`**（判据是 `scripts/check_evidence.py:271` 的正则 `(passed|rejected)`，`:278-279` 收口），合入轮的产物因此写 `passed` 而不是 ledger 的 `accepted`；把 `timeout` 写进产物会被判
`decision='timeout' unparseable`，所以 timebox 轮次的行与产物必然失配。行是 append-only 的，
不能回头改；产物也不能凭空造一个动词，于是这条失配**永久成立**，`A52-ledger-artifact-decision`
把它作为 WARN 报出来（不是 ERROR），这是设计而非缺陷。要判断一轮是不是 timebox，
看行的 `decision` 与 `failure_reasons`，不要看产物的 `decision`。

表里没有第四种收尾，但 `record_ledger.py:326` 的 `--decision` 还留着一个取值 `skipped`
（`check_release_state.py:42` 的 `DECISIONS` 照收，`tests/test_dashboard.py:39` 也把它当合法值断言）。
写这条时（`5c03d9ba`）归档 818 行没有一行用它（`grep -l '"decision": "skipped"' benchmarks/ledger/*.json` 零命中），
上表三行也不给它任何收尾语义：锁被占用时本轮连行都不写（`CYCLE_RUNBOOK.md:33`），
所以"跳过"在簿记层根本没有对应物。写 `skipped` 只会留下一行既不被本节解释、
`A52` 也对不上的记录——要留痕就按上表的 `rejected` / `timeout` 走。

这条失配在归档里不是五行，而是十八行——判据就是 `A52-ledger-artifact-decision` 的 WARN 行，按 run id 数一遍即可重算（`python scripts/check_evidence.py | grep -c A52-ledger-artifact-decision`，`5c03d9ba` 那一轮是 18，此后随归档增长）；下面两组 id 加起来必须正好等于这个数，多出来的行只能是新增的 timebox 轮：

- 行的 `decision` 为 `timeout`、产物写 `rejected`：`015003`、`025204`、`040005`、`075806`、`092025`、`092522`、`100430`、`102101`、`121100`、`122004-r2`、`123004`、`130001-r2`、`164622`、`200137`、`212002-r2`（15 行，其中 `040005` 的产物连 `failure_reasons` 都缺，`A52` 照旧按动词对不上报出来）；
- 行的 `decision` 为 `inconclusive`、产物写 `rejected`：`000002`、`234625`、`235159`（3 行）。`inconclusive` 是上表三行之外的历史词汇，`B1-verdict` 的动词表同样没有它，所以这 3 行与 `timeout` 行是同一类失配，只是当年把“没测出来”写成了第四个词；剩下 6 行 `inconclusive` 分两种，`A52` 对它们都无话可说：`010008`、`015004`、`023005`、`025005` 四行的 `gate_artifact` 是 `null`（不引用任何产物），`022341`、`023149` 两行引用的 `benchmarks/results/gates/<run>/comparison.json` 确实存在，但那种产物里没有 `decision` 字段（只有布尔的 `passed`），而 `A52` 正是两边都得是字符串才比较（`scripts/check_evidence.py:5504` 读 `art.get("decision")`，`:5505` 任一侧不是字符串就跳过）。

---

## 7. G6：合入卫生

- 分支从最新 `prerelease` 切出；
- 合并前 rebase（线性历史）或 `--no-ff` 保留上下文；
- 不改写已 push 的历史；
- merge 后立即在 `prerelease` 上重跑 `pytest -q` 与 `check_accuracy.py`；
- ledger/trend 与代码在同一个 merge 或紧随其后的 meta commit 中；
- **派生登记表不得手改**：`results/gate_registry.json` / `GATE_REGISTRY.md` 由
  `scripts/gate_registry.py` 从 ledger 重建，`prelease_publish.py` 在发布时负责重写；
  两者是 ledger 的纯函数（无时钟、无 git），因此可以逐字节比对；
- `python scripts/prelease_publish.py --check` 在 `prerelease` 上 exit 0（否则有派生产物过期）；
- `main` 未被触碰（`git log main..prerelease` 可审计）。

---

## 8. G7：发布到 main（人工）

### 8.1 前置条件

1. 连续 **3 个 accepted 周期**，无 revert；
2. 全量基准 `python benchmarks/bench_cpu.py --scenario core --model <模型目录>` 通过，且相对上个
   release 的 `perf_index ≥1.05`；
3. **24 小时 soak**：固定并发 B=8、L=512、持续 24h，无 OOM/泄漏/抢占异常；
4. 全量 golden + 任务级评测通过；
5. 至少 1 名人类 reviewer 审批；
6. 回滚方案和 release notes 已写好。

### 8.2 发布流程

```bash
# 人工执行，自动化不得代跑
git checkout prerelease && git pull --ff-only
pytest -q
python benchmarks/check_accuracy.py --repo . --golden benchmarks/golden/golden.json --out /tmp/accuracy.json
export MINI_VLLM_BENCH_MODEL=/path/to/Qwen3-0.6B  # 模型目录；也可给下面的命令传 --model
python benchmarks/bench_cpu.py --scenario core --fresh
python benchmarks/make_report.py
# 开 PR: prerelease -> main，附 gate/accuracy/trend 链接
```

### 8.3 发布后

- 打 tag：`v<major>.<minor>.<patch>-cpu`；
- 观察 24h：错误率、p99、RSS；
- 若回退：`git revert` 发布 merge commit，**不** force push；
- 发布簿记：本仓库**没有** `benchmarks/results/RELEASE_NOTES.md`——写这条时是 748 轮循环
  （`PERF_TREND.md` 的 #748 行 `184002-r2`）、11 个版本，没有一个版本有过这个文件；
  写这条时（`1ec28a13`）数 `benchmarks/ledger/*.json` 是 772 轮、版本仍是 11 个，`git log --all --
  benchmarks/results/RELEASE_NOTES.md` 依然为空，所以这一条
  不再指向它（此前它指向一个从未被创建的文件，`A110` 还专门为它开了豁免）。发布后真正要更新的
  产物由 `prelease_publish.py` 重写：`results/gate_registry.{json,md}`、`PERF_TREND.md` 与
  `figs/*.svg`、`results/dashboard/index.html`（accepted 轮次另有 `versions/vNNN` 快照）。
  发布后在 `prerelease` 上跑 `python scripts/prelease_publish.py --check`，exit 0 即簿记一致。

---

## 9. 回滚标准

出现以下任一情况，立即回滚到上一个 accepted 的 `prerelease`：

- golden exact < 100%；
- 线上/soak 出现 OOM、崩溃、输出乱码；
- p99 延迟回退 >20% 且持续 10 分钟；
- 发现数据/权重格式不兼容。

回滚命令：

```bash
git checkout prerelease
git revert --no-edit <merge-or-commit>
pytest -q
python benchmarks/check_accuracy.py --repo . --golden benchmarks/golden/golden.json --out /tmp/accuracy.json
```

回滚后必须写 ledger 行：`decision` 写 `rejected`（行里没有 `status` 字段——`scripts/check_evidence.py:74-75` 的 `REQUIRED` 里没有它，`record_ledger.py` 也不收），把 `rolled_back` 和根因写进 `reason`，细节写进 `notes`。

---

## 10. 一轮的审查记录模板

字段名单以 `scripts/check_evidence.py` 的 `REQUIRED`（`scripts/check_evidence.py:74-75`）为准，缺一个就报 `A3-required`：`cycle`、`kind`、`reason`、`decision`、`perf_index`、`changed_files`、`timed_path_untouched`、`test_suite`。上面的模板曾经少了其中五个（`kind`/`reason`/`changed_files`/`timed_path_untouched`/`test_suite`），照抄会被校验打回，所以下面这份是能过校验的形状（`<HHMMSS>`/`<run_id>` 换成当轮的实际值）；同目录还必须落 `pytest.json`（缺了报 `A7-pytest-json-missing`），并把它写进 `changed_files`（否则报 `A53-suite-artifact-undeclared`）。

**产物的结论动词只有两个。** 这份模板原来写的是 `"decision": "accepted"`，照抄会被打回：
artifact 的判定正则只认 `passed` / `rejected`（`scripts/check_evidence.py:269-270`），其余一律
`B1-verdict`（`:279`）；`accepted` 是**台账行**的词，不是产物的词——§6.1 那张表说的就是这件事
（合入轮：行 `accepted`、产物 `passed`）。`A52` 因此只拿非合入轮去对两边，11 条合入行从不触发它。
另外，一个真的 `kind: "gate"` 轮在同一个目录里还会落 `comparison.json` 与 `accuracy.json`：产物本身
要能被 `A12` 当成比较记录重读（`kind`、`metrics`、`perf_index`、`config`、`rounds` 五项），精度证书
要能被 `A16` 重读，缺哪个都会红，所以模板只是**字段形状**，不是一份可以对着校验跑绿的完整产物。模板里的 `test_suite` 三个数必须与你自己的 `pytest.json` 对得上：`A48-suite-pair` 拿
`test_suite.passed` 和同目录 `pytest.json` 的 `passed` 比，`A48-suite-arithmetic` 拿
`raw` 里的 "N passed" 和 `test_suite.passed` 比（`scripts/check_evidence.py:5285-5308`）。
这两条比的都是**自洽**，不是真值：照抄一个旧数字（这份模板原来写 4489，本轮套件是 4490），
只要 `raw` 与 `passed` 内部一致，`A48-suite-arithmetic` 不响；和真实 `pytest.json` 对不上时
`A48-suite-pair` 也只出 WARN——于是错误计数会留在 append-only 的行里，没有任何规则拿它和当天
实际收集到的用例数比。

**产物一侧还要写明它承认哪份提案。** 记录里要有 `proposals` 块：
`{"approved": "<proposal_id>", "filed": ["<8 份提案的 id>", ...], "record": "benchmarks/results/gates/<run_id>/proposals_decision.json"}`。
`A108`（`scripts/check_evidence.py:10519-10590`）只在 `proposals.approved` 是**字符串**时才读它：它要求
`approved` 出现在 `filed` 里，且等于同轮 ledger 行的 `proposal_id`；`A18`（`:2200-2235`）则把 `filed` 当成
提案集合去和裁决记录比对。写成计数（`{"approved": 1, "filed": 8}`）两条都会把这一轮当旧格式跳过——
归档里的分布正是这样，而它每轮都在变，所以这里给量与口径、不给一个会过期的快照：
按 `benchmarks/results/gates/*/gate.json` 与 `*/no_gate.json` 计（写这条时 `7348e3e1` 是 744 份），`proposals.approved`
是字符串的 254 份、是计数的 196 份、整块缺失的 294 份——三类相加等于总数。结论不随这些数字变：
后两类（写这条时合计 490 份）的“产物承认哪份提案”从未被 `A108` 校验过。口径就是这三个判定，
`approved` 是 `str` 记字符串、`proposals` 是 `dict` 但 `approved` 不是 `str` 记计数、`proposals`
不是 `dict` 记缺失；重算时只数这两个文件名，不要把同目录的 `proposals_decision.json` 算进去。

```json
{
  "cycle": "<HHMMSS>",
  "kind": "gate",
  "branch": "bench-dev-improved-113000-agent1",
  "proposal_id": "attn-kv-20261130-113000",
  "tl_approval": "APPROVED:attn-kv-20261130-113000",
  "tl_signoff": "SIGNED:attn-kv-20261130-113000",
  "reason": "attn-kv-20261130-113000 beat the prerelease baseline on every case with CV under 0.08",
  "changed_files": [
    "benchmarks/results/gates/<run_id>/gate.json",
    "benchmarks/results/gates/<run_id>/pytest.json",
    "benchmarks/results/gates/<run_id>/proposals_decision.json",
    "benchmarks/ledger/<run_id>.json",
    "docs/CYCLE_RUNBOOK.md"
  ],
  "timed_path_untouched": true,
  "test_suite": {"artifact": "benchmarks/results/gates/<run_id>/pytest.json", "passed": 4490, "failed": 0, "raw": "4490 passed, 1 warning"},
  "gates": {
    "G0_scope": true,
    "G1_tests": true,
    "G2_accuracy": true,
    "G3_performance": true,
    "G4_reproducibility": true,
    "G5_review": true,
    "G6_merge": true
  },
  "perf_index": 1.42,
  "accuracy": {"exact": 12, "total": 12},
  "decision": "passed",
  "merged_to": "prerelease",
  "main_touched": false
}
```

### 10.1 `changed_files` 是「这一轮运出去的路径」，不是「我改了哪些代码」

`changed_files` 由 A19/A50 和周期契约读取，用来证明「这一轮改了什么」；A317 则拿它跟**合入区间**的 `git diff` 比名字。这条臂只报一个方向：区间里运出去了、而名单里没有的路径。历轮名单之所以短，是因为它是在**产物提交之前**写的——那一刻 `gates/<run_id>/` 里只有手上这几份 JSON，ledger 行和 dashboard 都还没生成，于是每一轮都稳定地漏掉自己的台账行和 runbook 小节，落地后由下一轮扫描补发一条 A317（`gates/083433` 漏了 23 个路径就是这样来的）。

规则：**写名单时把这一轮最终会运出去的路径全部列上**，包括

- 代码/测试/文档（真正改的那些）；
- `benchmarks/results/gates/<run_id>/` 下这一轮会产的每一份 JSON（`no_gate.json`/`gate.json`、`proposals.json`、`proposals_decision.json`、`pytest.json`、`timed_path_proof.json`、8 份 `lane_p*.json`）；
- `benchmarks/ledger/<run_id>.json`；
- `docs/CYCLE_RUNBOOK.md`（本轮新增的 `§7.xxx` 小节）。

发布器重写的那批投影（`gate_registry.json`、`GATE_REGISTRY.md`、`PERF_TREND.md`、`figs/*`、`dashboard/*`、`versions/vNNN/*`）**要么列进 `changed_files`，要么把它们的路径写进记录自己的 `regenerated_artifacts_by_publish`**。A317 的豁免读的是**记录自己声明的那个字段**（`scripts/check_evidence.py:19963`），不是一张全局面名单：`085005` 只写了 16 条 `changed_files`、又没有 `regenerated_artifacts_by_publish`，于是下一轮扫描照样报它 9 条（`GATE_REGISTRY.md`、`PERF_TREND.md`、`dashboard/` 六份、`figs/perf_trend.svg`）。「免罪」是声明出来的，不是默认的；`091920` 起这一批路径直接写进 `changed_files`，最省事也最不容易读错。

这条名单是在不知道合并 sha 的情况下写的，这是本轮记账顺序决定的（ledger 先于 publish，publish 先于产物提交），不是可以靠「回头再补」解决的：ledger 是只追加的，`record_ledger.py` 拒绝重写已有行。所以只有「预先声明」这一条路，A317 会在下一轮扫描时告诉你有没有做到。

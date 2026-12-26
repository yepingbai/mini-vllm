# 优化团队协议（Tech Leader + 8 个干活 Agent）

> 本文是**执行契约**。任何 agent 在改 `mini_vllm/` 之前必须先读本文。
> 大目标见 [`OPTIMIZATION_CHARTER.md`](OPTIMIZATION_CHARTER.md)。

---

## 1. 角色

### 1.1 Program Manager（PM）

由调度器投递到的 root agent 担任。职责：

1. 取周期锁、切分支、记录 `run_id`；
2. 并行收集 8 份提案；
3. 把提案原样交给 TL，不替 TL 排序或改结论；
4. 只把 TL `APPROVED` 的提案交给对应 agent 施工；
5. 跑门禁、写 ledger、执行 merge/skip；
6. 向用户汇报一行结论 + 证据路径。

PM **不写优化代码**，也**不否决 TL**。TL 说不行就是不行；PM 只负责记录和守门。

### 1.2 Tech Leader（TL）

唯一技术裁决人。职责：

- 维护/解释 [`RELEASE_STANDARD.md`](RELEASE_STANDARD.md)；
- 审提案：假设是否成立、变量是否单一、收益/风险是否匹配、验证是否可执行；
- 批准时给出 `APPROVED:<proposal_id>`、批准范围和必须补的测试；
- 施工后做 final review：对照 diff、门禁结果、精度结果签字；
- 对“擦边通过”有最终解释权：宁可拒绝，不可放水；
- 维护基准数据的公允性（golden、prompt 集、线程/模型哈希）。

TL **不直接写业务代码**（除非 PM 明确把某个基础设施任务交给它），避免既当运动员又当裁判。

### 1.3 八个干活 Agent

| # | 角色 | 主攻方向 | 典型文件 |
| --- | --- | --- | --- |
| 1 | `attn-kv` | paged attention、KV gather、SDPA/GQA、decode/prefill kernel | `mini_vllm/layers/attention.py` |
| 2 | `gemm-linear` | QKV/MLP/LM head 线性层、权重布局、BLAS/量化（需单独精度门禁） | `mini_vllm/layers/linear.py`, `embed_head.py` |
| 3 | `runtime-threads` | 线程/亲和性/NUMA、`torch.compile`、分配器、启动参数 | `mini_vllm/platform.py`, `config.py`, `server/cli.py` |
| 4 | `prefill-sched` | chunked prefill、continuous batching、前缀缓存、调度公平性 | `mini_vllm/engine/scheduler.py`, `block_manager.py` |
| 5 | `decode-sampling` | logits/sampler、greedy 快路径、反解、每步固定开销 | `mini_vllm/layers/sampler.py`, `utils/detokenizer.py` |
| 6 | `memory-capacity` | KV 容量推导、抢占、block 管理、RSS 上限 | `mini_vllm/engine/block_manager.py`, `model_runner.py` |
| 7 | `api-server` | FastAPI/SSE/asyncio/序列化，L2 与 L1 的差值 | `mini_vllm/server/` |
| 8 | `verification` | 基准方法、golden、统计、CI、对抗性复核 | `benchmarks/`, `tests/`, `scripts/` |

每个 agent 只对自己的方向提案；跨方向改动必须拆成多个提案，或明确写 `depends_on`。

---

## 2. 提案契约（强制）

提案写入 `.orchestrator/proposals/<run_id>/<agent>.json`，并原样贴给 TL。
schema：

```json
{
  "proposal_id": "attn-kv-20261130-113000",
  "run_id": "150156",
  "agent": "attn-kv",
  "title": "Batched decode attention: one gather + one SDPA per layer",
  "hypothesis": "当前 _naive_decode 对每个请求单独 gather/SDPA，B=8 时重复 8 次 Python 与小 kernel 开销；合并为单次 index_select + batched SDPA 可降低每步固定成本。",
  "evidence": [
    "benchmarks/results/RESULTS.md §12.3 R1",
    "profile: forward 占 decode step >99%，其中 attention gather 为 top-3"
  ],
  "change_scope": ["mini_vllm/layers/attention.py"],
  "expected_effect": {"decode_b1": "1.2-1.8x", "decode_b8": "1.5-2.5x", "prefill": "neutral"},
  "accuracy_risk": "low; 同一数学运算，仅改变 batch 组织方式",
  "risk": "bool mask 广播/GQA 维度不兼容；需覆盖 B=1/8、不同 context_len",
  "test_plan": [
    "pytest -q tests/test_models.py tests/test_engine_e2e.py",
    "golden exact match",
    "paired gate ABBA"
  ],
  "rollback": "revert 单文件改动即可",
  "estimated_minutes": 6,
  "depends_on": [],
  "conflicts_with": []
}
```

缺字段、空 `test_plan`、或 `change_scope` 超出自己方向的提案，TL 直接退回。

`run_id` 是 `cycle_guard.py start` 发下来的 6 位 `HHMMSS`（重跑撞归档时追加 `-r2`/`-r3`，
`scripts/cycle_guard.py:354-369`），不要自己编 `YYYYMMDD-HHMMSS`：那种目录在台账里没有对应行，
会被下游当成 schema 之前的旧记录跳过（见 `docs/PROPOSAL_HOST_ADMISSION.md` §2.1）。

### 2.1 好提案的标准

- **单一变量**：一句话能说清“改什么、为什么快”；
- **有证据**：引用代码行、profile、已有 benchmark，而不是“感觉”；
- **可证伪**：给出预期方向和量级，以及失败判据；
- **可回滚**：改动范围小，最好单文件；
- **精度风险显式**：任何数值变化必须写清楚，不能藏在“性能优化”里；
- **10 分钟可完成**：做不完就拆小，不要在一轮里塞大重构。

---

## 3. 周期流程（P0–P7）

```
P0 取锁/切分支
   │
P1 八路并行提案（只读代码，不改文件）
   │
P2 TL 审阅 → APPROVED / REJECTED / NEEDS_INFO
   │
P3 获批 agent 施工（只改批准范围内的文件）
   │
P4 单测 + golden 精度 + 成对性能门禁
   │
P5 TL final review（对照 diff 与门禁）
   │
P6 合入 prerelease / 保留失败分支
   │
P7 写 ledger + 更新趋势图 + 释放锁
```

### P1 提案阶段

- 8 个 agent 并行，**只读**仓库和已有结果；禁止 `git checkout`、禁止改文件、禁止跑长 benchmark。
- 每个 agent 最多 2 分钟；超时提交“信息不足，建议下轮”的空提案。
- PM 收集时校验 JSON schema；不合格的提案不送 TL。

### P2 TL 裁决

TL 输出（JSON 或固定格式）：

```json
{
  "decision": "APPROVED",
  "proposal_id": "attn-kv-20261130-113000",
  "approved_scope": ["mini_vllm/layers/attention.py"],
  "required_tests": ["tests/test_models.py", "golden", "gate"],
  "reason": "证据充分、单变量、精度风险低；B=8 的重复 gather 是当前最大固定开销。",
  "conditions": ["不得改 prefill 路径", "若 B1 回退 >2% 立即回滚"]
}
```

- 一轮最多批准 **1 个**提案（允许 1 个主提案 + 1 个纯测试/工具补充）。
- `NEEDS_INFO` 视为本轮不施工；PM 记录后进入下一轮。
- TL 的批准必须引用具体提案 ID；没有 ID 的口头“可以”无效。

### P3 施工

- 只允许改 `approved_scope` 内的文件；越界即失败。
- 每个 commit 只做一件事；commit message 写清假设和预期。
- 不得为了让门禁通过而修改 golden、阈值、线程数或 benchmark 负载。
- 不得 `git push --force`，不得改 `main`。

### P4 门禁

按 [`RELEASE_STANDARD.md`](RELEASE_STANDARD.md) 执行。任何一项失败：

- 不 merge；
- 保留分支；
- ledger 写 `decision: "rejected"` 和失败原因（行里没有 `accepted` 这个字段：`record_ledger.py` 只接一个结论字段 `decision`，`scripts/check_evidence.py:74-75` 的 `REQUIRED` 也要 `decision`；写成 `accepted=false` 的行会在下一条命令被 `A3-required` 打回）；
- 如果是环境噪声（CV > 8%），门禁一次判死：`run_gate.py:372-388`（`:372` 逐 case、`:375` 逐侧，`:381` 比 `primary_tok_s_cv` / `ttft_cv`，`:387` 越限即追加 `failure_reason`）记 `passed=false` 并以退出码 1
  结束，**没有自动重测**；判定动词只有 `passed` / `rejected`，`inconclusive` 既不是产物动词也不是行字段
  （产物写它是 `B1-verdict` ERROR，见 `scripts/check_evidence.py:279`；行写它留下永久 `A52-ledger-artifact-decision`），
  所以噪声轮记 `rejected` 并把 CV 写进 `failure_reasons`；重测必须由人在空闲机重跑（两份 `comparison.json` 都留档）。

### P5 TL final review

TL 必须检查：

1. diff 是否严格在批准范围内；
2. 是否偷偷改了测试/阈值/golden；
3. 性能是否同轮成对比较，而不是历史数字；
4. 精度是否 exact；
5. 是否有回滚路径。

输出 `SIGNED:<proposal_id>` 才能 merge。

### P6/P7 合入与记录

- 合入目标只能是 `prerelease`。
- merge 后立刻跑一次 `pytest -q` 和 `check_accuracy` 确认合并结果。
- 写 `benchmarks/ledger/<run_id>.json`，更新 `PERF_TREND.md`。
- 释放周期锁。
- 失败分支保留并 push（若远端可用），分支名带 `-rejected` 后缀可选。

---

## 4. 分支与提交命名

- 分支：`bench-dev-improved-<HHMMSS>-agent<N>`
  - 例：`bench-dev-improved-113000-agent1`
  - 同名已存在时追加 `-r2`、`-r3`，不删除旧分支。
- commit（改性能代码）：`perf(<scope>): <imperative summary>`，`<scope>` 是模块名，不是 run id
  - 例：`perf(attn): batch naive decode into one gather + SDPA per layer`
- commit（记账/工具/看板）：`bench(<scope>): <summary>`，`<scope>` 是本轮 `run_id`（重试轮带上 `-rN`），
  或者就是被改的东西本身（`bench(check)`、`bench(dashboard)`）
  - 例：`bench(212002-r3): ledger row, gate artifacts and dashboard refresh`
- merge commit：`merge(prerelease): <branch> (gate <run_id>, perf_index=<x.xx>)`

这三行是**两种不同的提交**，不能互换：`SCHEDULED_CYCLE_PROMPT.md:45` 收尾那条
`git commit -m "bench(<id>): ledger + vNNN + dashboard"` 指的是**记账提交**，而 `perf(<scope>)`
只用于真正改内核的提交。按 `git log --format='%s' | grep -cE '^[a-z]+\('` 数（截至本轮 1718 个提交里有
700 个带前缀）：`bench(` **240** 个（`bench(<HHMMSS>)` 188、`bench(<HHMMSS>-rN)` 45、`bench(check)` 3、
`bench(dashboard)` 4），`perf(` **8** 个，`merge(` **9** 个。也就是说 `bench(<scope>)` 是这条流水线的事实
约定，`perf(` 只在早期真改内核/归档的那 8 次用过（`attn`/`gemm`/`linear`/`decode`/`detokenizer`/`archive`），
而 `merge(` 的 9 个里只有 4 个严格符合上面的格式，另外 5 个是 `merge(bench)`、`merge(161911)`、
`merge(160658)`、`merge(154905)`、`merge(153348)` 这类自创写法——合并提交的格式**没有**任何工具校验，
所以历史里混进来的那 5 个是漂移，不是第二种规范。

## 5. 文件所有权与冲突

- 同一轮只允许一个 agent 写代码；其他 agent 只能读。
- `benchmarks/golden/**`、`RELEASE_STANDARD.md`、门禁阈值属于 **TL 保护区**：
  干活 agent 不得修改；确需变更必须单独提案并由 TL 审批。
- `mini_vllm/engine/model_runner.py` 是多个方向的交汇点；改它必须在提案里
  写明与 `attn-kv` / `memory-capacity` 的冲突检查。
- 发现别人未提交的改动：立即停止，报告 PM，不得覆盖。

## 6. 失败与升级

| 情况 | 处理 |
| --- | --- |
| 锁被占用 | 本轮跳过，输出 `cycle skipped: lock_busy`（`CYCLE_RUNBOOK.md:33`），不排队 |
| 提案全被否 | 记录负结果，下一轮换方向；连续 3 轮全否由 TL 复盘提案质量 |
| 实现超时 | 保留 WIP 分支，ledger `timeout`，不合入 |
| 门禁噪声 | 门禁不重测（一次 CV>8% 即 `passed=false`、exit 1）。行的 `decision` 仍写 `rejected`，把"噪声"写进 `reason`/`failure_reasons`；**不要写 `inconclusive`**——产物那边只认 `passed`/`rejected`（`scripts/check_evidence.py:269-270` 的 `passed` / `rejected` 判定，`:279` 的 `B1-verdict`），写在产物里直接是 ERROR，写在行里则是永久 `A52-ledger-artifact-decision` WARN（`RELEASE_STANDARD.md` §6.1 里那 3 行就是这样留下的）。`record_ledger.py:326` 仍接受这个词，只是为了能复述历史行 |
| 精度失败 | 立即回滚该分支，不得“调测试” |
| 远端 push 失败 | 本地保留分支与 ledger；下一轮重试 push，不阻塞合入判断 |
| 发现安全问题/密钥 | 停止周期，通知用户，不写入 ledger |

## 7. 汇报格式（PM 给用户）

正文只有一行，字段与顺序以 `docs/SCHEDULED_CYCLE_PROMPT.md:46` 为准（`CYCLE_RUNBOOK.md:170` 说的"一行汇报"指的也是这一行）：

```text
cycle 113000 | accepted | perf_index=1.42 | B8 89.1→138.0 tok/s | acc 12/12 | ver=v007 | branch bench-dev-improved-113000-agent1 | benchmarks/ledger/113000.json
```

- 七个分隔段一个不能少；没测到的写 `-`（如 `acc -/12`、`ver=-`），不要省略整段。
- 失败/超时用同一行、同一个 `rejected`，差别只在 `perf_index`、`acc`/`ver` 的取值和最后的证据路径。
- 以前这里写的是 `[cycle ...] accepted | perf_index=1.42 (B1 ...)` 再加若干 `key: value` 行，那不是本仓要求的格式：它既没有 `B8 <a>→<b> tok/s`、`acc n/12`、`ver`，也不带证据路径，照抄会漏掉一半字段。

需要补充证据时，把附加的 `key: value` 行放在这一行**之后**，不要用它替代这一行。

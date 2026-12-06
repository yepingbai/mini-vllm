# 提案：非性能修复的落地路径（gate-inert fix）——等待人类裁决

**状态：DRAFT，未生效。** 本文件不改变任何阈值、脚本或 schema；它把一件已在做的事
（不烧门禁就落地正确性修复）写成可裁决的规则。证据全部来自 `git` 与已归档 ledger（`075006`）。

## 1. 事实：已有 12 个周期不烧门禁就改了源码

`docs/SCHEDULED_CYCLE_PROMPT.md:76` 允许「有量测上限就放弃烧门禁，把理由写进 ledger」——但它只
说了**能否跳过门禁**，没说跳过之后**可以落地什么**。实际做法是同一条：一个
`release: <run_id> ... (rejected cycle, no gate)` 单亲提交直接进 `prerelease`，ledger 记
`kind: no_gate`、`decision: rejected`，准入理由只活在那行 `reason` 的散文里。

`benchmarks/results/gates/075006/nonperf_landing_inventory.json` 扫了 288 条 ledger、13 条带
`release:` 提交，其中 **12 条改到了 `mini_vllm/` 或 `scripts/run_gate.py`**，**10 条 ledger 是
`kind: no_gate`**：

| run | 提交 | 改到的源码 | ledger |
| --- | --- | --- | --- |
| 142146 | `1268106` | `server/api_server.py` | 无 kind / rejected |
| 143001 | `0b7dcbf` | `sampling_params.py`、`server/api_server.py`、`server/protocol.py` | 无 kind / rejected |
| 144001 | `5a11d95` | **`scripts/run_gate.py`**（只加验收函数与 provenance 的记录，判决逻辑未动） | no_gate / rejected，**`reason` 为空** |
| 145008 | `2b00739` | `config.py`、`engine/{llm_engine,model_runner,scheduler}.py` | no_gate / rejected |
| 150354 | `2cb469b` | `engine/async_engine.py`、`server/api_server.py` | no_gate / rejected |
| 151152 | `7fd94db` | `engine/scheduler.py` | no_gate / rejected |
| 152002 | `57524e8` | `engine/model_runner.py`、`layers/sampler.py` | no_gate / rejected |
| 153137 | `86ab177` | `engine/async_engine.py` | no_gate / rejected |
| 154326 | `42627ed` | `engine/block_manager.py` | no_gate / rejected |
| 155137 | `5502532` | `utils/loader.py` | no_gate / rejected |
| 160003 | `f7122d5` | `utils/detokenizer.py` | no_gate / rejected |
| 161533 | `c71cb77` | `engine/model_runner.py` | no_gate / rejected |

## 2. 这些修复本身是对的，问题在「准入证据」

多数 `reason` 给出的是**可检查的构造性论证**，质量不低：

- `152002`：`min_tokens>0` 才进 ban 分支，三个门禁 case 的 `min_tokens` 都是 0 ⇒ 不可达；
- `145008`：KV pool 与 prompt 准入的校验在启动/请求边界，不在计时路径；
- `155137`：`load_model` 原来按子串匹配、不校验分片完整性，缺 `mlp.gate_proj.weight` 会静默留下
  未初始化行 ⇒ 下游 NaN。

但有三个结构性问题：

1. **论证不被校验。** 「不可达 / 不在计时路径」全靠作者自述。`161533` 改的是
   `ModelRunner.__init__` 里对 process-global 状态的重新发布——**每次门禁运行都会执行**，
   它的正确性论证（「重新发布的就是 `LLMEngine` 已设过的那个值」）恰好是一次 A/A 就能验证的
   断言，却没验。本项目刚在 `BC1-E1`/`BC1-E2` 上连着两次踩到「按机制推断、与实际相反」。
2. **`no_gate` 的语义被这条路径吃掉了。** registry/trend/dashboard 把 `no_gate` 读成「没量、
   没事发生」，而实际它可能改了 `engine/` 里的代码。读者无法从产物区分「空轮」与「落地了修复」。
3. **`reason` 可以为空**（`144001`）——那一行的准入理由今天完全不存在。缺的不是检查，而是**代际
   覆盖**：`check_evidence.py` 有 `A4-reason`（`reason` 为空直接判 ERROR），但它挂在 `era` 上
   （`is_modern()` 为真，或记录自带 `cycle`/`test_suite` 的 schema 代）；`144001` 的
   `no_gate.json` 这两个键都没有（键集是 `run_id/generated_at/kind/base_sha/branch/reason/...`），
   于是整条记录被豁免——`benchmarks/results/gates/` 下 719 个 gate 目录里有 **32 个**（`110009`
   到 `175001`）处于同一代，`A4-reason` 对它们一个都不跑。

## 3. 建议的规则

新增 ledger `kind: "fix"`（与 `gate_comparison` / `no_gate` 并列），准入要同时满足：

1. **路径不相交**：改动文件与计时路径（`mini_vllm/engine/`、`mini_vllm/layers/`、
   `mini_vllm/models/`、`benchmarks/bench_gate.py`、`scripts/run_gate.py`）不相交，**或**
   相交时附一次 A/A（`--rounds 4`，baseline==candidate 同一树）证明 `|perf_index−1|` 落在噪声内。
   理由是：计时路径里的改动正是本项目要测的东西，凭论证放行等于在仪器上开洞。
2. **`gate_inert_argument` 必填且可检查**：写清哪个门禁 case 会执行到该路径、为什么改后不可达
   或不变；`reason` 为空直接判不合格。
3. **正确性证据**：能逐位比较的给逐位比较（`maxdiff 0.0` / token 相同），不能的给回归用例，
   外加 `pytest` 全绿。
4. **产物分开计数**：`gate_registry.py` 单独统计 fix 类（`fixed_inert`），
   `PERF_TREND.md` / dashboard 不把 fix 轮算成「性能失败」。

## 4. 若被批准需要的改动（草图）

1. `scripts/record_ledger.py`：`kind` 允许 `"fix"`；`reproducibility()` 对 `fix` 返回 `None`
   （与 `no_gate` 同）；新增校验——`fix` 轮 `reason` 非空且带 `gate_inert_argument`。
2. `scripts/check_evidence.py`：新规则 `A12-fix-admission`——`kind: fix` 必须
   （a）`changed_files` 非空；（b）与计时路径相交时 `gate_artifact` 指向一次 A/A 的
   `comparison.json`；（c）`reason` 非空。
3. `scripts/gate_registry.py` / `benchmarks/make_trend.py`：fix 轮单独一列，不进性能序列。
4. `docs/RELEASE_STANDARD.md` §「合入 prerelease」：补一条 fix 类通道，并明确它**不**产生版本号。

## 5. 不做决定的代价

维持现状：修复继续以「`rejected` + 散文理由」落地，`no_gate` 计数继续混入修复轮；**计时路径内的
改动继续可以零性能证据进入 `prerelease`**——一旦其中某次把 b1 或 b8 挪了 1–2%，这条漂移会混进
后续的门禁 baseline，而台账里没有任何一行指向它。这条风险是**已发生 12 次**的存量，不是假想。

**没有人作决定，就维持现状；本文件不自行改变任何东西。**

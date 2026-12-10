# 10 分钟优化周期 Runbook

> 给调度器 root agent（PM）逐条执行的 SOP。
> 先读 [`TEAM_PROTOCOL.md`](TEAM_PROTOCOL.md) 和 [`RELEASE_STANDARD.md`](RELEASE_STANDARD.md)。

---

## 0. 周期输入

- 仓库：`/home/lucasbai/code/mini-vllm`
- 合入目标：`prerelease`（**绝不碰 main**）
- 模型：`/data/home/lucasbai/models/Qwen3-0.6B`
- 周期预算：10 分钟（超时保留分支，不合入）
- 分支：`bench-dev-improved-<HHMMSS>-agent1`

---

## 1. 取锁 + 切分支（P0，≤20s）

```bash
cd /home/lucasbai/code/mini-vllm
python scripts/cycle_guard.py start --agent agent1
```

输出 JSON：

```json
{"acquired": true, "run_id": "150156", "branch": "bench-dev-improved-150156-agent1", "base_sha": "..."}
```

- `acquired=false` **不等于**"上一轮还在跑"：先看 `reason` 再决定。
  - `lock_busy`（`scripts/cycle_guard.py:290`）：上一轮还持有锁，**立即结束**，不要等待、不要重试；
    给用户一行：`cycle skipped: lock_busy`。
  - `prerelease_stale`（`scripts/cycle_guard.py:263`）：本地 `prerelease` 与 `origin/prerelease`
    不一致（本仓常态——别的 actor 每轮都在往 `prerelease` 推），payload 里有
    `local_sha`/`origin_sha`/`behind_by`/`ahead_by` 和 `hint`。按 `hint`
    `git checkout prerelease && git merge --ff-only origin/prerelease` 对齐后**重跑一次 `start`**：
    重跑会拿到新的 `run_id`，旧 id 没有留下任何产物。不要因为这一条跳过整轮。
  - `dirty_worktree`（`scripts/cycle_guard.py:300`）：工作区有未提交改动。**不要自动 stash/reset**；
    结束并报告，由人处理。
  - 其余（`missing_prerelease_branch`/`missing_origin_prerelease`/`run_id_exhausted`/`bootstrap_failed`）：
    是环境或参数问题，不是"跳过本轮"，把 payload 原样报告给人。
- **拒绝路径会先退锁，退不掉就多一个 `lock_warning` 键**：`dirty_worktree`、`run_id_exhausted`、
  `bootstrap_failed` 三条都是**拿到锁之后**才发现要拒绝，所以 `start` 会把自己刚拿到的锁退回去
  （`_release_failed_start()` → `release_checked(None)`，`scripts/cycle_guard.py:196-199`、`:130-166`）。
  退锁失败时 payload 会多出 `lock_warning`（`:305`/`:318`/`:325` 三个 emit 点），内容是
  `{"released": false, "reason": ..., "holder": ..., "restored": ...}`，`reason` 只可能是三种：
  `detach_failed`（锁目录 rename 失败，`:94-95`）、`run_id_mismatch`（退锁时锁里已经出现别人的
  `owner.json`，`:157`）、`owner_unverifiable`；`restored: false` 表示锁没能放回原名，另有 `held_as`
  指出它被藏到了哪个临时名下。两个 base 拒绝（`missing_prerelease_branch`/`missing_origin_prerelease`）
  是在 `acquire()` **之前**返回的（`:281`、`:233-235`），既不拿锁也不建分支，所以它们永远不会带
  `lock_warning`。看到 `lock_warning` 先 `status` 确认锁还在不在，别直接开下一轮——否则下一轮会拿到
  `lock_busy`，而"上一轮明明被拒绝了"这件事只写在这一个键里。
- **退出码**：`start` 只有 `lock_busy` 返回 **0**（"跳过"不是失败，`:290-292`），其余拒绝一律非 0
  （`dirty_worktree` 是 `return 1`，`run_id_exhausted` 与两个 base 拒绝是 `sys.exit(1)`，
  `bootstrap_failed` 是 `return 1`）。`:273-281` 的 docstring 把理由写死了：这里若用裸 `return`，
  被拒绝的 `start` 会以 0 退出，而用 `&&` 串起来的后续步骤就会在一个根本没切出来的分支上继续跑。
  所以判断"这轮到底开没开"要同时看退出码和 `acquired`，别只信其中一个。
- 锁有 **30 分钟 TTL**（`start` 的 `--ttl-min` 默认 30，`scripts/cycle_guard.py:471`；`start` payload 里回显的
  `lock_ttl_min` 就是它，age 按锁目录 mtime 算，`:64-68`）。**过期不是拒绝，是被下一个人拿走**：`acquire()`
  看到 `age > ttl*60` 就把锁目录改名成 `stale-<ts>` 再删掉，然后继续 `mkdir`（`:174-191`），原持有者
  收不到任何通知。一轮如果跨过 30 分钟（4 轮门禁 + publish + 全量 pytest 很容易超），中途跑
  `python scripts/cycle_guard.py heartbeat --run-id <run_id>` 续期（只认 `owner.json` 里的 run_id，`:431-456`，
  它只 `touch` 锁目录，`:454-456`），否则要接受锁可能在 publish 期间被别人拿走——而 §7 的 P7 顺序正是
  拿锁当记账凭据的。看锁现状用 `python scripts/cycle_guard.py status`（`:459`，打印 `locked`/`age_s`/`owner`）。
- `run_id` 就是 6 位 `HHMMSS`（`resolve_run_id` 用 `time.strftime("%H%M%S")`，`scripts/cycle_guard.py:354-369`）；同一秒的归档已被占用时追加 `-r2`/`-r3` 后缀。它同时是分支名后缀、`.orchestrator/proposals/<run_id>/` 目录名、`benchmarks/ledger/<run_id>.json` 文件名和 `benchmarks/results/gates/<run_id>/` 目录名，不要自己编 `YYYYMMDD-HHMMSS`——那种 run id 在台账里没有对应行，下游会当成 schema 之前的旧记录跳过。
- 切分支后确认：`git branch --show-current` 必须是新分支，`git log -1` 等于 base。

---

## 2. 八路提案（P1，≤3min）

并行启动 8 个只读 agent（角色见 `TEAM_PROTOCOL.md` §1.3），每个 prompt 必须包含：

- 仓库路径、当前分支、**只读，不得修改任何文件**；
- 角色主攻方向与典型文件；
- 要求输出**严格 JSON**，字段按 `TEAM_PROTOCOL.md` §2；
- 只能提出 1 个提案，必须能在 6 分钟内实现；
- 必须引用至少一条代码/基准证据；
- 不得提议修改 golden、阈值、benchmark 负载、`main`；
- 超时/信息不足就输出 `{"abstain": true, "reason": "..."}`。

PM 把 8 份提案写入 `.orchestrator/proposals/<run_id>/`，校验 JSON 后原样送给 TL。

> 并行方式：一次消息里发 8 个 `subagent` 调用；不要串行等待。
> 若工具限制只能少量并行，分两批（4+4），但总时长不超过 3 分钟。

---

## 3. TL 裁决（P2，≤1min）

把 8 份提案 + 当前 baseline/趋势摘要交给 TL，要求输出：

```json
{"decision":"APPROVED|REJECTED|NEEDS_INFO","proposal_id":"...","approved_scope":["..."],"required_tests":["..."],"reason":"...","conditions":["..."]}
```

- 只允许 `APPROVED` 一个主提案；没有批准就**本轮结束**（写 ledger，不合入）。
- PM 不修改 TL 结论；TL 说不行就不行。
- 记录 TL 回执：`APPROVED:<proposal_id>`。

---

## 4. 施工（P3，≤4min）

只把获批提案交给对应 agent，prompt 必须包含：

- `APPROVED:<proposal_id>` 和 `approved_scope`；
- 禁止改 scope 外文件、禁止改 golden/阈值/负载；
- 先写一个失败测试（若适用），再改实现；
- 运行最小测试：`pytest -q tests/test_models.py tests/test_engine_e2e.py`；
- 输出 diff 摘要 + 测试结果；不要自行 merge/push。

PM 检查 `git diff --name-only` 是否越界。越界即停止并回滚。

---

## 5. 门禁（P4，≤4min）

```bash
cd /home/lucasbai/code/mini-vllm
pytest -q
python benchmarks/check_accuracy.py \
  --repo . \
  --golden benchmarks/golden/golden.json \
  --out /tmp/accuracy.json
python scripts/run_gate.py \
  --baseline-ref prerelease \
  --candidate-repo . \
  --model /data/home/lucasbai/models/Qwen3-0.6B \
  --reps 1 --rounds 4 --accuracy \
  --out /tmp/gate
```

或一键：

```bash
scripts/ci_local.sh --baseline-ref prerelease --out /tmp/cycle
```

只有 diff 可证明未触及某 case 的代码路径时，才允许追加
`--sentinel-cases <case>`（理由写进 ledger）。

门禁产物目录**不会自动出现**：`run_gate.py --out` 自己会 `mkdir -p`
（`scripts/run_gate.py:569`），但本手册让你手写的那几份——`no_gate.json`、
`proposals_decision.json`、`pytest.json`——是裸 `open()` 写的，目录不存在就是
`FileNotFoundError`。写之前先 `mkdir -p benchmarks/results/gates/<run_id>`（ledger
目录同理），否则时间全花在重跑上：`075806` 与 `092025` 两轮都先撞了这个坑。

`proposals_decision.json` **不是 `no_gate.json` 的副本**。它是 TL 裁决记录，校验器拿它跟同目录产物对账
（`scripts/check_evidence.py:2194-2235`）：它得自带 `run_id`、`base_sha`、`branch`、`filed`（提案 id 列表）、
`lane_count`（＝`filed` 长度）、`approved{id,...}`，产物一侧则要有 `proposals{approved,filed,record}`，其中
`record` 必须指回这个文件。少了 `run_id` 或 `filed`，校验器把这一轮当成 schema 之前的旧记录直接跳过
（`:2194-2198` 的 `gate_counts[3] += 1; continue`）——复制一份 `no_gate.json` 就正是这种情形：归档里 424 份
`proposals_decision.json` 有 309 份没有这两个键，于是 approvals 与 artifact 从未被比对过。

任何失败：

- 不 merge；
- `git add -A && git commit -m "wip(...): ..."` 保留证据（如果还没 commit）；
- 写 ledger 行，`decision` 写 `rejected`（没有门禁可跑就写 `timeout`）：**行里没有 `accepted` 这个字段**，`scripts/check_evidence.py:74-75` 的 `REQUIRED` 要的是 `decision`，`record_ledger.py` 只有一个结论字段 `decision`，没有 `accepted` 开关；抄 `accepted=false` 会让这一行缺 `decision`，`scripts/check_evidence.py` 随即以 `A3-required` 打回；
- 释放锁；
- 报告失败原因。

---

## 6. TL Final Review + 合入（P5/P6，≤2min）

把 diff、`comparison.json`、`accuracy.json`、`pytest` 摘要交给 TL，要求：

- 对照 `RELEASE_STANDARD.md` §6 打勾；
- 输出 `SIGNED:<proposal_id>` 或 `REJECTED:<reason>`。

只有 `SIGNED` 才允许：

```bash
git add -A
git commit -m "perf(<scope>): <summary>"
git push -u origin HEAD
git checkout prerelease
git merge --ff-only <branch>     # 或 --no-ff，保留记录
git push origin prerelease
```

> 若 push 失败（无凭据/网络），本地 merge 仍可进行，并报告；不得因此改 main。
> 台账里**没有** `pushed` 这个字段（`scripts/check_evidence.py:74-75` 的 `REQUIRED` 与
> 全部历史行里零命中），想留痕就写进 `notes`（`record_ledger.py --notes`，自由文本），
> 不要往行里塞 schema 外的键。

合入后立刻复验：

```bash
pytest -q
python benchmarks/check_accuracy.py --repo . --golden benchmarks/golden/golden.json --out /tmp/accuracy.json
```

---

## 7. 记录与趋势（P7，≤1min）

```bash
# 1) 先落台账行。顺序不能反：没有行，第 3 步会直接拒绝
python scripts/record_ledger.py --comparison <comparison.json> --run-id <run_id> \
  --branch <branch> --proposal-id <id> --agent agent1 \
  --tl-approval APPROVED:<id> --tl-signoff SIGNED:<id> \
  --decision <accepted|rejected> --reason "<一句话>"
python scripts/check_evidence.py          # 只读；非零则先修证据
python scripts/prelease_publish.py --run-id <run_id>
git add -A
git commit -m "chore(bench): record cycle <run_id>"
git push origin prerelease
python scripts/cycle_guard.py release --run-id <run_id>
```

`record_ledger.py` 的 `--comparison` 是**必填**，`kind` 也是从那份比较记录里读的
（`scripts/record_ledger.py:121-122`），所以它只能写有门禁的轮。跑不出 `comparison.json` 的轮
（文档 / 测试 / 基建）没有东西可传，这一行必须按 `RELEASE_STANDARD.md` §10 的字段形状**手写**到
`benchmarks/ledger/<run_id>.json`——本仓库全部 `kind: no_gate` 行都是这么来的。这一步漏掉的代价是
下一步直接失败：`prelease_publish.py --run-id <run_id>` 会打印
`no ledger file at benchmarks/ledger/<run_id>.json（本轮可能未记账）` 然后
`refusing to publish: ... its ledger row is missing`，什么都不产出。

`prelease_publish.py` 一条命令重建所有**派生**产物：版本快照、`results/gate_registry.json`
与 `GATE_REGISTRY.md`、`PERF_TREND.md` + `figs/*.svg`、看板 `results/dashboard/`。

不要手写 `git add <枚举路径>`：登记表与看板同属派生物，漏掉任何一个，
`python scripts/prelease_publish.py --check` 都会以 exit 1 报 `stale: <path>` 并指名文件。
`--check` 全程只读（看板渲染到临时目录、登记表只在内存里重建），可以在任意分支上跑。

### 7.2 `check_evidence.py` 那个 `WARNINGS:` 数字是什么

判定只看 `ERRORS: 0 ... new` 与 `RESULT: PASS`；同一行尾部的 `WARNINGS: N` 在此前的 `docs/` 里
完全没有解释，于是每轮只能靠"和上一轮的 N 一样"来判断自己有没有引入新问题。这个用法不可靠，
因为它既没说明 N 的构成，也没说明 N 只会涨。**计数规则**：报告里每条警告都带一个规则 id，把
`WARN  <rule-id>` 抓出来分组计数即可复现

```bash
python scripts/check_evidence.py | grep -oE 'WARN  [A-Za-z0-9_-]+' | awk '{print $2}' | sort | uniq -c | sort -rn
```

本轮（`193249`）实测 394 条由 **30** 个规则组成，前五名合计 291 条（74%）：
`A57-new-test-file-missing` 126、`A56-landed-commit-unresolvable` 69、`A50-changed-file-missing` 42、
`A58-new-test-name-absent` 33、`A61-perf-claim-unbacked` 21；剩下 25 个规则合计 103 条，其中较大的
是 `A52-ledger-artifact-decision` 20、`A60-accuracy-claim-unbacked` 19、`A227-gate-pytest-coverage` 13。
这些绝大多数是**历史不可改行**的告诫（台账行 append-only、产物目录已归档），所以 N 只会随新行增加，
不会因为修好某条而降：本会话内它就从 393 涨到 394。**于是别拿 N 的绝对值当门禁，拿每个规则的条数当
门禁**——同样的 394 完全可以是 A57 少 2 条、A60 多 2 条；反过来 A52 从 18 变 20 只是又归档了两行，
不是本轮引入的回归。而且 `WARN` 不参与 baselining：`scripts/check_evidence.py:30796-30798` 只对
`level == "ERROR"` 的那些算 `baselined`/`new`，`WARNINGS:` 就是"非 ERROR 的条目数"，一个计数，
不是一份基线。判断"我这一轮有没有引入新警告"只有两条路：跑前记一份 per-rule 计数再 diff，
或者逐条看报告里本轮 run_id 的那些行（报告按 `cycle` 排序，本轮的条目总在最后）。

### 7.1 push 之后必须验"真的落地了"

上面那段序列停在 `git push origin prerelease`，但 **push 成功不等于发布落地**：
`python scripts/check_release_state.py`（默认 `--ref origin/prerelease`）才是 go/no-go，
而它在 `docs/` 里此前一次都没被提起过。它的用法是**两段式**：

- push **之前**跑，它会以 exit 1 报
  `origin/prerelease lacks benchmarks/ledger/<run_id>.json -- publish push not landed yet?`
  （`scripts/check_release_state.py:216-217`）——这是"可以 push 了"的信号，不是错误；
- push **之后**再跑，要的是 `"ok": true` 与 `"problems": []`。若此时报
  `origin/prerelease dashboard accepted=<remote> is stale vs local <printed>`（`:219-220`），
  说明 commit 到了但派生看板没跟上——正是上一段 `--check` 想防的那种漏提交。

它做的是**重新推导**而不是相信行里的数：用 `benchmarks/make_dashboard.py` 的 `accepted_cycle`
重算 in-accepted 集合与累计链，再和 `versions/vNNN/manifest.json`、看板 summary、以及
`origin/prerelease` 上的同名文件逐一比；`perf_index` 还会从该行自己的 `metrics` 按门禁公式
（几何平均三个 case 比值）重算一遍，`accuracy` 要 12/12 的干净横扫。所以它证明的是"各产物彼此
一致"，不是"数字为真"——同源生成的产物可以一起被改得自洽（模块 docstring `:1-24` 把这条边界
写明了）。它全程只读，可以在任意分支上跑（报告里回显当前 `branch`，只报不断言）。

一个坑：`--run-id` **不填**时取的是 `benchmarks/ledger/` 里 `created_at` 最大的那一行
（`:112-116`），不是"你刚记的这轮"，也不是 run id 最大的那轮。本仓常态是多个 actor 交错推，
`created_at` 相同的行也可能出现，所以想验本轮就显式传 `--run-id <run_id>`；不传时先看报告里的
`"run_id"` 到底是哪一轮再下结论。`--ref` 读不到远程时会报
`cannot read origin/prerelease (git fetch first)`（`:215`），先 fetch 再跑。

给用户一行汇报（格式见 `TEAM_PROTOCOL.md` §7）。

---

### 7.3 `check_evidence.py` 第一行的 `scanned / skipped / frozen_at` 是什么

每份报告开头都会打一行

```text
scanned 755 evidence dir(s); skipped 0 pre-None dir(s); baseline frozen_at=None
```

（`scripts/check_evidence.py:29973-29974`）。三个数字此前在 `docs/` 里没有解释，容易被当成
"扫漏了"或"基线没加载"的故障信号，其实默认调用下它们就是这三个值：

- **`scanned`**：真正参与检查的证据目录数，默认是所有 `benchmarks/results/gates/*` 里带
  `gate.json` 的目录（本轮 `194116` 实测 755）。它只随归档增加而增加，和本轮无关的旧目录也会算进去，
  所以不要用它的变化来证明"我这轮产出被扫到了"——那要看报告里本轮 `run_id` 的条目。
- **`skipped N pre-<CYCLE>`**：被 `--since CYCLE` 挡掉的目录数，过滤发生在 `:29395-29396`
  （`cyc < since` 就 `skipped += 1` 并跳过）。`--since` 的 help 是 "only check cycles >= CYCLE"
  （`:29419`），默认 `None`，于是**一个都不过滤**，`skipped` 恒为 0，而 `<CYCLE>` 那格直接打印
  未设置的 `None`：`pre-None` 是 f-string 把 `a.since` 插进去的结果，不是目录名、也不是缺省值坏了。
  实测 `--since 194000` 得到 `scanned 155 ... skipped 640 pre-194000`，两个数相加正是默认的 755。
- **`baseline frozen_at=<F>`**：`--baseline`（`:29420`，默认 `BASELINE` =
  `scripts/evidence_baseline.json`，`:81`）指向的"祖父母名单"。取值来自 `load_baseline`
  （`:28504-28515`）：路径不存在时返回 `(set(), "none")`，否则返回 `known` 集合加上
  `str(b.get("frozen_at", ""))`。**仓库里这份文件是空基线**：`"frozen_at": null, "known": []`，
  于是 JSON 的 `null` → Python `None` → `str()` → 汇总行里的字面量 `None`。这是设计好的空名单
  （文件内 `_doc` 写明"Empty on purpose"、"Warnings are never listed"），不是加载失败；
  而 `--baseline` 指向一个不存在的路径时这一格是 `frozen_at=none`（小写、无日期，`:28505`）——
  空基线与"路径写错"在汇总行里并不难分辨，前者是 `None`，后者是 `none`。
- **只有 ERROR 能被基线吸收**：`scripts/check_evidence.py:30796-30798` 只对 `level == "ERROR"`
  的条目算 `baselined`/`new`，`WARNINGS:` 那个数永远不受 `known` 影响（见 §7.2）。
- 两类 finding 刻意不可被吸收：`cycle` 段为 `-` 的整档归档类（`A9-nothing-scanned` 等）在
  `:28507-28514` 被过滤掉；而条目 cycle 晚于 `frozen_at` 的会自己报成
  `Z1-baseline-freeze` ERROR（`:29409-29412`）。注意 `frozen` 为空/`None` 时这个冻结判断是关的，
  也就是说"往空基线里加条目"在机制上并不被阻止，只被文件内 `_doc` 的约定阻止——所以别把
  `frozen_at=None` 读成"基线已冻结在最初时刻"。

### 7.4 `prelease_publish.py` 首行的 `累计 X×` 是什么

`prelease_publish.py --run-id <id>` 打完变更清单后会打一行摘要（`scripts/prelease_publish.py:615-631`），
当前是

```text
cycles 832 · accepted 11 · measured 781 · 累计 2.837×
```

`cycles` / `accepted` / `measured` 都好懂，`累计 X×` 在 `docs/` 里一次都没出现过（`grep -c cumulative docs/*.md`
为 0），而它恰好最容易被当成"相对 main 的整体加速比"写进汇报。**它不是。**
定义只有一处：`benchmarks/make_dashboard.py:56-65` 的 `CHAIN_LABEL`/`CHAIN_NOTE` 与 `:255-260` 的累乘——
对 `load_cycles()` 判定的每一个 accepted 行把该行的 `perf_index` 乘进去，其余行（rejected / timeout /
no_gate）只是**沿用**上一个值，不除也不减。于是 832 行里只有 11 个 accepted 行真正参与乘法，
`cumulative` 只有 11 个不同取值（其余 821 行是同一个数重复），并且它单调不减：被拒的轮次不会把链拉回去。
`accepted` 的判定用的是 `accepted_cycle()`（canonical），不是台账行里自报的 `decision` 字段；两者不一致的行
`check_release_state.py:135-136` 会收进 `bogus` 并由 `:204` 报出。

"非端到端"是这套机制的既有结论，不是本轮推断：每次 gate 的 ABBA 比值都是**当轮**对**当时**的 `prerelease`
测的，八次不同 session 的比值连乘并不等于"最初基线 → 今天 tip"的一次 A/B。仓库里唯一一次端点实测是
`gates/204001/no_gate.json` 的 `endpoint_ab`：`bc0da9d8` → `b5cb80b`，同轮 4 轮比值中位数 2.0111、
偏置校正 2.0031、95% CI 1.903–2.107、精度 12/12，结论写得很直白——真实端到端是 **2.01×**，
链乘把它高估约 5%（约一个 accept gate 的选择性膨胀）。这句提醒以 `CHAIN_NOTE` 的形式出现在
vNNN bundle（`scripts/version_snapshot.py:414`）和看板 KPI 上，并被 `tests/test_chain_label.py`
的 5 个用例钉住（尤其 `test_dashboard_kpi_is_labelled_as_a_chain_not_as_a_speedup`），
**但 publish 这行摘要只打裸的 `累计 2.837×`，不带任何标注**——所以引用这行时必须自己补上"非端到端"。

同一个数还会以另外两个名字出现，三者必须一致，否则是 ERROR 而不是措辞问题：
vNNN `manifest.json` 的 `cumulative`（`check_release_state.py:231-235` 用重算链比对）、
看板 `summary.cumulative`（`:211` 比对）、以及 `check_release_state.py --run-id` 输出里的
`"cumulative"`（`:134` 取 `load_cycles()` 最后一行的值）。改文档时不要顺手改 `CHAIN_NOTE` 的文字：
它被测试钉在这条实测上，改了就是测试失败。

### 7.5 `prelease_publish.py` 第二行的 sparkline 怎么读

摘要第二行长这样（`:631`）：

```text
perf_index  ▅▅▅▃▂▄▂█▃▃▄▄▅▁▃·▃▁··▃·····▃▃▄··· ... ▃▃▃▃▃▃▃▃▃▃   (0.900–1.278)
```

生成函数是 `scripts/prelease_publish.py:357-371`，字形表 `SPARK = "▁▂▃▄▅▆▇█"`（`:86`）。三个容易读错的点：

- **一格 = 一行台账，不是一版**。今天 833 行 → 833 个字符，其中只有 11 个 accepted 版本，其余是
  rejected / timeout / no_gate。所以这条"心电图"的毛刺大部分是被拒轮次，不能当成版本演进看。
  `perf_index` 为 `None` 的行打 `·`（`:366-367`）：833 行里 51 个，正好等于 `measured 782`
  之外的那部分——`·` 不是缺字符，是"这轮没有可比数值"。
- **字形是相对当前档案的 min/max 归一化**，不是绝对刻度：`:362-363` 取 `lo, hi = min, max`，
  `:369` 把 `(value-lo)/span` 线性映射到 8 个字形。于是最低的那行永远是 `▁`、最高的永远是 `█`，
  而中间行的字形会随新数据**整体重排**。实测：`sparkline([1.0, 1.1, 1.2])` 给 `▁▅█`，
  同一个函数加上一个 2.0 之后给 `▁▂▂█`——1.1 那行的数值没变，字形从 `▅` 掉到 `▂`。
  结论：**不要跨轮次比较字形**（"这轮比上轮的格子矮了"可能只是来了个新极值），
  要读绝对值就看行尾括号里的 `(min–max)`，它是非 `None` 行的实测最小/最大（`:631`）。
- **1.03 的接受线没有画出来，而且和 1.00 同格**。8 个字形平分的是"本档 0.900–1.278"这个区间，
  `1.00` 与 `1.03` 算出来都是第 2 格 `▃`（实测 `(1.0-lo)/(hi-lo)*7` 与 `(1.03-lo)/(hi-lo)*7`
  四舍五入后同为 2）——字形上完全分不出"擦线过门禁"和"没过门禁"。想判断某轮过没过只能看该行的
  `perf_index` 数值或 `accepted`，不能看高度。这也解释了为什么一条看起来"挺高"的条带里绝大多数行
  其实都没过 1.03。

### 7.6 `PERF_TREND.md` 摘要里的"最新"是最后一次 accepted，不是最后一行

`benchmarks/results/PERF_TREND.md` 的 `## 摘要` 由 `benchmarks/make_trend.py:152-167` 生成，四个数字
全部取自 `latest = accepted[-1]`（`:152`）——**最后一条 accepted 行**，而不是最后一行台账：

- 本轮实测：`accepted[-1]` 是 `033005`，它排在 835 行里的第 **316** 行，其后还有 **519** 行，
  最后一行是 `201007`（rejected）。所以摘要里的 `最新 B1 15.94 / B8 78.76 / prefill 902 ms`
  是 033005 那一轮 candidate 的当轮读数，**不是今天 tip 的吞吐**；引用时写清"最近 accepted 轮
  （033005）"，要今天的数就重新跑门禁。
- `accepted / 总轮次` 的分母是**台账行数**，不是循环数：835 行里有 103 个 `*-rN.json` 重试行（12%），
  同一 HHMMSS 的重试各占一行。`make_trend.py` 结尾打印的 `wrote ... (835 cycles)` 用的也是
  `len(entries)`，同样是行数。
- 于是三条 bullet 的措辞并不对称：第一条明说"最近 accepted"，第三条却只写"最新"。如果某个 accepted
  轮之后全是 rejected，摘要会长期停在那轮，看起来像"性能没再涨"，实际是"没有新东西合入过"。
- `#` 是台账序号（`:189` 的 `zip(xs, entries)`），既不是 run_id 也不是"第几个循环"：重试行有自己的 `#`。
- 别把这段和文件末尾的「读图规则」（`:214` 起）混为一谈：那里讲的是曲线点与累计倍数的读法，
  没有讲摘要块这几个数字取自哪一行。

### 7.7 `--decision accepted` 会被记账器拒绝（三道闸 + 两条硬错误）

`record_ledger.py` 不是"把 -m 里的话抄进 JSON"：accepted 行要过三道闸，任何一道不过就
`SystemExit`，**不写行**。顺序在 `:331-380`：

1. **引用身份**（`:331-334`）：`citation_identity_mismatch` 只对
   `benchmarks/results/gates/` 下的 comparison 生效。目录名 `gates/<parent>/` 与 `--run-id`
   不一致 → `:306` 的 `refusing to record: ... sits in gates/<parent>/, ...`；comparison 的
   `cycle` 字段与 `--run-id` 不一致 → `:310` 的 `... names cycle <c>, ...`。缺 `cycle` 字段跳过
   （24 份归档 comparison 没有），/tmp 下的 comparison 不查——A10 已经报它不在归档内。
2. **性能/精度**（`:336-344`）：`perf_ok = comparison["passed"] is True`（`:336`）、
   `accuracy_ok = accuracy_gate(comparison)`（`:337`），两者都要真，否则
   `:344 refusing to record accepted: performance or accuracy gate did not pass`。
   注意 `perf_ok` 读的是**产物自己的 `passed`**，不是 `perf_index >= min_perf_index` 重算；
   阈值一致性由 `run_gate.py` 负责，这里只信它落的 `passed`。`accuracy_gate`（`:236-271`）比
   `bool(payload.get("passed"))` 严得多：必须有 `accuracy` dict、身份匹配、`passed is True`、
   `failure_reasons` 里没有 `accuracy_failed|accuracy_missing|accuracy_unbound` 前缀、
   `config.accuracy` 不为 `False`、`total`/`exact` 是 int 且 `0 < total == exact`（`{passed:true,total:0}`
   和近似模式都过不了）、`token_agreement` 若存在必须 `1.0`、`mode in (None,"exact")`。
3. **人工签署**（`:345-346`）：`--tl-signoff` 为空 → `:346 ... missing --tl-signoff`。
   只查"有没有"，内容由 `G5_review = bool(args.tl_signoff)`（`:352`）记下；`G0_scope` 同理只看
   `--tl-approval` 是否给（`:349`），都不校验 `APPROVED:<id>` 与 `proposals.json` 是否对得上
   ——那是 `check_evidence.py` 的活。
4. **单测闸**（`:360-380`）：只读 comparison **同目录**的 `pytest.json`（`:360`）。三态
   `tests_passed`（`:154-176`）：`None` = 没评估（文件不存在、`{"passed":null,"skipped":true}`、
   零收集 `{"passed":0,"failed":0}`、看不懂的形状），`True` 只给显式 `"passed": true`，
   `False` 只给显式 `"passed": false`。`None` **合法**（`:371` 注释 "``None`` (skipped/absent) stays
   legal"），只有 `False` 拒绝：`:373-374 refusing to record accepted: unit-test gate did not pass
   (<path> says passed=false)`。读取失败（`OSError`/`ValueError`，含目录名、坏编码）也归 `None`（`:362-369`），
   不会在写行前崩掉。

**本轮实测（836 行台账）**：`gates.G1_tests` 为 `true` 619 行、`null` 215 行、`false` 2 行；
11 条 accepted 里 4 条 `true`、7 条 `null`——即"没有 `pytest.json`"从未拦住任何 accepted 行，
而 `false` 那 2 行都不是 accepted。所以 G1 在 accepted 路径上是**有闸门的三态**，不是必填项。

另外两条与 accepted 无关、但会让人以为"没写成"的硬错误：同一 `--out` 二次写入一律
`:425`（早点版本在 `:69`/`:74`）`<out> already exists; ledger entries are immutable`——
台账行不可改，要改就写新行（打回/回滚也是新行，见 §4.2 与 `RELEASE_STANDARD.md:457`）。

对 rejected/timeout 行，第 2/3/4 道闸整段跳过（判断都带 `accepted and`），所以一行 rejected
可以引一份 `passed=false` 的 comparison 而照样落账——这不是漏洞，是"失败也要留证"。

### 7.8 `check_release_state.py` 输出里的 `ahead_of_main` 是什么

`--run-id` 收尾时那段 JSON 里有 `"ahead_of_main": 1727`。它**不在任何文档里**，也不是本轮的量：

- 定义只有一行：`:192` 的 `git rev-list --count origin/main..<ref>`，`<ref>` 是 `--ref`，默认
  `origin/prerelease`（`:107`）。所以它是"prerelease 上有、`origin/main` 上没有的提交数"。
- 它**不是检查项**：只出现在 `:248` 的输出字典里，`problems` 那个列表（`:200-246` 的 `checks`）
  从不引用它。下面是 go/no-go 的只有 `"ok"` 与 `problems`，`ahead_of_main` 是信息。
- 它读的是**远端引用对**，所以依赖上次 `git fetch`：`origin/main` 停在 `882232ae`（2026-11-30）时，
  每合入一轮 prerelease 它 +1，本轮实测 1727，上一轮还是 1726。想看本地的就显式传 `--ref prerelease`，
  想看 main 自己就是 `--ref main`（0）。
- 它不是轮次数、也不是版本数：一轮可能落多个提交（台账行 + 看板 + 版本快照），重试行不额外加版本；
  v011 只有 11 个快照，ahead 却是四位数。别拿它当"落后 main 多少轮"来读。
- 真正回答"main 有没有被动过"的是 `main_touched`（台账行字段）与 `scripts/` 里对 `main` 的写操作禁令，
  不是这个计数。

### 7.9 两张 figs 的横轴/纵轴怎么读（`perf_trend.svg` / `perf_abs.svg`）

`RELEASE_STANDARD.md:314` 只说"`perf_index` 随轮次变化"，`perf_abs.svg` 连名字都没进文档
（`:316` 只写"绝对吞吐曲线（B1/B8）与 baseline 参考线"）。实际画法在 `benchmarks/make_trend.py`：

- **横轴不是轮次**：`xs = list(range(1, len(entries) + 1))`（`:109`），按**台账行**编号，
  标签却写 `xlabel="cycle #"`。重试行（`*-rN.json`）各占一个 x，所以曲线在重试处出现平台/伪台阶；
  本轮实测 838 行 → 最后一条 accepted 在 x=708，x=709..838 全是非 accepted。要对回 run_id
  只能数行（`#` 与 §7.6 同一套行序号）。
- **`perf_trend.svg` 只有两条线，且不是按 decision 分的**：绿线 = `_accepted and perf_index`
  （11 点），红线 = `not _accepted and perf_index`，标签写 `"rejected / inconclusive"`（`:123`，轴标签 `:125-126`）。
  红线里实际装着 rejected 751 + **timeout 17** + inconclusive 8——超时轮被折进了"rejected"。
  更要注意：`perf_index` 为空的行**两条线都不进**（`if ... and e.get("perf_index")`），
  本轮有 51 行这样被静默丢掉（rejected 50 + inconclusive 1），图上看不出空缺。
- **纵轴是当轮基线=1.0 的比值**（`ylabel="perf_index (same-cycle baseline = 1.0)"`），不是绝对 tok/s，
  也不是相对第一个 accepted 的累计。
- **`perf_abs.svg` 的纵轴标签写 `output tok/s`，画的却是 `decode_tok_s`**：`throughput()`（`:74-89`，`or` 在 `:89`）
  优先 `decode_tok_s`，只有老记录完全没有它时才退回 `out_tok_s`——而 `out_tok_s` 才是"output tok/s"
  那个整段墙钟口径（含 TTFT，`OPTIMIZATION_CHARTER.md:86-88` 讲了区别）。所以图上的 B8 78.76
  是 decode 口径；引用时别按标签说成"整段 output"。同一个 `or` 还有个边角：`decode_tok_s` 恰为
  `0.0` 时会因 falsy 退回 `out_tok_s`，而 0 本身是真实测量值。
- **baseline 两条线是每轮各自测的基线**（`b1_ref`/`b8_ref`），不是固定参考实现：基线抬高时
  candidate 与它的间距仍是"当轮差"，别把基线的漂移读成引擎回归。

### 7.10 看板 KPI 的三个数不是同一个来源（和 PERF_TREND 还会打架）

看板顶部六张 KPI 卡（`benchmarks/make_dashboard.py:998-1008`）与 `PERF_TREND.md` 的摘要块
（§7.6）取自**不同的行**，并且 `+x% vs #1` 的分母是整份台账的第一行：

- `B1 decode` / `B8 decode` / `prefill 512` 三张卡读的是 `summary["b1"/"b8"/"prefill_ms"]`，
  值的来源是 `measured = latest_measured(cycles)`（`:314-318`）——**从最后一行往前找，第一条
  "任一 case 有 candidate 数"的行**，不看 accepted、也不看 perf_index 是否 ≥1。本轮实测它是
  `130001`（第 373 行、**rejected**、perf_index 0.9888），于是看板写 `16.44 / 82.38 tok/s`，
  而 `PERF_TREND.md` 写 `15.94 / 78.76`（最近 accepted 033005）。同一套数据两块板差 3%/5%，
  差的正是"最近一轮"与"最近一次合入"。
- `+198.9% vs #1` / `+115.6% vs #1` / `-35.0% vs #1` 由 `delta_pct`（`:848-856`）算：
  `first = cycles[0]`（`:841`），分母是**台账第 1 行**的 candidate 值——本轮是
  `20261130-004831`（`n=1`，b1 5.50 / b8 38.21）。所以它不是"相对当轮基线"，也不是"相对
  main 或参考实现"，而是相对归档里最早那一轮的一次测量；那一轮之后基线、机器与用例都可能变过。
- 累计倍数那张卡用 `summary["cumulative"]`，理由是 `cycles[-1]["cumulative"]`（`:858`）——
  与 §7.4 的连乘同源，卡上的注脚已经是 `N 版同轮比值连乘 · 端点实测 2.01×`。
- 两张卡的口径也不对称：`合入 / 总轮次` 的分母是**行数**（§7.6 同一个坑），而 `B1/B8` 是绝对吞吐；
  同一个页面上既有"行"，也有"版"，还有"tok/s"。

引用看板数字时的规矩：`B1/B8/prefill` 必须带上 `latest_cycle` 的 run_id（dashboard.json 的
`summary.latest_cycle`），说"最近一轮（130001）的 candidate 读数"；要"最后一次合入"的数就用
`PERF_TREND.md` 并标 accepted[-1]。别把卡上的 `+198.9% vs #1` 说成"优化了 199%"——那是与第 1 行
一次测量的比值。

### 7.11 `versions/vNNN/` 里六个文件怎么读（`ledger.jsonl` 不是 JSONL）

`prelease_publish.py` 给每个 accepted 轮打一个 `benchmarks/results/versions/vNNN/`，固定六件：
`manifest.json`、`ledger.jsonl`、`metrics.csv`、`trend.json`、`dashboard.html`、`README.md`
（清单在 `scripts/version_snapshot.py:63`，A13 按字节核对 `check_evidence.py:143`）。

- **`ledger.jsonl` 不是行分隔的 JSON**：它是该轮 `benchmarks/ledger/<run_id>.json` 的**逐字节拷贝**
  （`version_snapshot.py:574` 的 `shutil.copyfile`，README 里也这么写，`:438`），所以一个文件里
  只有**一个**缩进排版的 JSON 对象。实测 11 个包全是 1 个对象，行数 204–343（v011 有 343 行）。
  于是 `wc -l` 不是行数、`for line in open(...)` 一定 `JSONDecodeError`：整份 `json.load` 才读得动，
  `cmp` 原行返回一致。
- **`manifest.json` 的 `cycle` 是按 `created_at` 排序的名次，不是版本序号**：v011 的 `cycle` 是
  316，即它在 894 行账本里按时间排第 316（按文件名排是第 134——文件名顺序不能当序号，
  见 §7.65）；`n`/版本号是另一套编号（§7.6 同一个坑）。
- **`accuracy` 是字符串 `"12/12"`**（11/11 个包都如此），不是 `{exact,total}`；`agent` 在 11 个包
  里全是空字符串，`reason` 也可能为空——要看是谁批准的，得回 ledger 行或 `proposals_decision.json`。
- **`perf_index` 是三个 case 比值的几何平均**（`RELEASE_STANDARD.md:300`），所以一个版本可以在
  B8 上**回退**却仍然 accepted：v011 的 `perf_index` 1.0995、`decode_b8` 比值 **0.9808**
  （78.76 vs 基线 80.30），靠 prefill 1.2837 拉起来。11 个 accepted 版本里有 3 个（v002 0.9807、
  v005 0.9804、v011 0.9808）B8 比值 <1。**"最近 accepted 的 B8 78.76"本身就是一次 B8 回退**，
  引用时别说成"B8 涨到 78.76"。
- `metrics.csv` 七列 `case,label,unit,baseline,candidate,ratio_vs_baseline,note`，prefill 那行
  `unit=ms`、`note=lower_is_better`，比值的"大于 1 才算好"只对 tok/s 那两行成立。

### 7.12 `RESULTS.md` / `summary.csv` 是 2026-11-29 的冻结场景表，不是今天的吞吐

`benchmarks/results/RESULTS.md` 在三部文档里出现（`RELEASE_STANDARD.md:156` 只警告"别拿今天的
candidate 比昨天 RESULTS.md 里的 baseline"；`SCHEDULED_CYCLE_PROMPT.md:195`、`TEAM_PROTOCOL.md:66`
是嵌入与格式引用），但它是 `make_report.py` 从
`benchmarks/results/summary.csv` 渲染出来的**场景表**，不是台账的派生：

- 它自己第 21 行就写着来源：`代码版本：非 git 工作副本 @ 2026-11-29T21:42:55+0800`——
  即这份表来自 11 月 29 日的一个**非 git 工作副本**；文件本身最后一次提交是 `6f6b900a`
  （2026-12-01）。`summary.csv` 只有 20 行（S1–S3、8 线程），最新一行仍是 `status=ok`。
- 口径不同：表里的 `5.52` 是 `out_tok_s`（整段墙钟、含 TTFT），而看板/趋势给的 `78.76` 是
  `decode_b8` 的 `decode_tok_s`（从首个 token 起算，§7.9 讲过这两个不是一回事）。把
  `RESULTS.md` 的 S1 数当"今天的 B1 吞吐"会差出量级。
- **没有规则要求它与台账同步**：`A88` 只是拿当前 tree 的 `summary.csv`/`hw.json` 重渲染一遍
  再比（`scripts/check_evidence.py:9195`），管的是"报告与它自己的表一致"，不是"表与最新台账一致"。
  所以 `summary.csv` 可以一直停在 11-29，`RESULTS.md` 依旧每次重渲染都绿。
- 引用规矩：写"S1/S2/S3 场景（`summary.csv`，2026-11-29 快照，out_tok_s 口径）"；
  台账号要写 run_id（§7.6/§7.10），别把两张表混着引。

### 7.13 `manifest.json` 的字段集在增长：11 个已发布包都是 22 键

`version_snapshot.py` 当前写的 manifest 有 26 个键，而 archive 里 11 个包（v001–v011）**都是 22 键**：
比现在的 writer 少 `candidate_sha_full`、`baseline_sha_full`（`:529-530`）与 `reason_chars`、
`reason_truncated`（`:537-538`）。

- 少这四个不是缺数据，是**新增字段**：`candidate_sha`/`baseline_sha` 只有 8 位短 sha，
  两份同时落在字典里（`:527-533` 的注释），`reason` 也有长度上限，所以后加的是"更长的身份/原文"。
- 校验器对它们**是可选的**：`check_evidence.py:1094-1097` 明写 "The eleven v001-v011 bundles
  predate the key and are skipped, not accused"，`:1141-1147` 对 `reason_chars`/`reason_truncated`
  也是 `if key in manifest` 才比。所以你**不能**靠这四个键判断一个包是不是后来重打的，也不能
  因为老包没有就判它红。
- 反向的坑：用现在的 writer 重打一个包会多出 4 个键；如果拿老包当黄金样本做字节比对，
  差异来自字段集而不是数据。要比就比 `perf_index`/`cases`/`cumulative` 这些 22 键里都有的标量
  （§7.11 的几何平均关系同样只在这些键上成立）。
- 现场核对：`python -c "import json;print(len(json.load(open('benchmarks/results/versions/v011/manifest.json'))))"`
  → 22；把上面四个键加进去才对得上 `:523-544` 的字典。

### 7.14 `release:` 主题有两种形态，075006 的落地普查只认第一种

`benchmarks/results/gates/075006/nonperf_landing_inventory.py` 的关联逻辑是
`git log --format=%h\t%s prerelease`（`:24-25`）→ 每行取主题（`:27-30`）：

    m = re.match(r"release: (\S+)", subj)      # :28
    by_run.setdefault(m.group(1), []).append((sha, subj))

也就是把主题里**第一个词**当 run_id，再拿它去 join `benchmarks/ledger/<run_id>.json`（`:38`、`:43`）。
但 prerelease 上的 `release:` 提交有两种形态：

| 形态 | 例 | 今天条数 |
| --- | --- | --- |
| `release: <run_id> <摘要> (rejected cycle, no gate)` | `c71cb77b` → `161533` | 13 |
| `release: land <run_id> <摘要> (rejected cycle, no gate)` | `998f4424` → `135205` | 3 |

第二种被 `:28` 读成 run_id=`land`，三条提交塌进同一个键，而台账里没有 `land.json`，于是
`by_run.get(run, [])`（`:43`）对这三轮恒为空——它们在普查结果里彻底不出现，连
`summary.rows_with_release_commit` 也少 3。实测：`prerelease` 1735 条提交里有 **16 条 `release:` 提交**（普通形态 13 条 + `land` 形态 3 条，
共 16 个真实 run_id）；普通形态关联到 13 行 ledger（其中 12 行改到计时路径），`land` 形态一行也没
关联上。

漏掉的三轮中有两轮真的改了计时路径，所以 `docs/PROPOSAL_NON_PERF_LANDING.md` §1 的表格少了两行：

| run | 提交 | 改到的源码 | ledger |
| --- | --- | --- | --- |
| 135205 | `998f4424` | `mini_vllm/layers/sampler.py` | 无 kind / rejected（`reason` 160 字符） |
| 140001 | `06c636aa` | `mini_vllm/engine/model_runner.py` | 无 kind / rejected（`reason` 203 字符） |

第三轮 `141216`（`b2668c48`）只动 docs 与派生产物，不算源码落地。按两种形态一起数，
“不烧门禁就改源码”的存量是 **14 次**（不是 12），`kind` 缺失的是 **5 行**
（`135205`/`140001`/`141216`/`142146`/`143001`），不是 2 行。

还有第二个分母陷阱：`summary.ledger_rows_scanned` 不是台账行数。脚本先跳过所有门禁行
（`:39-41` 的 `if kind == "gate_comparison": continue`），所以今天 843 个 ledger 文件里它只数
**783** 行（差额 60 行是 `kind: gate_comparison`）。引用该文件的三个数字时必须同时说明
「哪一天的快照」和「分母是非门禁行」。

复现时把 `:28` 换成 `re.match(r"release: (?:land )?(\S+)", subj)` 即可；**不要**重跑原脚本覆盖
已归档的 `nonperf_landing_inventory.json`（`json.dump` 直接写回该路径，见脚本末尾）。

### 7.15 `era` 是唯一的 `reason` 空值检查，32 个 gate 目录在它之外

`check_evidence.py` 的必填字段族（A3/A4/A5）挂在 `era` 上（`:224-225`）：

    schema_era = "cycle" in d or "test_suite" in d
    era = modern or schema_era

`modern` 是 `is_modern(cyc)`（`:168-177`，只认数字且 `>= GEN2` 的目录名），`schema_era` 是两个键
**是否出现**。两者都不成立时 `:235-241` 整块跳过，其中 `:237-238` 的 `A4-reason` 是仓库里**唯一**
检查 `reason` 是否为空的规则（`reason` 为空 → ERROR）。

对 `benchmarks/results/gates/` 的普查（今天）：809 个目录、768 个有 `no_gate.json`/`gate.json`，
其中 `schema_era` 为真 736 个、**假 32 个**（`110009` … `175001`，与
`docs/PROPOSAL_NON_PERF_LANDING.md` §2 的条数一致）。这 32 个里有 **9 个 `reason` 确实是空串**：

    110009 113036 114011 115006 125347 130009 131730 133419 135205

即 A4 本会对这 9 条报 ERROR，只是 `era` 把它们整条豁免了。补代际覆盖时的目标不是“32 个可能有问题”，
而是“32 个里有 9 个已经是坏记录”。

一处需要更正该提案：它把 `144001` 当作「`no_gate.json` 的 `reason` 为空」的例子，实测相反——
`benchmarks/results/gates/144001/no_gate.json` 有 12 个键且 `reason` 非空（以
`No perf variable: all four lanes are st...` 开头），它缺的只是 `cycle`/`test_suite` 两个键；
**空 `reason` 在 `benchmarks/ledger/144001.json` 里**（长度 0）。A4 读的是 gate 产物
（`:236` 打开的就是 `no_gate.json`/`gate.json`），所以即使去掉 `era` 豁免，A4 也抓不到那一条——
ledger 行的 `reason` 空值需要另一条规则（对照 9 个空 reason 目录：它们的 ledger 行 `reason` 长度
分别是 389/167/162/222/412/371/305/171/160，全是反过来的方向）。

计数规则：目录名 `>= GEN2` 与否按字符串比较（`is_modern` 只先要求 `.isdigit()`），所以
`002252` 这类跨午夜 id 会被判为“非现代”；这正是 `schema_era` 存在的原因，引用计数时不要只用
`is_modern` 复核。

### 7.16 `reason` 在写入端、台账、版本快照三层都是可选的

上一节说明了 `A4-reason` 只检查 **gate 产物**。同一条字段在另外三层没有任何约束：

1. **写入端**：`scripts/record_ledger.py` 的参数表里 `--reason` 与 `--notes` 都写在可选组
   （用法行的方括号即 `[--reason REASON] [--notes NOTES]`），空串合法；
2. **台账行**：`benchmarks/ledger/*.json` 的 `reason` 原样落盘；
3. **版本快照**：`benchmarks/results/versions/vNNN/manifest.json` 的 `reason` 是台账行的副本。

普查今天 845 行台账：`reason` 为空（`str(x or "").strip() == ""`）的有 **100 行**——95 行
`no_gate`/`rejected`、1 行 `no_gate`/`timeout`（`015003`）、3 行 `gate_comparison`
（`033005` accepted、`125002`、`130001` rejected）、1 行无 `kind`（`143001`）。这 100 行里只有
**7 行**的 `notes` 非空，也就是说 **93 行既没有 `reason` 也没有 `notes`**，从台账读不出它为什么被拒。

唯一被接受的空 `reason` 行是 `033005`——它就是 v011 那一轮的台账行：`reason` 长度 0，
解释全在 `notes`（595 字符）。这个空值顺着 `version_snapshot.py` 的复制进了
`benchmarks/results/versions/v011/manifest.json`：11 个版本里只有 v011 的 `reason` 长度为 **0**
（其余 16/127/139/229/261/273/280/145/178/600），而 v010 正好是 **600**——就是
`check_evidence.py:1125-1128` 注释里说的“裸切片到 600 字符、没有任何截断标记”。

于是 `A13` 的 reason 家族对 v011 是**空转**（`:1131-1143`）：`row_reason = row["reason"] = ""`、
`frozen_reason = manifest["reason"] = ""`，`"".startswith("")` 恒为真，而
`reason_chars`/`reason_truncated` 两个键在 11 个 manifest 里都不存在（见 §7.13），所以连
“是否被截断”都无从比较。结论：目前全仓唯一会拦住空 `reason` 的检查在 gate 产物上，而
“最新一次发布为什么发”这件事，台账与版本快照都没记。

写这一节时踩到的坑：在脚本名旁边写帮助开关（两个连字符加 help）会被 `check_evidence.py` 的
`A198-doc-cli-flag` 当成“给那个脚本引用了它没定义的参数”而报一条 WARN（本轮实测 395→396，去掉该字样后
回到 395）。描述某脚本的可选参数时，别把帮助开关写进正文。

计数规则：`reason` 为空按 `str(x or "").strip()` 判定（键缺失与 `""` 同罪）；统计“多少行说不出
理由”时必须把 `notes` 一起数，否则会把 7 行有 `notes` 的记录算成哑行。

### 7.17 `ledger_cycles` 是台账文件数，103 条 `-r2` 重记账被算成独立周期

`scripts/check_release_state.py:112` 用**文件名**建索引：

    entries = {p.stem: load(p) for p in sorted(ledger.glob("*.json"))}

`:246` 打印的 `"ledger_cycles": len(entries)` 因此是文件数。重记账的行存成 `<run_id>-r2.json`，
stem 不同，于是同一个周期被数了两次：今天 846 个文件里 **103 个是 `*-r*` 重记账**（103 个基行文件
全部还在），真实周期数是 **743**，不是 846。`--run-id <base>`（`:113` `entries.get(run_id)`）取的是
**基行**，重记账的判决永远不会替换它。

103 对里有 **5 对判决不一致**（基行 → 重记账）：

| run | 基行 | `-r2` |
| --- | --- | --- |
| `000002` | inconclusive（12-03 00:04） | rejected（12-06 00:02） |
| `122004` | rejected（12-04 12:22） | timeout（12-06 12:26） |
| `130001` | rejected（12-03 13:06，perf_index 0.98876） | timeout（12-04 13:02） |
| `172002` | **accepted**（11-30 17:26，perf_index 1.043554） | rejected / no_gate（12-04 17:21） |
| `212002` | rejected（11-30 21:23） | timeout（12-04 21:26） |

所以“172002 的判决是什么”取决于打开哪个文件：基行是一个带 perf_index 的 accepted
`gate_comparison`，四天后同一 run 的重记账是 `no_gate`/rejected。任何按 run_id 回溯结论的检查都必须
先看 `<base>-r*.json` 是否存在，否则会读到被取代的那一版。更具体地说：`172002` 正是 **v008** 的
`run_id`（`benchmarks/results/versions/v008/manifest.json` 的 `run_id` 就是 `172002`，其 `perf_index`
1.043554 与基行一致），所以 v008 的定版行旁边躺着一份说同一轮 `rejected`/`no_gate` 的重记账——
`versions/v008` 与 11 个版本的链都没有受影响（`check_release_state.py` 用的是基行），但任何只按
run_id 清点判决的读者会看到两行相反的结论。

计数规则：周期数按 **stem 不含 `-r`** 的文件数；`ledger_cycles` 报的是文件数，引用它时要说明它
含 103 条重记账。`entries` 的键是文件名而不是行内 `run_id`，两者今天恰好一致（846 = 846，无重复
run_id），但命名规则一变就会分叉。

### 7.18 台账的“不可变”只判文件名：`--run-id <base>-r2` 就能再记一行

`scripts/record_ledger.py` 的写入路径由 run_id 拼出（`:422`）：

    out = Path(args.out_dir) / f"{args.run_id}.json"
    ...
    if out.exists():
        raise SystemExit(f"{out} already exists; ledger entries are immutable")

也就是说“不可变”挂在**文件名**上，不是行内 `run_id`、不是周期号。传
`--run-id 221009-r2` 时 `out` 是个新路径，检查通过，同一周期就有了第二行——这正是 §7.17 那 103 个
`*-r*.json` 的来源。

实测：103 个 `*-r*.json`，其中 **`-r2` 80 个、`-r3` 19 个、`-r4` 4 个**（最多重记到第四代）；
103 个文件的 `run_id` 全部等于各自的 stem（不是被重记周期的 id），103 个基行文件也全部还在。
所以“拒绝重记账”这条规则只挡住**同名**重跑，挡不住改名重跑，§7.17 里 5 对相反判决就是它的产物。

一处连带要留意：`check_release_state.py:113` 在不传 `--run-id` 时用
`max(entries, key=lambda k: entries[k].get("created_at") or "")` 选“最新周期”。重记账的
`created_at` 必然晚于它的基行，而它的 id 是 `233002-r2` 这种非周期串——只要最近一次写入是重记账，
默认解析就会落到一个不是周期的 id 上。

计数规则：重记账按 stem 的 `-r\d+` 后缀识别；行内 `run_id` 与 stem 同形，别用 6 位数字正则去筛
“周期”，否则会把 `-r2`/`-r3` 行漏掉或把基行重复计数。

### 7.19 版本快照里的 `cycle` 是 `created_at` 排名，不是文件序

`versions/vNNN/manifest.json` 的 `cycle` 来自 `version_snapshot.py:519` 的 `cycle["n"]`，而 `n` 由
`benchmarks/make_dashboard.py:167-171` 的 `load_cycles` 给出：

    entries.sort(key=lambda e: (e.get("created_at") or "", e.get("run_id") or e.get("_path")))
    for index, entry in enumerate(entries, start=1):

也就是**按 `created_at` 排序后的 1-based 排名**（同秒靠 `run_id` 决胜负），不是文件名顺序。两者差得很远：
今天 v001（`20261130-004831`）的文件序是 **708**，`cycle` 是 **1**；v011（`033005`）的文件序是 **112**，
`cycle` 是 **316**。11 个版本逐一核对，`cycle` 与“今日 `created_at` 排名”**11/11 全部相等**
（1/3/8/11/12/13/29/76/216/218/316），所以这个字段是稳定可复现的——前提是台账只追加。

它的脆弱点正好在排序键上：任何被**回填**的 `created_at`（或缺失后落到空串的行）都会改变它之后所有
周期的排名，而 `cycle` 是冻结在 manifest 里的，不会跟着变。`check_evidence.py` 的 `A306-ledger-timestamp`
只报“没有时区偏移”这一类问题（本仓现有 1 条），并不阻止排序键被改。要拿 `cycle` 回查台账，应当先按
`(created_at, run_id)` 重排再取第 `cycle` 行，而不是拿文件列表的第 N 个。

计数规则：`cycle` 不是周期号、不是文件名序、也不是 §7.17 的 `ledger_cycles`（文件数）；它是
`created_at` 排名，只有在“台账只追加、时间戳不乱”的前提下才等价于“第几轮”。

### 7.20 `pytest.json` 没有 schema：75 种键组合，检查器只读 4 个字段和 `new_tests`

`benchmarks/results/gates/<run>/pytest.json` 是手写的，没有任何写入方或 schema 约束它。今天 814 个门禁目录里有
796 份该文件，按 `tuple(sorted(json 顶层键))` 归并得到 **75 种键组合**，其中 29 种只出现过一次；最大的一族也只有
359 份（9 键 `baseline/command/errors/failed/new_tests/note/passed/raw/skipped`）。所以「第 2 份和第 700 份长得一样」
这个假设不成立。

但真正被代码读的字段只有 5 个，全在 `scripts/check_evidence.py` 里：

| 字段 | 读它的地方 | 出现率 |
| --- | --- | --- |
| `passed` | :339 `p.get("passed")`（E1 要求 int）、:5300 `pt.get("passed")`（A48-suite-pair） | 795/796 |
| `summary` | :364-366 `re.search(r"(\d+)\s+passed", p.get("summary"))`（E2） | 195/796 |
| `failed` / `errors` | :380-388 E4，仅在记录自称 passed 时 | 767 / 518 |
| `new_tests` | :5900-5904 A57 逐个 `::` 前段验在树上 | 458/796 |

`raw`（554 份，69.6%）只从**台账行的 `test_suite.raw`** 读（:5286 `ts.get("raw")`），`pytest.json` 自己的 `raw`
没有任何读者；`suite_size`（90 份，11.3%，含本项目每轮写的那份 6 键存根）**一处都没被读**；`note`/`baseline`/
`command`/`skipped` 同理只是给人看的。`summary` 只有 24.5% 的文件有，意味着 E2 对四分之三的文件是空转的。

还有一条更容易踩的：E0-E4 全部长在 `check_dir` 里，而 `check_dir` 在 :201-203 先把 `no_gate.json`/`gate.json`
当入口，两个都没有且 `is_modern` 为假（:168-176 要求 `cyc.isdigit() and cyc >= GEN2`）就直接 `return False`，
后面一行都不执行。今天 773 个目录带记录文件、39 个只有 `comparison.json`、2 个两者都没有；**那 39 个里有 27 份
`pytest.json` 永远进不了 E0-E4**。唯一的例外是 A57，它 :5887 直接 `os.listdir(gates)` 遍历，不看记录文件；
但它只看带 `new_tests` 列表的文件，而那 27 份存根恰好没有 `new_tests`，所以照样空转。

`gates/120804/pytest.json` 是 796 份里唯一没有 `passed` 的（4 键 `approved/lane_summary/pytest/suite`），
`E1-pytest-int` 对它永远不会触发——不是因为它合法，而是因为该目录只有 `comparison.json`，`check_dir` 在
:203 就返回了。

计数规则：「键组合」按 `tuple(sorted(顶层键))` 归并，「被读」只算在 `check_evidence.py` 里对 `pytest.json`
解析结果的取值（`check_dir` 的 `p`、A48 的 `pt`、A57 的 `d`）；写在别的文件（台账 `test_suite`）里的同名字段
不算。自己写记录时，真正有约束力的只有 `passed`（必须是 int）、`failed`/`errors` 必须为 0，
其余字段写成什么样都不会改变判定。

### 7.21 台账行只有一种写入形状，`main_touched` 是常量，59 行没有 `kind`

`scripts/record_ledger.py:377-421` 的 `entry` 字典一次写满 26 个键，值可以为 `None` 但键一定在。今天 850 份台账
按 `tuple(sorted(键))` 归并却是 **10 种形状**：26 键 767 份、**20 键 59 份**、25 键 7 份，剩下 7 种各 1-6 份。
那 59 份 20 键行缺的正是 `kind`/`model`/`gate_artifact`/`config`/`rounds`/`provenance`——它们不是这支写入方写的。

按 `kind` 分组时这个缺口会静默生效：747 个基行里 `no_gate` 628、`gate_comparison` 60、**`None` 59**。
任何“按 kind 统计 no_gate 轮数”的查询只要写了 `row.get("kind") == "no_gate"` 就会把这 59 行丢掉，
而它们同样是完整的周期记录（有 `decision`、`gates`、`perf_index`）。

`:419` 的 `"main_touched": False` 是**硬编码字面量**，不是测量：747/747 个基行（含 14 个 `timeout`、9 个
`inconclusive`）全是 `False`。所以这个字段只能证明写入方“当时以为没碰 main”，不能证明真的没碰；要验证不碰 main，
得看 `git log main..prerelease` 或分支的 `base_sha`。

另有 11 个键完全在写入方 schema 之外，只出现在手改行上：`changed_files`(10)、`tl_approved`(5)、
`tl_proposal_id`(5)、`test_suite`(4)、`timed_path_untouched`(3)、`candidate_changed_files`(3)、
`aa_sample`(2)、`changed_files_note`(2)、`errata`(2)、`loadavg`(2)、`cycle`(1)——最多的一份有 34 键。
所以“台账行有哪些字段”这个问题只能按行回答，不能按 schema 回答。

计数规则：形状按 `tuple(sorted(顶层键))` 归并，基行指去掉 `-r2`/`-r3`/`-r4` 重记账后缀的文件（747 份）；
`main_touched` 只统计值为真的行（今天 0）。

### 7.22 A74 只覆盖 3/11 个 accepted 行：`accuracy` 块的三个哈希大多没记

`check_evidence.py:7639` 的 A74 把 `accuracy.git_commit` 对回 `candidate.sha`、`accuracy.model_sha256`
对回 `model.sha256`，但它的 docstring 自己写明「a legacy row that recorded neither is skipped rather
than accused」——没有 digest 的行直接跳过。今天 11 个 accepted 基行里，**只有 3 行**（`033005`、`082254`、
`091641`）带 `mode`/`git_commit`/`model_sha256`/`golden_sha256`；另外 8 行（含首个发布 `011820` 和
`172002`）的 `accuracy` 只有 `passed/exact/total/token_agreement`，其余四个键是 `None`。

所以 A74 的实际覆盖面是 **3/11**，不是「所有 accepted 行」。值得注意的是这三行的哈希完全一致：
`model_sha256` 都是 `f47f7117…874b`，`golden_sha256` 都是 `654aaf2a…3f85`，只有 `git_commit` 不同
（`324e09d6`/`710c06d1`/`2753a9a1`）。也就是说缺的那 8 行不是跑在别的模型或别的 golden 上，而是**当时没记账**：
从行上读不出 12/12 是哪个模型、哪份 golden 判的。

读账时的规矩：不要拿「accepted 行数 = 11」当成 A74 验证过的样本数；要说得清覆盖，得先数带 digest 的行。
要补也只能补新行（台账只追加），历史 8 行无法补齐——这也是为什么不把这件事写成 error。

计数规则：accepted 基行 = `decision=="accepted"` 且文件名不带 `-r2`/`-r3`/`-r4`；「带 digest」指
`accuracy.mode`、`accuracy.git_commit`、`accuracy.model_sha256`、`accuracy.golden_sha256` 四个键都非空。

### 7.23 `-rN` 不是「同一轮重记账」：103 对全是跨天撞号

`cycle_guard.py:354-371` 的 `resolve_run_id` 拿 `time.strftime("%H%M%S")` 当基号——**只有时分秒，没有日期**：
后缀从 1 往上试，只有当 `archive_taken()`（台账或 `gates/` 目录已存在，:341-350）为假、分支也不存在时才接受，
否则拼成 `-rN`。所以每天同一个 HHMMSS 都会撞上历史上某天的那一轮。

今天就是活例：23:10:01 的钟表号是 `231008`，但 `benchmarks/ledger/231008.json` 是 2026-12-02 那一轮
（`56d4d46e`，created_at `2026-12-02T23:18:26+0800`），于是 guard 直接给出 `231008-r2`。
两个 `231008` 相差 5 天，是完全不同的两轮。

全档案 103 对 `X` / `X-rN` 里，**同日 0 对、跨天 103 对**。也就是说后缀在档案里几乎总是「这个号被别的日期占了」，
而不是「同一轮被记了两次」。§7.17 的计数规则（按 `-r\d+` 识别重记账文件）用来数文件仍然对，但**不能把它读成
「同一轮的两份记录」**：`X` 与 `X-r2` 的 `created_at` 日期不同才是常态。之前被当成「自相矛盾的重记账对」的
`000002`、`122004`、`130001`、`172002`、`212002`，按日期看都是不同天的两轮，矛盾不存在。

事后想区分是撞号还是显式重记账也没依据：`.orchestrator/cycle.lock/owner.json` 只记最终的 `run_id`，
不记 `base_run_id`，所以「加了后缀」这件事在收据里不留痕。要判断只能反推——看基号的台账 `created_at` 是哪一天。

计数规则：一对 = 一个不带 `-rN` 的基号加上它的所有 `X-rN` 兄弟；「同日」指两者 `created_at` 的前 10 个字符相同。

### 7.24 `gates` 的七个方块里，两个是命令行字符串，一个是常量

`record_ledger.py:348-355` 一次写满 G0-G6，749 个基行无一例外（键集合 749/749 完全一致，与 §7.21 的 10 种行形状
形成对照）。但这七格里真正被算出来的只有 G2/G3/G4：

| 门 | 来源 | 今日分布（749 基行） |
| --- | --- | --- |
| G0_scope | `bool(args.tl_approval)` :349——只问字符串非空 | True 676 / False 73 |
| G1_tests | `None` :350，只有传了 `pytest.json` 才填 :357-360 | True 549 / None 198 / False 2 |
| G2_accuracy | `accuracy_ok` :351 | True 114 / False 634 / None 1 |
| G3_performance | `perf_ok` :352 | True 11 / False 737 / None 1 |
| G4_reproducibility | `reproducibility(comparison)` :353 | None 638 / True 82 / False 29 |
| G5_review | `bool(args.tl_signoff)`，且非 accepted 强制 False :354 | True 46 / False 703 |
| G6_merge | **字面量 `False`** :355 | False 749 |

所以 G0 不是「范围评审通过」，G5 不是「评审通过」，它们只是「调用方把 `--tl-approval` / `--tl-signoff` 传了个
非空字符串」；真正的把关在 A18 对 artifact 与记录的比对里。**G6 永远是 False**：749 个基行（含 11 个 accepted）
没有一个写过 True，因为它压根不是算出来的——拿它当「是否合入」的证据会得出「从来没有合入过」的错误结论，
验证合入要看 `check_release_state.py` 的 `ahead_of_main` 或 `git log main..prerelease`。

顺带一个可核对的巧合：G3_performance=True 恰好 11 行、G2_accuracy=True 114 行，accepted 也是 11——G3 与
accepted 一一对应，G2 却能单独通过（114-11=103 行精度过了但没发布），说明精度门不是发布门。

计数规则：只在无 `-rN` 后缀的基行上统计；每个门的取值只有 `True`/`False`/`None` 三种，`None` 表示没评估。

### 7.25 `failure_reasons` 是自由文本，但有一支 arm 按固定形状回读它

`failure_reasons` 没有枚举：750 个基行里 115 行非空（15.3%），共 **184 种不同字符串**，列表长度 49 行只有 1 条、
31 行 2 条、19 行 3 条，最长 9 条。取值三种形态混在一起——裸 token（`construction_timeout` 12 次、
`no_approved_proposal` 7、`gate_not_run` 7）、`key=value` 断言（`perf_index=0.995<1.03`，同形状的还有
`decode_b1_regressed:0.971`）、以及整句散文（`no_gate_burned: no approved single-variable proposal could reach
perf_index>=1.03 within the 6-minute construction budget`）。所以按它分组统计必须先归一化，没有现成的枚举表。

但它并不是纯装饰：`check_evidence.py:11700` 的 `A132_REASON` 用
`perf_index=([0-9]+\.[0-9]+)<([0-9]+\.[0-9]+)` 去搜这个列表拼起来的文本，要求引用的索引等于该文件记录的
`perf_index`（按打印的小数位数容差），并且引用的阈值等于文件的 `min_perf_index`。今天 778 个 artifact 里 17 个
命中这个形状、761 个不含。**它用的是 `re.search`（:11747），只看第一处**：同一个列表里再写第二个
`perf_index=…<…` 不会被校验（现在还没有 artifact 这么写，属于潜在空档）。

写这一栏的规矩：要么写裸 token，要么写成唯一一处 `perf_index=<实际值><<门限>` 且与字段逐位一致；
不要在一个列表里堆两个数字断言，也不要写与 `perf_index` 字段不符的"大概值"——A132 会把它当矛盾报出来。

计数规则：基行 = 无 `-rN` 后缀；"不同字符串"按整条元素的 `str()` 精确计数，不做大小写或空白归一；
A132 命中数按 `gate.json`/`no_gate.json` 各算一次。

### 7.26 `rounds` 是逐轮证据，不是轮数；行级 `perf_index` 也不由它派生

写账本前要把钱包的 `rounds` 字段读对：它的名字像计数，实际是一份逐轮比值清单。

- 形状：855 行里 691 行是 `null`，60 行是**恰好 4 个 dict** 的 list（`len` 集合只有 `{4}`），
  60 行共用**同一个 8 键签名** `{round, order, start_order, decode_b8, decode_b1, prefill_512, perf_index}`
  （`scripts/run_gate.py:686-702`）。所以「`rounds` 为 4」不等于「跑了 4 轮」——
  轮数在 `config.rounds`（`:617`），默认值 4 来自 `--rounds`（`:113-114`）。
- 数值是**比值**，不是吞吐：`row[case] = case_ratio(...)`（`:698`）而
  `case_ratio` 返回 `cand/base` 的 tok/s 比、prefill 取 `base_ttft/cand_ttft`（`:451-454`）。
  把 `decode_b8` 当成 tok/s 读会得到 1.02 这种「吞吐」，那是比值。
- 逐轮 `perf_index` = 该轮三元比值的几何平均 `(b1*b8*pre)**(1/3)`（`:696-698`）：
  60/60 行逐位复现（误差 <1e-12），与 `:418` 的行级公式同形。
- **但行级 `perf_index` 不是这 4 个数的任何汇总**：60 行里等于中位数 0/60、等于均值 0/60、
  等于几何均值 0/60；落在 `[min,max]` 内也只有 55/60，与中位数最大差在 3% 量级（逐行算，不抄单个数）。
  原因是两条取样窗口不同：逐轮比值只取该轮尾部 `2*reps` 个样本（`:693-698`），
  行级比值取全部轮次池化后的中位吞吐（`:708-714` → `:405-418`）。
  越界的 5 行是这套差异的极端值，`123009` 最刺眼——行值 1.0043 **高于它 4 轮里的最高值 0.9994**，
  而 `decision` 仍是 `rejected`。换句话说：拿 `rounds` 反推行级 `perf_index` 一定失败，
  它是**溯源证据**，只能引用、不能重算，也不能用来质疑行值。
- 一致性判定另走一条路：`CONSISTENCY_RULE="median"`（`:44-48`）在 `:435-447` 对逐轮
  `perf_index` 取中位数与 1.0 比，`MIN_ROUNDS_FOR_CONSISTENCY=2`（`:47`）——
  这是「用 `rounds` 的少数正确用途」：判一致性，不判加速比。
- 相邻字段的坑：`gate_duration_s` 855 行里 756 `null`、90 float、9 int（同一量混两种类型），
  中位数 229.62s，且有 **11 行为 `0`**（`060012`/`061009`/`065006`/`070004`/`071008` …，
  全是 `rejected`）——`0` 不是「瞬时门禁」而是「未计时」，不能参与耗时统计。
- 实测快照（本轮 `python3` 直接数账本）：`perf_index` 804 float / 51 `null`；
  `rounds` 非空 60；`gate_duration_s` 0 值 11；`rounds` 越界 5。

一句话：写「轮数」引 `config.rounds`，写「每轮证据」引 `rounds[]`，写「加速比」只引行级
`perf_index`；三者互不推导。

### 7.27 `metrics: {}` 是「门禁没跑」的既成形状；`gate_duration_s==0` 不能当它的判据

写「这轮跑了门禁吗」时，两个看起来最像的判据都不是充分条件。

- 形状：856 行里 757 行 `metrics` 是 `null`，99 行是 dict；99 行里 **88 行有 3 个用例**
  （`decode_b1`/`decode_b8`/`prefill_512`，2 个键签名），**11 行是空 dict `{}`**。
  另有 11 行 `gate_duration_s == 0`，但**两者只重叠 8 行**：
  `083006`/`084008`/`100041` 是 `gate_duration_s==0` 却 `metrics: null`，
  `101004`/`102001`/`103009` 是 `metrics: {}` 却 `gate_duration_s: null`。
  所以 `0` 既不蕴含「没跑门禁」，「没跑门禁」也不蕴含 `0`。
- 那 11 行 `metrics: {}` 才是「门禁没跑」的完整签名：全部 `decision: rejected`、
  `perf_index: null`、`gate_duration_s` 三种拼写混用（`0` 7 行、`null` 3 行、`0.0` 1 行）、
  `reason`/`failure_reasons` 起手就是 `no_gate:` / `no_approved_proposal`、
  `gates.G0_scope` 为 false，且 **11/11 没有 `kind` 键**（§7.21 的 20 键收缩形态）。
  读「这轮有没有测量」看这个组合，不看单个时长字段。
- 非空 `metrics` 的内层反而很整齐：`baseline`/`candidate` 各 264 次、**同一个 9 键签名**
  （`decode_tok_s`/`out_tok_s`/`primary_tok_s`/`primary_tok_s_cv`/`primary_tok_s_values`/
  `samples`/`ttft_cv`/`ttft_p50_ms`/`ttft_values`），`samples` 只会是 8（516 次）或 6（12 次），
  从不为 0；264 个用例项里 `primary_tok_s` 与比值键**无一为 null**——`null` 只出现在
  「整块没写」的层级，不出现在「写了但没测到」的层级。
- 比值键名随用例变：decode 两例是 `ratio_tok_s`，prefill 是 `ratio_ttft_base_over_candidate`
  （`scripts/run_gate.py:712-713`），176+88 次刚好对上 88 行 × 3 例。按 `ratio_tok_s` 统一取会漏掉 prefill。
- `samples: 6` 的两行是 `010008`（`inconclusive`）和 `20261130-004831`（`accepted`）：
  8 个进程里少了 2 个仍被记为一次有效测量，`min_samples` 只要求 ≥ 阈值而不要求满 8
  （`scripts/run_gate.py:372-378`）——引用 `samples` 时要写「6/8」，不能默认 8。
  注意后者的 run-id 不是 `HHMMSS` 形状，别拿 `^\d{6}` 去断言 856 行都合规。
- 实测快照（本轮 `python3` 直接数账本）：`metrics` null 757 / 3 例 88 / 空 `{}` 11；
  `gate_duration_s==0` 11、与空 `metrics` 重叠 8；`samples` 8→516、6→12；用例项 264。

一句话：判「门禁跑没跑」用 `metrics == {}` + `perf_index: null` + `no_gate` 起手三件套，
`gate_duration_s` 只能当旁证；写 `samples` 写实际值，别默认满额。

### 7.28 写「精度 12/12」要三个字段一起看：`exact` / `total` / `passed` 单独都能骗人

`accuracy` 块是 856/857 行都有（只有 `094009` 是 `null`），但它的三个数字**互相不等价**，
引用其中一个就会把「跑过但没过」写成「过了」。

- 形状两个：现代 9 键 753 行（`exact`/`git_commit`/`golden_sha256`/`invalid_token_ids`/`mode`/
  `model_sha256`/`passed`/`token_agreement`/`total`），遗留 4 键 103 行
  （`exact`/`passed`/`token_agreement`/`total`，无 `mode`/`git_commit`/两个 sha）。
  按 `mode` 是否存在去切「新旧」会漏：`passed: true` 的 114 行里 33 行没有 `mode`。
- 取值分布：`passed` = `true` 114 / `false` 6 / `null` 736；`total == 12` 119 行；
  `exact == 12` 116 行；`token_agreement == 1.0` 116 行——**四者计数都不同**。
- 三种真实错位，全是「只引一个字段就会说错」的例子：
  - `exact == 12` 但 `passed` 是 `null`：`042613`、`044045`，两行 `decision` 都是 `rejected`；
  - `total == 12` 但 `exact` 是 `null` 且 `passed: false`：`000002`、`234625`、`235159`，三行 `inconclusive`；
  - `passed: false` 且 `total`/`exact` 全 `null`：`052008`、`060012`、`061009`。
  所以「`exact=12` ⇒ 12/12 通过」在两个 rejected 行上直接假；「`total=12` ⇒ 跑满了 12 例」
  在三个 inconclusive 行上也不等于有结果。
- 反向是干净的：11 个 `accepted` 行**全部** `passed: true` + `exact: 12` + `total: 12` 三项齐全
  （含遗留 id `20261130-004831`），没有一行只满足其一。要把「本轮精度 12/12」写进账本/摘要，
  就按 accepted 行的这个三元组写，别用 `exact` 单值。
- `mode` 只在 65 行是 `"exact"`，其余 791 行是 `null`；它标记的是判定方式而非是否跑过
  （`mode == "exact"` 而 `passed` 非 true 的行数 0，说明它一旦写了就与结果一致，但绝大多数行没写）。
- 实测快照（本轮 `python3` 直接数账本，857 行）：`accuracy` null 1；9 键 753 / 4 键 103；
  `passed` true 114 / false 6 / null 736；`total=12` 119；`exact=12` 116；`token_agreement=1.0` 116；
  `mode="exact"` 65。

一句话：账本里的「12/12」是一个三元组 `exact=12 & total=12 & passed=true`，
单看 `exact` 会收下 2 个 rejected 行，单看 `total` 会收下 3 个 inconclusive 行。

### 7.29 29 行是 A/A 门禁（两侧同 sha）：噪声底就是 1.03 门限的边际

账本里有一批「baseline 与 candidate 指向同一个 commit」的行——同码对同码，真正测的是机器噪声。
它们比任何文档都更能说明 1.03 这条线有多紧。

- 识别方式：`baseline.sha == candidate.sha`，29 行命中，**29 个不同 sha**（不是同一对重复）。
  它们在 `candidate` 块里长得和正常行一样（`sha`/`branch`/`dirty` 齐全），
  只看 `metrics`/`perf_index` 分不出来，必须比两个 sha。
- 这 29 行里 **0 行 accepted**、27 rejected、2 inconclusive——A/A 从未被当成加速比合入，
  这是账本里少见的、可以正面引用的不变量。
- 但其中 15 行仍然写下了 `perf_index`：范围 **0.9862 … 1.0316，中位数 1.0017**。
  也就是说同码对同码能测出 −1.4% 到 +3.2%。3 行 ≥1.02（`105009` 1.0290、`111224` 1.0316、
  `200739` 1.0274），**1 行 ≥1.03**（`111224`）。
- 直接后果：`perf_index ≥ 1.03` 这个判据的边际（3%）**小于本机 A/A 噪声的实测幅度（最高 3.16%）**。
  引用「某轮 perf_index=1.03x 说明有加速」时，必须同时说这是单次测量、噪声底约 ±1%~+3%，
  否则一个 1.02 的「提升」和一个 0.99 的「回退」无法区分。
  `111224` 正是反例：A/A 记 1.0316 仍被 rejected，因为同一轮还有别的失败原因。
- 配套读法：`ref` 不是常量——100 行是 `prerelease`，`104009` 记的是完整 40 位 sha，
  `20261130-004831` 记的是 `prerelease~1`（且是唯一 accepted 的例外行）。
  写「以 prerelease 为基线」时，856 行里只有 100 行这么写。
- 另两个小事实：`baseline`/`candidate` 的 102 个 dict **逐行成对**（同 102 个 run-id，
  没有只写一侧的行）；`candidate.dirty` 只有 3 行为 `true`（`114004`/`200739`/`231304`，
  全部 rejected），`commit_created` 只出现在 6 行且全为 `false`。
- 实测快照（本轮 `python3` 直接数账本，857 行）：`baseline`/`candidate` dict 各 102；
  A/A 29（accepted 0）；A/A 且有 perf_index 15，min/max/median = 0.9862/1.0316/1.0017；
  `ref` 分布 prerelease 100 / 全 sha 1 / prerelease~1 1；dirty true 3。

一句话：判「有加速」不能只看 `perf_index` 过没过 1.03，先确认这不是 A/A 行，
再承认 ±1% 到 +3% 的噪声底；29 个 A/A 行是这本账本自带的对噪声的实测。

### 7.30 摘要里那句「B8 78.76」指向的行，B8 其实是**下降**的

每轮结果行都要写 `B8 <a>→<b> tok/s`，而 78.76 这个数来自 `033005` 这一行——
恰好是 accepted 的 v011。把它当「当前 B8」引用之前，得先看清它在这一行里是什么角色。

- 全库 857 行里 **78.76 只出现一次**：`033005` 的 `metrics.decode_b8.candidate.primary_tok_s`
  = 78.7643590802359。它不是趋势值、不是中位数，就是这一行的一侧。
- 而这一行的 `decode_b8.baseline.primary_tok_s` 是 **80.30**：候选比基线**慢**，
  `ratio_tok_s` = 0.9808（与 `candidate/baseline` 完全一致）。也就是说，
  我们每轮引用的「B8 = 78.76」正是那条**解码回退 1.9%** 的测量值。
- 这一行仍然 accepted，因为 `perf_index` 是三元几何平均：
  `cbrt(1.0558 × 0.9808 × 1.2837) = 1.0995`（与行内 `perf_index` 位级一致，1e-6 内）。
  拉动它的是 **prefill TTFT 从 1157.5 ms 降到 901.6 ms（ratio 1.2837）**，
  解码两例一涨一跌互相抵消。结论：`perf_index ≥ 1.03` **不要求解码有任何提升**，
  一个 +28% 的 prefill 可以带着 −2% 的 decode_b8 一起过线。
- 因此「B8 78.76→78.76 不变」这种写法只说明「本轮没测」，不说明「当前 B8 是 78.76」。
  库里实测过 `decode_b8` 候选侧的 88 行：中位数 **79.47**、p25 70.45、p75 81.33、
  最高 83.74；**50 行高于 78.76，38 行低于它**。78.76 在分布中位数以下。
- 这一行的逐轮 `decode_b8` 比值是 1.0815 / 0.9229 / 0.9669 / 1.0121——同一轮内摆动 ±8%，
  池化后落到 0.9808。逐轮摆动幅度远大于行级差值，这也是 §7.29 那条噪声底的另一种体现。
- 引用规范：写「B8 = 78.76」时必须带上「= `033005` 候选侧，该行 `decode_b8` ratio 0.9808」，
  否则读者会以为当前解码吞吐就是 78.76 且从未回退；要描述当前水平，用 88 行的中位数 79.47，
  或干脆写「本轮未测」。
- 实测快照（本轮 `python3` 直接数账本，857 行）：命中 78.76 的行 1（`033005`）；
  该行 baseline 80.30 / candidate 78.76 / ratio 0.9808 / prefill ratio 1.2837 / perf_index 1.0995；
  88 行 `decode_b8` 候选中位数 79.47、max 83.74、>78.76 者 50。

一句话：78.76 是「唯一一条 accepted 行里被 prefill 抬过线的那次解码回退值」，
不是当前吞吐；写它就要写清它是谁的、以及它比自己的基线低。

### 7.31 `config` 块是「门槛没被动过」唯一可机器核对的证词，也是「精度为什么全是 null」的唯一答案

857 行里只有 60 行带 `config`（其余 797 行 `null`），而这 60 行共用**同一个 18 键签名**，
键值几乎完全一致——这正是「门禁阈值从未被调过」这条承诺在账本里的实证。

- 逐字段（60/60 全同）：`min_perf_index` 1.03、`max_cv` 0.08、`min_samples` 2、`rounds` 4、
  `reps` 1、`threads` 8、`burn_in` 1、`cooldown` 2.0、`sentinel_max_cv` 0.2、
  `sentinel_min_ratio` 0.9、`sentinel_cases` `[]`、`prefix_cache` false、
  `order` 固定串、`cases` `[decode_b8, decode_b1, prefill_512]`、
  `floors` `{decode_b1: 0.98, decode_b8: 0.98, prefill_512: 0.95}`。
  前四项与 `scripts/run_gate.py` 的默认值逐一对得上（1.03 在 `:118-119`、0.08 在 `:120`、
  2 在 `:123-124`、`CASE_FLOORS` 在 `:42` 并在 `:629` 原样写入），`cooldown` 2.0 在 `:130`，
  `sentinel_max_cv` 0.2 在 `:127`。要证明「阈值没被放宽」，引这一列的 60/60，不要引文档承诺。
- `accuracy` 字段是唯一不齐的：58 行 `true`，**2 行 `false`**（`113627`、`122003`）。
  这两行的 `accuracy` 块 9 个键**全是 null**，而它们各自因为 CV 超限与 `perf_index` 不足被 rejected。
  含义：单看 `accuracy` 块，「没跑精度」与「跑了但没结果」长得一模一样，
  只有 `config.accuracy` 能把两者分开。写「本轮 acc -/12」时若想说明原因，就引这个字段。
- `consistency` 块三种写法：58 行是 4 键 `{enabled, enforced, rule: median, threshold: 1.0}`，
  1 行只差键序，1 行**缺 `enforced`**——而缺的那个是 `172002`，正是一条 **accepted** 行（v010）。
  所以「`enforced` 缺失」不等于「没执行一致性检查」，别把它当布尔读。
- `golden` 路径 59 行是绝对路径、1 行是相对路径 `benchmarks/golden/golden.json`；
  两者指向同一文件，比较路径字符串会得到假的「不一致」。
- 另一处常被误读的联动：`min_samples` 是 **2**（不是 8）。`run_gate.py:376-380` 只要求
  `samples >= min_samples`，所以 8 个进程里只剩 6 个也能过（§7.27 那两行 `samples: 6`）。
  想表达「满额 8 进程」必须自己数 `samples`，不能引 `min_samples`。
- 实测快照（本轮 `python3` 直接数账本，857 行）：`config` dict 60 / null 797；单签名；
  `min_perf_index` 1.03 60/60；`accuracy` true 58 / false 2；`consistency` 缺 `enforced` 1（`172002`）。

一句话：门槛的证词在 `config` 的 60 行同值，精度的缺席在 `config.accuracy`，
而 `min_samples: 2` 说明「有样本」从来不等价于「跑满 8 进程」。

### 7.32 `perf_index ≥ 1.03` 只是入场券：28 行过线，只有 11 行 accepted

「过 1.03 就合入」是常见误读。账本里过线的行有一半被别的原因拦下，
而且拦它们的那几个检查**不在** `perf_index` 里。

- 过线分布：`perf_index ≥ 1.03` 共 **28 行** → accepted 11 / rejected 15 / inconclusive 2。
  也就是说 17 行明明过了门槛却没被合入，比例 17/28。
- 更关键：这 17 行的 `accuracy.passed` **全部是 `true`**。于是「perf 过线 + 精度全绿」
  仍然不足以判定 accepted——决定权落在 `perf_index` 之外。
- 拦下它们的检查（按 `failure_reasons` 前缀计数，一行可有多条）：
  `prefill_512.baseline.primary_tok_s_cv` 8、`decode_b8_regressed` 7、
  `decode_b8.candidate.ttft_cv` 7、`prefill_512.baseline.ttft_cv` 5、
  `decode_b1.baseline.ttft_cv` 4、`decode_b8.baseline.ttft_cv` 4、`decode_b1_regressed` 3。
  即两类：**CV 超 0.08** 与**单例回退**（`CASE_FLOORS` 0.98/0.98/0.95，`scripts/run_gate.py:42`、
  `:406-414`）。其中 8 行只因 CV 被拦（`failure_reasons` 全是 `…cv=…>0.08`），
  8 行含单例回退，1 行含 `rounds_not_consistent`。
- 反面是干净的：**11 个 accepted 行的 `perf_index` 最小 1.0352**，没有一条 accepted 低于 1.03。
  所以 1.03 是**必要**条件，但不是充分条件；账本里没有反例能支持「低过门槛也进去了」。
- 实践含义：写「本轮 perf_index 1.05 应该能合」是错的；要同时给出 CV 与单例回退的读数。
  反过来说，`perf_index` 高但 CV 失控的行（如 `002004` 1.0629、`011837` 1.1006）
  说明这次测量的**可信度**不够，而不是加速不够——`011837` 只挂了一条
  `decode_b8.baseline.ttft_cv=0.082>0.08` 就被 rejected。
- 实测快照（本轮 `python3` 直接数账本，861 行）：`perf_index≥1.03` 28（accepted 11 /
  rejected 15 / inconclusive 2）；这 17 行 accuracy passed 全 true；accepted 的 perf 最小值 1.0352；
  CV-only 拦下 8 行。

一句话：合入判据是「过 1.03 **且** CV 达标 **且** 三个单例都不破 0.98/0.98/0.95」，
只报 `perf_index` 等于只报了四分之一。

### 7.33 `ver=vNNN` 不能从账本读到；而 v002 在现行 CV 规则下会失败

结果行里的 `ver=vNNN` 常被当作账本字段，它不是。同时版本快照里有一行的 CV 读数值得记住。

- **账本里没有版本号**：861 行中 `version` 恒为 `null`——**包括全部 11 条 accepted 行**。
  `vNNN` 只存在于 `benchmarks/results/versions/v001..v011/`，映射靠
  `versions/vNNN/manifest.json` 的 `run_id` 字段（`v011 → 033005`）。
- 这个映射是**双射**：11 个 manifest 的 `run_id` 集合与 11 条 accepted 行**完全相同**，
  没有多、没有少；`perf_index` 与账本逐位相等（1e-12 内）。
  所以 `ver=` 要写就写 `manifest.run_id` 反查来的值，不能声称读自账本。
- 同一份 manifest 里同一个概念有两种形状，混用会读错：
  - `accuracy` 是**字符串** `"12/12"`（11/11 全同），账本里是同名 **dict**（§7.28 三元组）；
  - `agent` 是**空串** `""`（11/11），账本里是 `agent1`；
  - `cv_max` 是**百分数**（2.56 … 12.8），账本/config 里是**小数** `max_cv: 0.08`；
  - `cycle` 是 created_at 名次整数（1, 3, 8, …, 316，见 §7.19），与 `run_id` 是两套编号。
- 由此暴露一个真问题：`v002`（`run_id 011820`）`cv_max` 记 12.8，即 **12.8%**。
  回查该行：`decision: accepted`、`failure_reasons: []`，但它自己 `metrics` 里
  `decode_b8.baseline.primary_tok_s_cv = 0.128`、`candidate` 侧 0.115——**都超过现行 0.08**。
  同库里 `023005` 因 `decode_b8.candidate.primary_tok_s_cv=0.123>0.08` 被 rejected，
  `011837` 因 `ttft_cv=0.082>0.08` 被 rejected。也就是说：
  **11 条 accepted 行里恰有 1 条（011820）按今天的规则过不了**，它记录于 2026-11-30 01:41。
  账本没法区分「当时没有这条检查」与「当时没执行」——两种情况
  在这一行上留下的痕迹完全相同（空 `failure_reasons`），所以引用 v002 的 1.1308 时
  必须注明其 CV 达 12.8%、不是按现行标准测出来的。
- 可核对的口径：按现行 `max_cv 0.08` 重算 11 条 accepted 行的 `primary_tok_s_cv`/`ttft_cv`，
  **10 条全部达标，仅 011820 超标**。这是「历史 accepted 不等于今天可复现」的唯一样本。
- 实测快照（本轮 `python3`，861 行 + 11 个 manifest）：`version` 非空 0 行；
  manifest.run_id 集合 == accepted 集合（11=11）；`accuracy` 全 `"12/12"`；`agent` 全 `""`；
  `cv_max` 2.56…12.8（百分数）；`cycle` 名次 1…316；重算超标 accepted 行 1（`011820`）。

一句话：`ver=` 来自 `versions/vNNN/manifest.json`，不在账本里；而 `v002` 的 12.8% CV
说明「accepted」这个历史标记只能当历史读，不能当现行标准下的通过证明。

### 7.34 `gate_artifact` 为 null ≠ 门禁没跑：12 条行靠的是磁盘上没人指向的产物

前几节反复用 `kind`/`config`/`rounds`/`metrics` 的存在与否判断「这轮跑没跑门禁」。这一节说的是反方向：
**行的 `gate_artifact` 缺失，并不等于门禁没跑**。863 行里有 59 行整个没有 `gate_artifact` 键（连带没有
`kind`/`config`/`rounds`/`model`），其中 10 行的门禁产物就躺在 `benchmarks/results/gates/<run>/` 里。

计数规则（必须照这个顺序，否则数错）：

1. **行 → 目录**用行的 `run_id`（= 文件名），**不要**用 `gate_artifact`，也不要用产物内部的 `run_id`。
2. **目录 → 行**用目录名做 `run_id`。
3. 两个方向都对不上时，才算「没有证据」。

为什么要立这条规则，三个实测事实：

- **`gate_artifact` 不是完备指针。** 804 行有该键，802 行指向 `benchmarks/results/gates/<run>/`
  且目录名恰等于行的 `run_id`；另 2 行（`124848`、`130141`）指向 `/tmp/gate<id>/comparison.json`，
  `/tmp` 已清空。这 2 条已被 A10 以 `A10-artifact-outside` 记成 WARN（现行 395 基线含这两条），
  但那条 WARN 的前提在这两行上不成立：同一个 `comparison.json` 就在
  `benchmarks/results/gates/124848/`、`.../130141/` 下，`perf_index` 与行内值逐位相同
  （`1.0138238779977857` / `0.9868057013152691`），旁边还有 `gate.json`、`pytest.json`。
  证据没丢，只是行没指向它。
- **10 行是「跑过但没记指针」。** 59 个缺键行里，`010008`（`comparison_attempt1/2.json`）和
  `054005`、`063006`、`104009`、`105009`、`111014`、`112001`、`120804`、`122800`、`123839`
  （各一份 `comparison.json`）有真门禁输出；这 10 行的 `perf_index` 全部非 null 且与产物逐位相等，
  `accuracy` 全部是 `passed: true` / `exact: 12` / `total: 12`，`reason` 里还逐字引用了产物中的比值
  （如 `054005` 行的 `perf_index=0.900<1.03: decode_b8 0.723`）。行是从门禁结果写出来的，只是没写指针。
- **另外 13 个目录才是「真没跑」。** 它们只剩 `no_gate.json`（部分带 `pytest.json`），对应的行
  `perf_index` 为 null —— 这正是 §7.27 那个「门禁从未运行」的形状。也就是说，磁盘上这两拨目录分得开，
  **账本里分不开**：都表现为「没有 `gate_artifact`」。

产物内部那个 `run_id` 不能当连接键。69 份 `comparison.json` 里只有 32 份的 `run_id` 是六位时钟号
（且全部等于所在目录名），另 37 份是别的 id 空间：`20261203-041343`（带日期的时钟）、`aa10_122003`、
`aa-105009`、`repro-v007`。所以「拿产物的 `run_id` 去 join 账本」只对不到一半的目录有效。

为什么没有检查项抓到：现有各臂都是从行**向外**走，或从产物**按字段向内**走，没有一臂枚举目录。
A10 只读非 null 的 `gate_artifact`（`check_evidence.py:474-476` 对空值直接 `continue`，只给 accepted 行
报 undeclared），A200 只解析 `test_suite.artifact` / `proposals.record` 两个字段，
A309 扫全树的 `no_gate.json`/`comparison.json` 但只核 `base_sha`。**「目录存在但没人指向」没有任何臂会报**，
26 个孤立目录（25 个 run 目录 + 非 run 的 `aa_calibration`，后者内部还嵌了 `gate_aa*` 子目录）因此常年无人过问。

复现：`python3 -c` 取 `benchmarks/ledger/*.json` 的 `run_id` 集合与 `benchmarks/results/gates/*` 目录集合做差，
再对差集里每个 id 看行内 `gate_artifact` 是否存在、目录内是否有 `comparison*.json`。

### 7.35 提案链只在工作副本里：864 行有 649 份提案目录，但 git 里一份提交都没有

账本每行都写着 `proposal_id`、`tl_approval`、`tl_signoff` 三个字符串，「8 个 worker 提案、TL 批准 1 个」这条
链的旁证是 `.orchestrator/proposals/<run>/` 里的文件。这一节给出这条链的实际覆盖面，以及为什么它不可能靠
仓库历史补回来。

实测（864 行 / 650 个目录）：

- **方向不对称。** 目录 → 行是满的：649 个 run 目录（第 650 个是 `tl`，不是 cycle）在账本里都有同名行。
  行 → 目录不满：**215 行没有任何提案目录**，占四分之一。所以「账本有批准记录」与「有人提案」是两件事，
  `tl_approval` 只是行内自述。
- **目录不可归档。** `.orchestrator/` 在 `.gitignore:10`；`git log --all -- .orchestrator/proposals`
  返回 **0 条提交**。也就是说这 649 份提案、TL 签字、worker 名单从未进过版本库，只存在跑循环这台机器的
  工作副本里 —— 一旦副本被清，已经合入的 11 个版本也拿不回自己的批准链。
- **文件布局有 11 种。** 按目录内 json 文件数统计：1 个 200 目录、2 个 223、8 个 123、9 个 71、10 个 16，
  另有 4/4/3/2/2/1 个目录落在 3、4、5、6、7 个文件上，还有 **1 个空目录**（0 个 json）。三套命名并存：
  按泳道 `w1.json`…`w8.json`、按角色 `api-server.json` / `attn-kv.json` / `gemm-linear.json` /
  `verification.json`…、以及单字母 `a.json` / `c.json` / `k.json` / `l.json` / `m.json` / `r.json` /
  `s.json` / `t.json`。想数「这轮有几个 worker」必须先认出目录用的是哪套约定。
- **同名文件不同形。** 有 `proposals.json` 的目录里，**83 个是裸数组、139 个是字典**。所以「提案文件是列表」
  只在少数目录成立，按 `len(doc)` 当泳道数会读出一个字典的键数。

为什么没有检查项报出来：A174（`check_proposal_landed_work`）和 A176（`check_proposal_cycle_identity`）
都是**先 `os.listdir` 目录、再逐文件判**，且硬编码跳过 `name == "tl"`。它们只能判「存在的那份提案说没说谎」，
判不了「这一行根本没有提案」—— 没有文件就没有可迭代的对象。于是 215 行的缺口、那个空目录、`tl` 之外的
非 cycle 目录，全都落在所有臂的视野之外。

计数规则：讨论提案覆盖面时，**分子取目录数、分母取账本行数**，两个方向分别说；`tl` 与空目录要从目录侧剔除；
判断单个目录的泳道数时先看文件命名约定，不要用文件个数或 `len(json)` 代替。

### 7.36 `created_at` 与 `run_id` 是同一条时间线；同日子减会造出三条假异常

一个行有两个时间刻度：文件名 `run_id` 里的 `HHMMSS`（六位本地时钟），和 `created_at` 的
`YYYY-MM-DDTHH:MM:SS+0800`。想算「这轮花了多久」，很自然会用 `created_at − run_id`。这一节说明该减法在哪
失效、以及它实际量到的是什么。

口径：865 行里 864 行的 `run_id` 是六位时钟号（含 `-rN`），只有 `20261130-004831` 一个不是，必须剔除；
`created_at` 全部带 `+0800`，没有一行为空。差值取**同日**秒数相减，跨日的行会得到约 ±24h 的假值。

分布（864 行）：`181..600s` 339 行、`6..180s` 299 行、`601..3600s` 157 行、`0..5s` 65 行、
`>1h` 1 行、**午夜跨日 2 行**、**同日负值 1 行**。中位数在 230s 左右，与单次门禁的 240s 量级对得上。

三条必须单独处理的异常：

- **午夜跨日 2 行**：`235754`（id 23:57:54，`created_at` 2026-12-01T00:22:13）与 `235932`
  （id 23:59:32，`created_at` 2026-12-02T00:14:22）。同日相减得 −84941s / −85510s，加 86400 才是
  1459s / 1050s。它们也正是**唯一两处 `created_at` 顺序与 `run_id` 时钟顺序打架的地方**：按 `created_at`
  排序它们排在那天最前，但时钟号属于前一晚。修掉跨日后，全表按 `created_at` 排序与按 `run_id` 时钟排序
  在 9 个日期里**完全一致**，没有第二处逆序 —— 这是 `run_id` 就是当年当日时钟的正面证据。
- **`>1h` 1 行**：`010139`，id 01:01:39、`created_at` 02:25:37，差 5038s。这不是跨日，是那一轮真的拖了
  一个多小时（`timeout` 之外的 rejected），不能当异常抹掉。
- **同日负值 1 行**：`200137`，`created_at` 2026-12-06T20:00:41，id 20:01:37，差 **−56s**，`decision` 是
  `timeout`。它的前一轮是 `200128`（id 20:01:28），也就是说这一行的 `created_at` 比**上一轮的 id 时刻还早**。
  账本里没有字段能解释这个先后 —— 只能记下「这一行的记录时刻早于它自己 id 的时钟时刻」，不要替它编一个
  重试/时钟偏移的故事。

**不要把 `0..5s` 当成「这轮没跑门禁」的判据。** 65 行落在 0..5s，确实全是 `kind: no_gate`，但反过来不成立：
746 个 `no_gate` 行里只有 65 行这么快，其余都在分钟量级（no_gate 轮也要花时间读证据、写小节）。同理
`created_at − run_id` 也不是门禁时长：真门禁行的 `gate_duration_s` 另有一列，两者不能互相替代。

计数规则：讨论时间线时先剔除非时钟 id（1 行）、再修跨日（2 行），然后才可以排序或求差；`0..5s` 只是
「写记录与取 id 在同一秒」的样本，不是任何行为的判据；负值那 1 行要单独点名，不要并进分布里当噪声。

### 7.37 `provenance` 是唯一的机器状态记录：60 行分布在 6 个门禁脚本版本上，HEAD 的版本不在其中

866 行里 800 行有 `provenance` 键：**740 行为 null、60 行是字典、66 行整个没有这个键**。60 个字典正好就是
§7.31 那 60 个真跑了门禁的行，形状有两种：48 行六个键（`argv`/`cpu_count`/`gate_script_sha256`/`platform`/
`python_version`/`torch_version`），12 行八个键（多 `env_start`/`env_end`）。

**`env_start`/`env_end` 不是环境变量，是 loadavg 三元组。** 带上它的 12 行里，1 分钟负载在门禁窗口内**无一例外
上升**：起点 0.60–5.03，终点 10.77–16.56。其中唯一被接受的 `033005`（也就是头条 B8 78.76 的来源行）
从 `[3.89, 3.62, 4.61]` 走到 `[14.00, 8.42, 6.30]`。也就是说所有门禁都是在盒子逐渐被压满的窗口里跑的，
「安静机器」这个前提从未被记录过。

**`gate_script_sha256` 有 6 个值，全部能在历史里找回对应的 blob。** 60 行按版本分布：

| 行数 | sha256 前缀 | 对应提交 | 该版本下的 accepted |
|---|---|---|---|
| 28 | `455a53b2…` | `fe7a905c`（12-01 一致性失败即拒） | `091641`、`082254` |
| 17 | `909bf837…` | `d22c2375`（12-02 轮次均分） | 无 |
| 12 | `a25e61a9…` | `1745023e`（12-03 记录窗口负载） | `033005` |
| 1 | `0c799db6…` | `dd77d601`（11-30 样本下限） | `172002` |
| 1 | `d1bd91a1…` | `919b986c` | 无 |
| 1 | `150bb2f5…` | `390eae10` | 无 |

映射不是账本给的：该脚本在历史里只被 30 个提交改动过，逐个 `git show <c>:scripts/run_gate.py`
算 sha256 才 6/6 对上。账本只存哈希、不存提交，所以「这一行的门禁是哪版跑的」必须自己回历史里哈希一遍。

**关键：HEAD 的 `scripts/run_gate.py` 的 sha256 是 `cd3846bf…`，不在上面 6 个值里。** 也就是说归档的 60 次门禁
没有一次是现在树里这支脚本跑出来的；4 条有 provenance 的 accepted 行分散在 3 个不同版本上
（`455a53b2` 两条、`a25e61a9` 一条、`0c799db6` 一条），另 7 条 accepted 行根本没有 provenance。
「perf_index ≥ 1.03 由 run_gate.py 判定」这句话，落到具体文件时要连版本一起说，否则读者会以为有唯一一台裁判。

**`argv` 有 15 种旗标组合。** `--rounds` 60/60 都在（与 §7.31 的 `rounds: 4` 一致）；`--accuracy` **58/60**，
缺的两行是 `113627`、`122003` —— 恰好就是 §7.31 里 `config.accuracy` 为 false 的那两行，两处互相印证；
`--baseline-ref` 39/60、`--candidate-repo` 46/60、`--reps` 35/60（其余行用默认值）。
`cpu_count` 恒为 32，而门禁的 `--threads` 是 8：机器有 32 核、门禁只用 8 线程，这两件事在不同字段里，别混。

计数规则：谈「门禁脚本」时必须给 sha256 前缀并指明对应提交，并说明 60 行分布在这 6 个版本上；引用「当前门禁
脚本」时要先算一次 sha256 再对照，HEAD 那一版不在归档里。`provenance` 为 null 的 740 行不是「没有 provenance」，
是「有键无内容」，与 66 行「没有键」是两个不同的历史阶段。

### 7.38 `errata` 是账本唯一的改口机制，但没有任何检查读它

账本行是只追加的：`record_ledger.py:424-425` 遇到已存在的 `run_id` 直接拒绝重写。要改口只能加一个
`errata` 数组。866 行里**只有 2 行**有它 —— `121236`（1 条）与 `122003`（2 条），而且两条的形状不一样：
`121236` 的条目是 `claim`/`correction`/`defect`/`policy`/`target`，`122003` 的是
`claim`/`correction`/`defect`/`supersedes_not_rewrites`/`target`。**没有共同的键集合**，第五个键一个叫
`policy`、一个叫 `supersedes_not_rewrites`。

改口是「别人的提交」做的。`121236` 的 `errata` 是在 `802ebd24`（**`122003` 那一轮的发布提交**）里加进去的，
对该行是 +10/−1 行；也就是说 `record_ledger.py` 守着「不许重写」，但一次手工编辑可以在另一轮的提交里
原地改这一行。

它承认的是一条**假陈述**：`121236` 的 `reason` 说这一轮落地了 `post_freeze_same_sha` 块，`errata` 的
`defect` 明写「FALSE」，理由是提交 `e88e3a9` 改了 12 个文件而
`benchmarks/results/gates/aa_calibration/summary.json` 不在其中、对该文件 `grep -c post_freeze` 为 0，
块只活在 `dsh_output/cycle-120335/meth/inserted_block.json` 里。同一个假陈述还留在
`benchmarks/results/gates/121236/pytest.json` 的 `note` 里（「the additive post_freeze_same_sha block in
benchmarks/results/gates/aa_calibration/summary.json」）。

**问题是没人读这个字段**：`errata` 在 `check_evidence.py`、`record_ledger.py`、`prelease_publish.py` 里
各出现 **0 次**。所以 `reason` 里那句假话、`pytest.json:note` 里那句假话都还是原文，读者 grep 到的是假话，
不是纠正；而 `errata` 里的 `target` 指向的是别的文件，不会把假话盖掉。这就是「账本自证」的边界：
凡是没有检查项读的字段，写了也等于没写。

计数规则：谈账本可篡改性时，先分清「工具拒绝重写」（`record_ledger.py:424-425`）与「人可以在别的提交里
插 `errata`」两件事；引用某行的 `reason`/`notes` 前先看该行有没有 `errata`，有就两段一起读，并且知道
没有脚本会把两者合起来判。

### 7.39 `changed_files` 是手写子集，不是提交的文件表

`changed_files` 看起来像「这一轮改了哪些文件」，实际是**手写的那几个**。866 行里只有 10 行带这个键，
另有 2 行只带 `changed_files_note`（其中 `113627` 根本没有 `changed_files`），3 行带
`candidate_changed_files`。

三个字段三个意思：

- `changed_files`：本轮手写的文件，含自己的账本行与 `benchmarks/results/gates/<run>/` 产物；**不含**发布生成物。
- `candidate_changed_files`：候选侧源码的**子集**。`232002` 是 `mini_vllm/server/api_server.py` +
  对应测试，`233002` 是 `mini_vllm/utils/loader.py` + 对应测试；`231008` 是**空数组**，因为那一轮没有源码改动 ——
  空数组与「没写这个字段」是两件事。
- `changed_files_note`：没有源码改动时的说明（`113627` 与 `122003` 都是「No source file changed…」）。

**它不是提交的文件表。** 取每一行「把该账本行加进去的那个提交」，`git show --name-only` 出来比 `changed_files`
多出 **9 个文件**，且 9 行里的这 9 个是完全相同的集合：
`benchmarks/results/{GATE_REGISTRY.md, PERF_TREND.md, gate_registry.json}`、
`benchmarks/results/dashboard/{dashboard.json, index.html, ledger-index.json, live-cycles-data.js, live.html}`、
`benchmarks/results/figs/perf_trend.svg` —— 正是 `prelease_publish.py` 的产物。第 10 行 `122003` 多出 11 个
（上面 9 个 + `figs/perf_abs.svg` + `benchmarks/ledger/121236.json`，后者是 §7.38 那次跨轮 `errata` 编辑）。

**构造与记录是两个提交。** 6 行（`222029`、`223004`、`224237`、`225002`、`230001`、`232002`）声称改了源码，
但「加账本行的那个提交」里没有那个源码文件 —— 因为那一轮先 `wip(...)` 提交改动、再 `bench: publish artifacts`
提交账本与产物。`222029` 的两次提交是 `e5c6f39c wip(server): refuse a client max_tokens…` 与
`40a7f323 bench: publish artifacts for 222029…`。用「账本行所在提交的 diff」去核 `changed_files` 会把这 6 行
判成说谎，实际是两段式提交。

**检查只核存在性。** A6（`check_evidence.py:242-253`）把 `changed_files` 里每条路径解析一遍、要求文件还在树里，
注释写得很直白：它修的是「引用一个被删掉的产物来关掉 E0–E3」这种攻击，不是「这份清单全不全」。
所以漏写源码文件、漏写 9 个发布产物都不会被任何臂发现。

计数规则：引用 `changed_files` 时要说清它是手写子集；要还原一次提交的真实文件表，去 `git show --name-only`
那个落地提交，并把构造提交与发布提交都算进来；`candidate_changed_files: []` 表示「没有源码改动」，
不是「不知道」。

### 7.40 账本没有 `passed` 字段，`dirty` 只在 `comparison.json` 里被一条臂读

账本的判决键只有 `decision`：869 行里 `rejected` 832、`timeout` 17、`inconclusive` 9、`accepted` 11。
**没有任何一行在顶层带 `passed`** —— 868 个文件里能 grep 到 `passed` 字符串，那是嵌套的
`accuracy.passed` / `test_suite.passed`（只有 4 行有 `test_suite`），不是本轮的判决。
`record_ledger.py` 的 entry（26 键）里没有这个键，所以「这轮过没过」要到 `decision` 里读，或者回到
`comparison.json` 的顶层布尔。

`comparison.json` 侧：69 个目录带 `candidate` 块，69 个都有布尔 `dirty`（66 个 `false`、3 个 `true`），
顶层 `passed` 只有 4 个为 `true` —— 正是 4 个被接受的 gated 轮：`091641`（`perf_index 1.1659`）、
`033005`（`1.0995`）、`082254`（`1.0480`）、`172002`（`1.0436`），四个的 `dirty` 都是 `false`。

三个 `dirty: true` 的轮是 `114004`、`200739`、`231304`，三个 `passed` 都是 `false`，`perf_index` 分别
`0.9921`、`1.0274`、`1.0177` —— **都低于 1.03**。也就是说 `candidate_worktree_dirty` 从来没有成为过一次
判决的唯一理由：这三轮的实测数字自己就过不了线。这条横幅的真正价值是「脏树从没被放过去」，而不是
「它拦下过一轮」。

`run_gate.py` 的取样与记账是分开的：`:580` 用 `git status --porcelain` 的非空与否算出 `candidate_dirty`，
写进 `candidate.dirty`；但 `candidate_worktree_dirty` 是在**全部 4 轮跑完之后**才
（`:718-719`）追加进 `comparison["failure_reasons"]` 的。所以一棵脏树不会提前中止 —— 它照样烧掉整轮门禁、
照样产出 `metrics` 与 `rounds`，最后只在理由列表里多一行。账本里拿到这条理由的正是那 3 行
（`failure_reasons` 含 `candidate_worktree_dirty` 的行数 = 3）：**布尔判决不过去，理由字符串过去了**。

读这个布尔的只有 A156（`check_evidence.py:13629-13690`），它只扫 `benchmarks/results/gates/*/comparison.json`，
判据是「`dirty: true` 且 `passed: true` 才报 `A156-dirty-candidate-verdict`」，`dirty` 不是布尔就跳过。
账本里的 `candidate.dirty` 没有任何臂读：102 行带 `candidate` 块，其中 33 行连 `comparison.json` 都没有
（`gate_artifact` 为 `null`、`kind` 也为 `null` 的老行），却照样写着 `dirty: false` —— 这个 `false` 没有见证。

计数规则：引用「这轮过了没有」时用 `decision`，不要假设账本有 `passed`；引用 `dirty` 时必须说明是
`comparison.json` 的顶层布尔（69 个目录）还是账本里的 `candidate.dirty`（102 行，33 行无对应产物），
两者不是同一个证据面。

### 7.41 `reason` 有两份手打副本，账本里 97 行是空串

同一轮的 `reason` 存在两处：`benchmarks/ledger/<id>.json` 的顶层字段，和
`benchmarks/results/gates/<id>/{no_gate,comparison}.json` 里的同名顶层字段。**两份都是手打的**，
`record_ledger.py` 从不把产物里的那段拷进账本 —— 它只从命令行吃 `--reason`（所以本手册的调用一律写成
`--reason "$(python3 -c "...json.load(...)['reason']...")"`，那一步就是手拷）。脚本里唯一读 `reason`
的地方（`:129`）读的是 `comparison.failure_reasons` 这个**列表**，不是那段散文。

两份因此会漂：833 行能同时看到账本与产物，其中 **288 行两份字符串完全相同、545 行不同**；不同的里面
97 行是「账本空串、产物有话说」，剩下 373 行是**两段非空但不一样**的散文 —— 这 373 行里只有 2 行是
一方包含另一方，其余是两套独立叙述。

**A4 只看产物那份。** `check_evidence.py:236-237` 判据是
`if not str(d.get("reason") or "").strip(): ERROR A4-reason`，但它跑在 gate 目录的产物上，且要先满足
`era`（`is_modern(cyc)`：目录名是数字且 `>= GEN2`，`GEN2 = "180002"`，`:47`；或者行里带 `cycle` /
`test_suite` 键）。账本行的 `reason` 没有任何臂读。那 97 行里有 **51 行的 id `>= 180002`**，
按定义是 modern，可它们的产物 reason 非空，于是 A4 一声不响 —— 空的是账本那份，检查看的是产物那份。

最极端的是 96 行 `rejected`：账本 `reason` 是空串，`failure_reasons` 也是空列表 —— 账本里对这 96 轮
一个字都没有；去翻产物才有解释（例如 `235003`，账本 `''`，产物 370 字符）。95 行是 `no_gate`，
1 行的 `kind` 是 `null`。

计数规则：引用「本轮为什么被拒」时要说明读的是哪一份；账本 `reason` 为空不等于这一轮没有理由，
要去看 `benchmarks/results/gates/<id>/` 里的产物；反过来，产物里的理由也不会出现在账本行的任何字段里
（`failure_reasons` 只有 118 行非空，且那是结构化条目，不是散文）。

### 7.42 `gate_artifact` 只被要求「在 gates/ 下、存在、目录名对」，文件名随便

写这一节时账本 871 行：**812 行用字符串指名自己的证据，59 行没有这个键**。812 行按落点分四种：

- **746** 行指 `benchmarks/results/gates/<自己的 id>/no_gate.json`；
- **58** 行指同目录的 `comparison.json`；
- **6** 行指同目录的 **`proposals_decision.json`** —— 那是 TL 的批准记录，不是门禁产物：
  `224009`、`225006`、`230007`、`231008-r2`、`232007`、`233007`（都是本手册作者自己的轮次），
  这 6 个目录里都还躺着一份真正的 `no_gate.json`，指针却指向了旁边那个文件；
- **2** 行指 `/tmp/gate<id>/comparison.json`（`124848`、`130141`），仓库外、文件早已不在，
  而它们各自 `gates/<id>/comparison.json` **还在归档里** —— 丢的是指针，不是证据。

四条臂分担这个指针，没有一条管文件名：

- A10（`check_evidence.py:486-503`）判 `ARTIFACT_ROOTS` 前缀（在归档外 → `A10-artifact-outside` WARN；
  accepted 且文件不存在才升级 ERROR）与**存在性**（在归档内但文件不在 → `A10-artifact-missing` ERROR）。
- A14（`:1861-1878`）判**目录名 == `run_id`**、以及被指文件自己的 `cycle` 字段 == `run_id`，
  accepted 用 ERROR、其余用 WARN。`proposals_decision.json` 两条都满足，所以 6 行全过。
- A16 到同一个目录里找 `accuracy.json`，不检查被指文件叫什么。
- A12 只读被指文件的字段，同样与文件名无关。

于是「一个目录里随便哪份 JSON」都能充当 `gate_artifact`，只要它在对的目录里、带一个对得上的 `cycle`。
真正被约束的只有目录身份，不是文件名。

归档侧对不上账：`benchmarks/results/gates/*/{no_gate,comparison}.json` 共 **837** 个文件，
被账本指名的是 **804** 个，**33 个没有任何行引用** —— 其中 `benchmarks/results/gates/130141/comparison.json`
正是那 2 行 `/tmp` 指针本该指向的文件，`224009/no_gate.json` 是被 `proposals_decision.json` 顶掉的那份。

A14 对 `ap is None`（归档外）直接 `continue`，所以那 2 行没有任何一条臂把证据与行绑在一起；
A10 的 docstring（`:438`）在散文里点名了 `124848`、`130141`，但代码里没有白名单 —— 换一行指 `/tmp`
也会得到同样一条 WARN。59 行没有 `gate_artifact` 的（其中 10 行磁盘上其实有 `comparison.json`，见 §7.34）
同样落在 A14 的覆盖之外。

计数规则：引用「这一轮的门禁产物」时要打开指针，别假设它以 `no_gate.json` / `comparison.json` 结尾；
6 行的指针是 `proposals_decision.json`；2 行指 `/tmp` 且已失效，要引用请用归档里的同名副本，并说明指针是坏的。

### 7.43 `is_modern` 是时钟字符串比较：18:00:02 之前的所有轮次都免检 A0/A3/A4

`is_modern(cyc)`（`check_evidence.py:168-176`）的全部判据是
`cyc.isdigit() and cyc >= GEN2`，而 `GEN2 = "180002"`（`:47`）—— 一个**时钟**。字符串比较下
`"033005" >= "180002"` 为假、`"172002" >= "180002"` 也为假，所以它不是「第二代 schema」的分界，
而是「18:00:02 之后」的分界。账本 872 行里只有 **203 行**的 id 落在这条线之后；`benchmarks/results/gates/`
的 837 个目录里 **203 个 modern、526 个 pre-schema**（其余是 `135001-r2` 这类非数字名）。
69 个 `comparison.json` 目录只有 **6 个** modern。11 个 accepted 轮里只有 `172002` 一个在这条线之后，
`011820`、`031005`、`033005`、`040006`、`042006`、`044012`、`081008`、`082254`、`091641` 全部被当成 pre-schema。

这条线的后果集中在 `check_dir`（`:200-237`）：

- `A0-no-evidence`（目录里既没有 `no_gate.json` 也没有 `gate.json` 就 ERROR）在 pre-schema 目录上
  **直接 `return False`** —— 797 个非 modern 目录里，删掉证据文件不会报错，只会被「跳过」。
- `A3-required`（`REQUIRED` 八个键必须齐）和 `A4-reason`（`reason` 必须非空）都在 `if era:` 里面，
  而 `era = modern or schema_era`。所以那 9 个 accepted 的时钟 id 从来没有被 A3/A4 检查过。

**可以直接复现**：`python3 scripts/check_evidence.py benchmarks/results/gates/033005` 打印
`scanned 0 evidence dir(s); skipped 0 pre-None dir(s)` 并 `RESULT: PASS` —— 具名给一个 pre-schema 目录时，
`run()` 走的是 `elif is_modern(basename)` 为假、于是展开子目录的分支（`:28935-28942`），
而这个目录没有子目录，`dirs` 空，于是什么都没扫也照样 PASS。全量扫描时同一目录会因为 `is_modern` 为假
被 `check_dir` 静默跳过（全量是 `scanned 796 evidence dir(s)`，目录总数 837）。

另外 `REQUIRED` 这个八元组描述的其实是**产物**形状，不是账本行形状：账本 872 行里
`cycle` 1 行、`changed_files` 10 行、`timed_path_untouched` 3 行、`test_suite` 4 行
（id 存在 `run_id` 里，判决存在 `decision` 里）。A3 只在 `check_dir` 里对着 `no_gate.json`/`gate.json`
跑，账本行不参与 —— 两边同名不同义。

计数规则：说「某一轮通过了 A0/A3/A4」之前先看它的 id 是否 `>= "180002"`；说「归档整体被检查过」时要说清
`scanned 796 of 837`，并且 pre-schema 目录只是被跳过而不是被验证。要验证一个 pre-schema 目录，
必须显式指到文件（`.../no_gate.json`）或整个根，具名目录会被展开成空集。

### 7.44 `notes` 是第二个自由文本槽，而它的一句注释说 `reason` 全是空串

账本有两个散文槽：`reason` 与 `notes`。写这一节时 873 行：**677 行 `notes` 非空、196 行空**，
570 个互不相同的取值，最长一段 10184 字符（`141216`）。两个槽的分布是
**670 行两者都写、103 行只写 `reason`、7 行只写 `notes`、93 行两者都空**。

**先修正 §7.41 的一处口径**：那里说「96 行 rejected 的账本 `reason` 与 `failure_reasons` 都是空」，
这 96 行里有 **6 行**的解释写在 `notes` 里（`230001` 4957 字符、`225002` 4083、`224237` 3970、
`223004` 2814、`144001` 2034 等），所以「账本里一个字都没有」的是 **90 行**，不是 96 行。
说「这一轮账本没解释」前要把两个槽都读一遍。

**一句注释与实测不符。** `check_evidence.py:3494-3496` 在 A31 的 docstring 里写：
「every row stores ``reason`` as "" (the text lives in ``notes``)」，并据此说 A31 的两个 reason 槽
「bind vacuously」。实测相反：**773 行的 `reason` 非空**，只有 100 行为空，而这 100 行里只有 7 行
把散文挪到了 `notes`。所以那句「每一行」是错的，两个槽并不空转 —— 这是注释在描述一个从未存在过的时代，
而 A31 的字段比较照样跑在真数据上。

`notes` 只被两条臂读，两条都只认一句话里的正则，不约束其余文字：

- A104（`:10220-10255`）找 `archive is (\d+) rows?`，要求那个数字等于该行按
  `(created_at, run_id)` 排序的 1-based 位置。**47 行**带这句话，47 行全部与位置相符；
  另外 826 行不带，A104 对它们没有说话权。
- A42（`:5179-5182`）把 `notes`、`reason`、`approved_proposal` 三段拼成一段文本再跑一个 claim 正则，
  同样只看它要的那句。

所以 `notes` 是一段几乎无人复核的散文：它能写 10184 字符，能装下 §7.41 里那 6 轮的全部解释，
也能写一句「Post-publish archive is N rows」而被机器只按一个整数核对。引用它时要当散文处理，
不要把「A104 通过」读成「这段 notes 是对的」。

### 7.45 `tl_signoff` 每一行都写，却没有一条臂读它

账本有两列人工签字：`tl_approval` 与 `tl_signoff`。写这一节时 874 行，两者都是字符串，
`tl_approval` 79 行为空、`tl_signoff` **222 行为空**。机器可核对的形态只有一种 ——
`SIGNED:<proposal_id>`（`tl_signoff` 尾部等于该行自己的 `proposal_id`）：**874 行里只有 87 行**是这种形态，
其中 80 行同时带着 `APPROVED:<proposal_id>` 形态的 `tl_approval`（`tl_approval` 那种形态共 616 行）。
11 个 accepted 行里只有 7 行是 `SIGNED:<id>`；另外 4 行的签字是散文：
`TL agent1: per-var approved = decode KV read strategy (...) acc 12/12 exact, suite 443 green ...`、
`approved pre-construction: only lever with a measured path above the bar (...)`、`APPROVED_ONE`、
`approved: only lever with a measured path above 1.03 (...)`。这些散文里**没有**行自己的 id。

写入端只有三条语句：

- `record_ledger.py:345` —— `if accepted and not args.tl_signoff:` 拒绝记录一个没有签字的 accepted 行；
- `:354` —— `"G5_review": bool(args.tl_signoff) if accepted else False`，把整段签字**折成一个布尔**；
- `:386` —— `"tl_signoff": args.tl_signoff`，把原文照抄进账本。

**读取端是零。** `grep -rn tl_signoff scripts/` 只命中 `record_ledger.py` 这三行，
`check_evidence.py` 里一次都没有出现。所以签字在发布链上的全部作用就是那一个布尔：
非空即通过。至于签字写的是不是这一轮的提案、是不是同一个 id、是不是「APPROVED_ONE」这四个字母，
没有任何东西去比对。`tl_approval` 同理（它的 616 行 id 形态是人为约定，不是被强制的）。

这不是说签字可以随便写 —— `record_ledger.py` 确实会因为没有签字而拒绝 accepted —— 而是说
「签了」与「签对了」之间没有检查。引用某一轮的人工批准时，要引用签字原文并说明它是散文，
不要写成「检查器已验证 TL 批准了 <id>」；`G5_review: true` 只能读成「当时 `--tl-signoff` 非空」。

### 7.46 `main_touched` 是一个常量：875 行全是 false，写入端就是字面量

每一轮台账都有 `main_touched` 这一列，875 行**只有一个取值**：`false`。这不是「大家都守规矩」的统计结果，
而是写入端写死的字面量 —— `record_ledger.py:419` 的 `"main_touched": False,` 就在 26 键字典里，
不从 `comparison.json`、不从命令行、不从 git 任何地方取。写这一节时 875/875 行为 `false`，
没有第二取值可用：即使某一轮真的在 `main` 上提交过，这一列仍会写 `false`，除非有人改工具本身。

这个字段在归档里存了**三份**，覆盖面逐级递减：

| 文件 | 携带 `main_touched` | 不带 |
| --- | ---: | ---: |
| `benchmarks/ledger/<run>.json` | 875 / 875 行，全部 `false` | 0 |
| `benchmarks/results/gates/<run>/no_gate.json` | 682 / 769 个目录，全部 `false` | 87 |
| `benchmarks/results/gates/<run>/proposals_decision.json` | 316 / 490 个同时有 `no_gate.json` 的目录 | 174 |
| `benchmarks/results/gates/<run>/comparison.json` | 0 / 69 | 69 |

那 87 个不写的 `no_gate.json` 不是新退步：68 个是 pre-schema 目录（`< "180002"`，见 §7.43），
19 个是 schema 之后的目录；87 个里有 14 个连 `decision` 键都没有。也就是说「缺这一列」在归档里
是常态而非异常，任何把 `main_touched` 当必填的读法都会把这 87 个目录判错。

**读它的臂有 4 条，没有一条把它与事实对照**：

- **A248**（`check_evidence.py:22478-22535`，调用点 `:29276`）是唯一一条校验取值的臂：
  只读 `benchmarks/results/gates/*/no_gate.json`，要求恰好 `false`，否则 WARN `A248-main-touched-record`。
  它的计数是 `mtr_counts=[682, 682, 0]`（发布该字段的记录 / 宣誓 false 的 / 承认碰过 main 的），
  不加 `--no-gate` 语义、也不看台账行。它是 WARN 而不是 ERROR，理由写在 docstring 里：产物不可变，留给读者判断。
- **A124**（字段表 `:11191-11193`）与 **A169**（字段表 `:14725-14731`）是目录内两份拷贝的对账：
  `no_gate.json` ↔ `proposals_decision.json`。316 对里两份都写该字段的 316 对全部一致 —— 一致得毫无意义，
  因为两边都在抄同一个字面量。
- **A170**（`:14843-14912`）是唯一一条把**台账行**与产物对上的臂：只对「有 `no_gate.json`、
  且目录里没有 `comparison.json`」的 769 行生效，682 行两侧都是布尔因而参与比较，0 处不一致。
  它的 docstring 自己说明了缺口 —— 两侧任一侧省略（或不是布尔）就跳过，不当作指控。

所以这一列的真实语义是：**一个永远为假的常量，被三条臂交叉核对过「抄得一致」**。
引用它时不要写成「检查器确认本轮没有碰 main」；A248 通过只说明 682 个手写的 `no_gate.json`
都把字面量抄成了 `false`。真正约束「不碰 main」的是发布链（`prelease_publish.py` 的分支闸）
与 `git` 本身，不是这个字段。

顺带记一处 docstring 与代码不符：A248 的注释说「A3 reads the field only for its type」，
但 A3 的类型循环（`:239-243`）只覆盖 `timed_path_untouched`(bool) 与 `changed_files`(list)，
`main_touched` 不在其中；`grep -n main_touched scripts/check_evidence.py` 的 17 处命中里，
`isinstance` 只出现在 A170 的跳过条件中。因此台账行或 `no_gate.json` 里写一个字符串 `"false"`
不会有任何一条臂报错：A170 会静默跳过，A248 只认 `is not False` —— 后者倒是会 WARN，
但它只读 `no_gate.json`，台账行那一份仍然无人做类型检查。

### 7.47 台账没有 schema：37 个标签、11 个只出现在不到十行里、6 个无人读

账本每一行是一份 JSON 字典，但**没有任何东西约束它的键集**。写这一节时 876 行、37 个不同标签：

- 24 个标签出现在全部 876 行（`run_id`、`created_at`、`branch`、`proposal_id`、`agent`、`tl_approval`、
  `tl_signoff`、`decision`、`reason`、`notes`、`kind`、`config`、`rounds`、`model`、`gate_artifact`、
  `perf_index`、`candidate`、`baseline`、`metrics`、`accuracy`、`failure_reasons`、`gates`、
  `main_touched`、`gate_duration_s` 等）；
- `kind`/`config`/`gate_artifact`/`model`/`rounds` 各 817 行，`provenance` **810** 行 ——
  `record_ledger.py:377-421` 那 26 键字典里唯一会缺的是 `provenance`，
  缺它的正好是连续的 7 个 no-gate 行（`144001`、`145008`、`150354`、`151152`、`152002`、`153137`、`154326`），
  其它 25 键都在；
- **11 个标签只出现在不到十行里**，且 `record_ledger.py` 的固定字典**一个都写不出来** ——
  它们是早于该工具的手写「组合产物」的化石：

| 标签 | 行数 | 行 id |
| --- | ---: | --- |
| `cycle` | 1 | `122003` |
| `aa_sample` | 2 | `113627`、`122003` |
| `loadavg` | 2 | `113627`、`122003` |
| `changed_files_note` | 2 | `113627`、`122003` |
| `errata` | 2 | `121236`、`122003` |
| `candidate_changed_files` | 3 | `231008`、`232002`、`233002` |
| `timed_path_untouched` | 3 | `113627`、`122003`、`233002` |
| `test_suite` | 4 | `122003`、`231008`、`232002`、`233002` |
| `tl_approved` | 5 | `194116`、`195210`、`200009`、`201007`、`202011` |
| `tl_proposal_id` | 5 | 同上 |
| `changed_files` | 10 | `122003`、`125729`、`222029`、`223004`、`224237`、`225002`、`230001`、`231008`、`232002`、`233002` |

单行 `122003` 一个就带了其中 6 个（`cycle`、`aa_sample`、`loadavg`、`changed_files_note`、
`timed_path_untouched`、`test_suite`、`changed_files`），`113627` 带 4 个：这两行是「一行当一份报告写」的产物，
不是模板。

**这 11 个里有 6 个在 `scripts/` 里一次都没被读过**：`aa_sample`、`changed_files_note`、`errata`、
`candidate_changed_files`、`tl_approved`、`tl_proposal_id`（对 `scripts/*.py` 逐个计数，
命中数均为 0；`errata` 见 §7.38、`changed_files` 见 §7.39，这里记的是"整组少数派标签无人读"这个整体事实）。
其中 `tl_approved` + `tl_proposal_id` 这一对尤其值得看 —— 它们是**第三、第四种签字写法**（§7.45 记的是
`tl_signoff`）。5 个行里：

| 行 | `decision` | `proposal_id` | `tl_proposal_id` | `tl_approved` | `tl_approval` |
| --- | --- | --- | --- | --- | --- |
| `194116` | rejected | `runbook-7.3-summary-line` | 同 `proposal_id` | `true` | `APPROVED:warn-census` |
| `195210` | rejected | `cumulative-chain-meaning` | 同 `proposal_id` | `true` | `APPROVED:warn-census` |
| `200009` | rejected | `sparkline-legend` | 同 `proposal_id` | `true` | `APPROVED:warn-census` |
| `201007` | rejected | `decision-set-timeout` | 同 `proposal_id` | `true` | `APPROVED:warn-census` |
| `202011` | rejected | `trend-summary-latest-accepted` | 同 `proposal_id` | `true` | `APPROVED:warn-census` |

5 行里 `tl_proposal_id` 都等于本行的 `proposal_id`，而 `tl_approval` 是**同一个固定字符串**
`APPROVED:warn-census` —— 也就是说同一行里两份「TL 批准了哪个提案」指向两个不同的提案，
而两个字段都没有任何臂去读（`tl_approval` 只在 §7.45 的统计里被数过，没有 id 比对）。
这不是「少数字段可以不写」，而是「同一件事可以有四种写法，且互相不校验」。

键集本身也没有检查器：`REQUIRED`（`check_evidence.py:74-75`）的 8 个名字描述的是
`proposals_decision.json`/`no_gate.json` 这类**产物**而不是台账行（§7.43 已记：这 8 个名字里
`cycle`/`changed_files`/`timed_path_untouched`/`test_suite` 在 876 行里分别只有 1/10/3/4 行）。
`schema_version` 876 行**全是 `1`**，从没因为键集漂移而递增 —— 所以「读 `schema_version` 判断字段在不在」
是行不通的。

引用行的少数派标签时，把它当手写化石：先确认它有没有读者（多数没有），再确认它和同行的标准字段
是否互相矛盾（上表就是反例）。不要写「检查器已验证 `tl_approved`」。

### 7.48 `agent` 是自由文本：11 种写法、87 行留空，没有一条臂拿它跟分支对

台账的 `agent` 写「这一轮是谁跑的」，取值是 `record_ledger.py --agent` 的原样回声，
没有任何受控词表。写这一节时 876 行 11 种取值：

| 取值 | 行数 |
| --- | ---: |
| `agent1` | 765 |
| （空串） | 87 |
| `verification` | 6 |
| `tl` | 5 |
| `runtime-threads` | 3 |
| `gemm-linear` | 3 |
| `release-engineering` | 3 |
| `api-server` | 2 |
| `lead` | 1 |
| `attn-kv` | 1 |
| `memory-capacity` | 1 |

那 87 个空串**不是早期遗留**：51 行是 pre-schema、36 行在 schema 之后，最后几个是
`234127`、`235001`、`235003` —— 也就是说近期的轮次也会留空。空串让这一列连「按 agent 过滤」
都做不到。

更值得记的是：**行里唯一的机械证人不是 `agent`，而是 `branch` 的后缀**。每一轮的施工分支叫
`bench-dev-improved-<run>-<owner>`（`-agent1`，重试加 `-rN`），`owner` 是可校验的；
而 `agent` 只是散文。两者在 28 行里指的不是同一个东西：

- 分支后缀 `agent1`、`agent` 写 `runtime-threads`：`030001`、`031012`；
- 写 `gemm-linear`：`025005`、`163446`；写 `attn-kv`：`021011`；写 `memory-capacity`：`101004`；
  写 `api-server`：`153348`、`161911`；写 `release-engineering`：`032007`；
- 写 `tl`：`102416`、`103024`、`104154`、`105040`、`111041`；
- 写 `verification`：`025020`、`104009`、`105009`、`151625`、`154905`、`160658`；
- 反向的 8 行：分支后缀是 `r2`（重试分支）而 `agent` 写别的 —— 写 `agent1` 的 `042006`、`052008`、
  `063006`、`065006`、`084008`、`091006`、`143001-r2`，写 `runtime-threads` 的 `010008`。

这 28 行没有一条被臂报出来（`ERRORS: 0`）。

读 `agent` 的臂只有两条，两条都是「两份拷贝互抄」而不是「与事实对照」：

- **A13**（`check_evidence.py:1174-1180`）拿版本 bundle 的 `manifest.agent` 与台账行比，
  且把空串当通配（`agent_got != "" and agent_got != row`）—— 注释自己写着「all 8 real manifests
  carry ""」，实测 `benchmarks/results/versions/*/manifest.json` 有 **11** 个、**11 个都是空串**
  （那是 `version_snapshot.py:384` 读 `cycle.get("agent")`、而 `load_cycles` 从不设这个键的结果）。
  所以 A13 这一支今天是空转：通配符吃掉了全部 11 个比较。
- **A218**（`:24865-24876`）拿版本 `README.md` 头部印出来的 agent 与 `manifest.agent` 比 ——
  两个空串互比，同样空转。

没有任何一条臂把 `agent` 与同一行 `branch` 的后缀比。相邻的两条臂读的是分支的**别的属性**：
A311 读分支的 cycle 戳（§7.44 记过它的误报），A313 读分支是否还存在。因此
「这一轮谁跑的」在归档里只能从 `branch` 读到，`agent` 那一列当注释看；
引用它时不要写「记录显示是 agent1 跑的」—— 全部 876 行里有 87 行连这个字段都是空的。

### 7.49 七道闸门里有四道没人读，其中 `G6_merge` 永远是 `false`

每行都有 `gates` 块，7 个键一个不缺（878/878 行）：`G0_scope`、`G1_tests`、`G2_accuracy`、
`G3_performance`、`G4_reproducibility`、`G5_review`、`G6_merge`。它们是 `record_ledger.py:345-355`
**推导**出来的，不是从产物里读的：

```python
gates = {
    "G0_scope": bool(args.tl_approval),
    "G1_tests": None,  # filled by ci_local.sh / caller if available
    "G2_accuracy": accuracy_ok,
    "G3_performance": perf_ok,          # comparison.passed is True
    "G4_reproducibility": reproducibility(comparison),
    "G5_review": bool(args.tl_signoff) if accepted else False,
    "G6_merge": False,
}
```

`G1_tests` 随后由「`<gate_artifact 的目录>/pytest.json` 在不在」决定（`:357-361`）：
在就填 `tests_passed(那份 json)`，不在就保持 `None`。当前 878 行的分布是
`true` 661、`null` 215、`false` 2；24 种取值组合，最常见的是
`(G0 true, G1 true, G2 false, G3 false, G4 null, G5 false, G6 false)`，526 行。

**`G6_merge` 是 878/878 行的 `false`**，包括 11 个 `accepted` 行 —— 而这 11 行对应的
`benchmarks/results/versions/vNNN` 快照确实存在、确实是从 `prerelease` 上的
`--no-ff` 合入切出来的（§7.x 的发布链每轮都在做这件事）。原因是写死的字面量：
这一列不可能写 `true`，它记录的不是「有没有合入」，而是「工具作者当年还没实现这一步」。

`G1_tests` 同理不是「测试过没过」，而是「写这一行时产物目录里有没有一个 `pytest.json`」。
证据是 69 个 schema 之后的现代行（`181001-r2`、`181004`、`182004`、`183006`、`183701`、`184006` …）
今天在它们引用的目录里**都有** `pytest.json`，而它们的 `G1_tests` 记的是 `null` ——
文件是后来补上的，写入时不在。所以 `G1_tests: true` 只能读成「当时那儿有份 pytest 报告」，
不能读成「本轮测试通过」；`G1_tests: null` 也不能读成「测试没过」。

读取端只有三道：

- `check_evidence.py` 只读 `G3_performance`：A12 把它对到产物的 `passed`（`:772`），
  A150（`:13168+`）要求它与 `decision` 一致（`accepted` ⟺ `G3` 为真）。
- `check_release_state.py:142-178` 读 `G2_accuracy`，但仍会回到证据重新推导精度。
- `gate_registry.py:174` 读 `G4_reproducibility`，用于它自己的一条历史规则（`131730` 之后）。

`G0_scope`、`G1_tests`、`G5_review`、`G6_merge` 在 `check_evidence.py` 里**一次都没出现**；
`check_release_state.py` 里对它们的唯一引用是 `:43` 那个键集常量，`:199` 只检查 7 个键「在不在」，
不看取值。也就是说「七道闸门」这个形状本身是被强制的，七道闸门**是否真的开过**大半无人校验。

引用时按这个规矩：`G3`/`G2` 有下游读者，可以引；`G0`/`G1`/`G5`/`G6` 当派生装饰字段，
不要写「七道闸门全绿」这种话 —— `G6_merge` 连 `true` 都写不出来，`G1` 只说明文件在不在。

### 7.50 精度证书的两个"身份字段"可以重算：65/65 对得上，但 11 个 accepted 行里只有 3 个写全

`accuracy` 块里有两个字段是能从工作树重算的，不是自述：
`golden_sha256` 是 `benchmarks/golden/golden.json` 的 sha256（`benchmarks/check_accuracy.py:174`、
`benchmarks/bench_gate.py:348` 都是 `sha256_file(Path(ARGS.golden))`），`git_commit` 是跑门禁时的提交。
写这一节时 879 行：

- **`golden_sha256` 有 65 行写了**，65 行**全部**等于本工作树里 `benchmarks/golden/golden.json` 的
  当前摘要（前缀 `654aaf2a`）。也就是说：在这 65 次记录了摘要的运行里，golden 从未被改过 ——
  这是「没有人动过 golden」这条禁令在归档里唯一可重算的证据。
- **`git_commit` 有 75 行写了**，75 个提交在仓库里**全部存在**（`git cat-file -e <sha>^{commit}` 全通过），
  没有一个指向被 rebase/gc 掉的提交。
- 反过来，**804 行没有 `git_commit`、814 行没有 `golden_sha256`** —— 绝大多数行不带身份字段。

真正要当心的是覆盖率：`accuracy.passed: true` 的 114 行里，**49 行两个身份字段都没有**，
其中包括 **11 个 accepted 行里的 8 个**（`011820`、`031005`、`040006`、`042006`、`044012`、`081008`、
`172002`、`20261130-004831`）。只有 3 个 accepted 行把三元组写全，而它们恰好也是 11 个 accepted 行里
唯一三个 `mode: "exact"` 的行：

| 行 | `exact`/`total` | `mode` | `git_commit` | `golden_sha256` | `model_sha256` |
| --- | --- | --- | --- | --- | --- |
| `033005` | 12/12 | exact | `324e09d6` | `654aaf2a` | `f47f7117` |
| `082254` | 12/12 | exact | `710c06d1` | `654aaf2a` | `f47f7117` |
| `091641` | 12/12 | exact | `2753a9a1` | `654aaf2a` | `f47f7117` |

其余 8 个 accepted 行是 §7.28 记的遗留 4 键形状（`exact`/`passed`/`token_agreement`/`total`），
`passed: true` + `exact: 12` 是真的，但**无法回溯到哪个提交、哪份 golden、哪个模型摘要**。
所以「vNNN 的 12/12 有证书」这句话对 `v009`（`082254`）、`v010`（`091641`）、`v011`（`033005`）成立，
对另外 8 个版本（`v001`–`v008`）只能读成
「当时记了一个 `passed: true`」。

校验链要分清三层：A68（`check_evidence.py:6820-6901`，`_a68_golden` 重算摘要）只核对
**`accuracy.json` 产物**有没有钉在提交的 golden 上；A16/A17 把**台账行**与 `accuracy.json` 的这两个字段
对比；行里那一份是「已被核对过的产物的拷贝」，本身没有人再去重算。引用身份字段时，
引 `accuracy.json` 里的原件（A68 认它），不要引台账行里的副本，更不要把 8 个遗留版本说成「有证书」。

### 7.51 `failure_reasons` 是自由散文：空的列表意味着至少四种不同的事

`failure_reasons` 是一串字符串，写这一节时 880 行里 **124 行非空、756 行是空列表**。
非空的那 124 行一共 255 条字符串、**186 种不同写法**，其中 218 条（85%）带数字：

- 像标记的：`construction_timeout`（15 次）、`no_approved_proposal`（7）、`gate_not_run`（7）、
  `candidate_worktree_dirty`（3）、`no_approved_perf_variable`（5）；
- 一句话：`no_gate_burned: no approved single-variable proposal could reach perf_index>=1.0`；
- 把测量值焊进字符串：`perf_index=0.995<1.03`、`decode_b1_regressed:0.971`、
  `decode_b1.baseline.ttft_cv=0.083>0.08`（含 `cv` 的写法有 56 种）。

**空列表不是「没问题」**。按 `metrics` 的形状切开，756 个空列表至少是四种意思：

| `failure_reasons` 空 + 其它字段 | 行数 | 含义 |
| --- | ---: | --- |
| `metrics: null` | 744 | 没烧门禁，什么都没测 |
| `metrics` 有 3 个用例 | **11** | 门禁跑了并**通过** —— 正好就是 11 个 `accepted` 行 |
| `metrics: {}` | 1 | 老形状的空测量 |
| 三种之外 | — | 空列表行的 `decision` 分布：`rejected` 740 / `accepted` 11 / `inconclusive` 3 / `timeout` 2 |

反过来，非空的 124 行也不是都「失败」：其中 37 行 `metrics: null`（结构原因没烧门禁）、
10 行 `metrics: {}`、77 行才是真的测了并被拒。所以判「这一轮过没过」只能看
`metrics` 与 `decision`，`failure_reasons` 只能当注释读。

读者都在**刮字符串**，没有一条按标记解析：

- `record_ledger.py:129` 把精度身份不一致的条目**追加**进这个列表（`comparison["failure_reasons"] += unbound`）；
- A12（`check_evidence.py:106` 的 `A12_COPIED`）把它当整块字符串与产物比；
- A42（`:5179-5182`）把它与 `notes`、`approved_proposal` 拼成一段文本再跑正则；
- `:11746-11777` 从这串散文里**正则抓** `perf_index=` 与 1.03 这个门槛，抓不到才报错。

历史教训就写在工具里：`gate_registry.py:5-8` 记着 `131730` 之前的记账器把 G4 写成
「`failure_reasons` 里没有 `cv` 两个字母」，于是**根本没烧门禁**（`metrics` 为 `null` 或 `{}`）的
23 个轮次也拿到了绿方块；`:266` 把这句话原文印进发布表。这正是「用空的散文槽当布尔」的代价 ——
空列表既可能是「通过」，也可能是「没测」，两者在字符串层面无法区分。

### 7.52 账本里没有 B8：唯一的性能标量只活在产物里

每轮结果摘要都写 `B8 <a>→<b> tok/s`，读起来像是账本里的一个字段。它不是。把
`benchmarks/ledger/*.json` 全部 881 行读一遍，**没有任何一行的键名含 `b8`**（大小写
不敏感统计：命中 0 行）。真正的 B8 只写在 `benchmarks/results/gates/<id>/no_gate.json`
里：775 个带 `no_gate.json` 的门禁目录中 730 个有 `b8_tok_s`，45 个没有。账本能见证
的性能量只有 `perf_index` 一个。

**账本侧的两个状态。** 881 行的 `perf_index` 是：740 行常量 `1.0`（哨兵值）、51 行
`null`、88 行各不相同的实数。这 88 行**恰好**就是 `metrics` 是非空字典的那 88 行，一一
对应，没有例外；其余 793 行（782 行 `metrics:null` + 11 行 `metrics:{}`）拿不到任何
可复算的比值。也就是说"账本里有一个实数 perf_index"与"账本里有一份三臂测量"是同一句
话，`record_ledger.py:403` 只是把 `comparison.json` 的 `metrics` 原样搬进行里，行自己
不新增任何性能字段（该脚本的固定字典 `:377-421` 里没有 B8，也没有 `b8_basis`）。

**产物侧的三四种写法。** 730 份 `b8_tok_s` 的取值形状不统一：553 份是两位小数
（其中 449 份是同一个值 `78.76`）、87 份是四位小数（如 `79.2357`）、90 份是未截断的
浮点（如 `80.25020714912088`）。同一个字段在同一批产物里同时承担"本轮实测候选值"、
"所引 accepted 版本的候选值"和"整份复制来的常量"三种语义，而字段本身不标注是哪一种，
只有旁边的 `b8_basis` 散文能解释——那正是 §7.44 记过的第二个散文槽。

**谁在读它。** 三个读点都不在账本上：A124 的 `A124_FIELDS`（`check_evidence.py:11191-11193`）
与 A169 的 `A169_FIELDS`（`:14725-14727`）把 `b8_tok_s` 放进"同一个门禁目录里两份产物
必须一致"的字段表，比的是 `no_gate.json` 与 `proposals_decision.json`；A121
（`:10954` 的 `A121_TOL`、`:10978` 起的 `check_b8_provenance`）只解析散文里
`X is vNNN's decode_b8 candidate` 这一种自证句式，拿它去对 `versions/vNNN/` 冻结
`metrics.csv` 的 `candidate` 格。没有任何一条读点会问"这个数在账本里吗"，因为账本里
根本没有这个键。

**可复算性因此断在产物层。** `check_release_state.py:145-159` 会给每个 accepted 行
从它自己的 `metrics` 重推 `perf_index`，推不出来就报
`no derivable b1/b8/prefill ratio block`；`:206` 再把不一致汇总成
`perf_index disagrees with the row's own metrics`。但这套复算只覆盖 accepted 行，
而且它的输入就是账本行自己的 `metrics`——对 793 行没有 `metrics` 的记录，连"重推"这个
动作都不存在。于是摘要里的 B8 是**唯一一个既不在账本、也没有任何跨产物读者**的头条
数字：它由每轮的 `no_gate.json` 手写，449 份复制同一个常量，而账本对它的全部见证是
"这一行没有这个字段"。

**计数口径。** 本节的 881 是 `benchmarks/ledger/*.json` 的文件数；"含 `b8` 的键"是对
每行 `set(row.keys())` 做小写子串匹配后取并集，结果为空集；`b8_tok_s` 的 730/775 是
对 `benchmarks/results/gates/*/no_gate.json` 逐个 `in` 判定；两位/四位/其它小数的划分
按字面小数位数统计（`78.76` 记两位，`79.2357` 记四位，`80.25020714912088` 记其它），
不按数值大小分箱。`perf_index` 的三类划分按 `str()` 后是否等于 `1.0`、是否 `None`、
其余为实数。这些数字只对这 881 行 + 775 个目录的当前快照成立；账本追加后必须重数。

### 7.53 rounds 是逐轮轨迹，但行的 perf_index 不是它的几何平均

`rounds` 是账本里唯一逐轮留痕的字段：882 行里有 60 行带它，**每行恰好 4 条**，240 条
轮记录，键集合固定为 7 个（`round`/`order`/`start_order`/`decode_b8`/`decode_b1`/
`prefill_512`/`perf_index`）。读法很自然——四轮指数取几何平均就是本轮的 `perf_index`。
不是。60 行里**没有一行**满足这个等式，最大偏差 0.0309，而这已经够跨过 1.03。

**逐轮这条线本身是自洽的。** 240 条轮记录里，每条的 `perf_index` 都等于它自己三个比值
的立方根，240/240 无例外（A65 在 `check_evidence.py:6461-6463` 用 `A65_CASES` 对
`comparison.json` 做的正是这条恒等式，见 `:6487` 起的 `check_gate_arithmetic`）。行的
`perf_index` 则是另一条式子：60/60 等于 `metrics` 里三个**池化**比值的立方根。两条式子
各自成立，输入不同，所以数值必然不同——问题不在算错，而在"逐轮轨迹"与"头条数字"之间
没有定义上的桥：前者是四次独立测量的散布，后者是一次池化估计。

**两类字段其实是设计常量。** 240 条轮记录的 `order` 序列在 60 行里完全相同
（`ABBA`,`BAAB`,`ABBA`,`BAAB`），`start_order` 序列也完全相同
（`baseline-first`,`baseline-first`,`candidate-first`,`candidate-first`），
四个（`order`,`start_order`）组合各出现恰好 60 次。也就是说这两个字段记录的是
`run_gate.py:532` 那段 A/A 校准定下的**排程设计**（谁先启动会有偏移，所以前半程与
后半程对调），不是本轮的观测；任何想用它们区分两轮的做法都读不出差异。

**1.03 判定会因口径翻转。** 按行 `perf_index` 数有 19 行过线，按四轮几何平均数只有
18 行。翻转的三行都判 `rejected`：`111224`（行值 `1.0316442212805603`，过线；四轮均值
不过线）、`170725`（行值 `1.0277828306106862`，不过线；四轮均值过线）、`210135`
（行值 `1.0311317773611344`，过线；四轮均值不过线）。三行都没有合入，所以历史结论
不受影响；但这说明"门禁是否过线"取决于读哪一列，而账本从不声明该读哪一列。

**谁在读。** A65 只读单个 `comparison.json` 内部两条式子（逐轮 vs 逐轮比值、顶层 vs
池化比值），A70（`check_evidence.py:7048`、`:7135-7156`）用 `config.rounds` 对
`len(rounds)`，`:7839` 一带用 `reps * rounds * 2` 对样本条数，A12（`:106-108`）把
`rounds` 整块抄进行里要求与产物一致。这四条都在问"这份轨迹是否完整/是否被忠实复制"，
没有一条问"这四轮的几何平均与行里那个数是什么关系"——因为按当前定义它们本来就不必
相等，而账本没有任何字段说出这件事。

**计数口径。** 60 是 `isinstance(row["rounds"], list)` 的行数（其余 822 行为 `null`）；
"每行 4 条"是全量统计而非抽样；几何平均用 `exp(mean(log(x)))`，比较容差取相对 `1e-6`，
60/60 全部超出，不是边界噪声；阈值比较两侧都直接与字面量 `1.03` 比，不取整、不加容差；
`order`/`start_order` 的"序列完全相同"是对 60 行元组做集合去重后只剩 1 个元素。本节
数字只对当前 882 行的快照成立。

### 7.54 29 行拿同一个 commit 和它对跑：baseline.sha 与 candidate.sha 相等

门禁的意义是"候选相对基线"。账本里有两个身份块说清这两条臂是谁：`baseline`
（`ref`/`sha`/`worktree`）和 `candidate`（`repo`/`sha`/`branch`/`dirty`，个别行多一个
`commit_created`）。883 行里 102 行同时有两个块，其中 **29 行的两个 `sha` 字符串完全
相同**——基线臂和候选臂指向同一个提交，测的是 A/A 而不是 A/B。

**这 29 行不是一个无害的小类。** 15 行带着完整 `metrics` 和一个实数 `perf_index`，
14 行的 `metrics` 为空所以 `perf_index` 为 `null`。判定分布是 27 个 `rejected` + 2 个
`inconclusive`，**没有一个 accepted**——但这不是因为有人拦住了同源对跑，而是因为别的原因
先把它们刷掉了。最刺眼的一行是 `111224`：两个臂的 `sha` 都是
`6c1266fe423188e606a768a77ca6770aa8c80136`，它报出的 `perf_index` 是
`1.0316442212805603`，**已经在 1.03 之上**；它被拒的唯一理由是测量散度
（`decode_b1.baseline.ttft_cv=0.090>0.08`）。换句话说，一条"自己跑赢自己"的记录差一点
就以噪声冒充了加速比，而挡住它的是 cv 阈值，不是"两条臂其实是同一个提交"这个事实。

**见证字段本身的形状也不齐。** `baseline` 的键集合有两种：95 行是
`ref`/`sha`/`worktree`，7 行没有 `worktree` 键；`worktree` 取值 88 行是真实路径、7 行是
`null`。`candidate` 有 96 行是四键，6 行多一个 `commit_created`——这 6 行的
`commit_created` 全是 `false`，没有一行是 `true`，所以这个键在出现过的每一行里都是常量。
`dirty` 为 `true` 的只有 3 行（§7.40 记过）。

**谁在读这两个 sha。** A13 的 `_a13_scalars`（`check_evidence.py:1051-1068`）把两个 sha
各拷一份成 `baseline_sha`/`candidate_sha`，用来跟**版本 manifest** 里那一份逐字段比；
A22 的同一段逻辑（`:4557-4565`）也是拿 manifest 的 `candidate_sha`/`baseline_sha` 分别去
对行里的块。两处都是"行 ↔ manifest"的一对一核对，**没有一处把行的两个 sha 互相比**。
性能侧同理：`metrics` 把两侧的数值都复述了一遍，却不复述它们的身份，于是"两条臂数值
不同"永远成立，"两条臂其实是同一个提交"永远没人问。

**计数口径。** 102 是同时存在 `baseline` 与 `candidate` 两个字典的行数（781 行两者皆
`null`）；29 是同源行数，判据是两个 `sha` 字段直接字符串相等，两个都是 40 位完整
hash，不做前缀比较、不解析 `ref`；15/14 按该行 `metrics` 是否为非空字典划分；判定分布
按 `decision` 字面值统计；`worktree` 的 88/7/7 分别是"真实路径"/"值 null"/"键不存在"；
`commit_created` 的 6 行是对 `candidate` 键集合做出现次数统计得到的。本节只对这 883 行
的当前快照成立。

### 7.55 accuracy.passed 缺席的 763 行里，有两行自己的证书写着 passed

账本行有一个 `accuracy` 块，883 行带它，只有两种形状：780 行九键
（`passed`/`exact`/`total`/`token_agreement`/`mode`/`git_commit`/`model_sha256`/
`golden_sha256`/`invalid_token_ids`），103 行四键。`passed` 的取值是三态：
`true` 114 行、`false` 6 行、`null` **763 行**——缺席才是众数。行是照抄
`comparison`（`record_ledger.py:406-416` 逐字段 `accuracy.get(...)`），所以
`null` 的含义是"那份 comparison 没写"，不是"这一轮没跑精度"。

**两行就是反例。** `exact == 12 and total == 12` 的行有 116 行，`token_agreement`
恰好为 `1.0` 的也正好是这 116 行（两个集合完全相等），但 `passed` 为 `true` 的只有
114 行——差的正是 `042613` 与 `044045`。这两行的 `accuracy` 块写着 `exact: 12`、
`total: 12`、`token_agreement: 1.0`、`invalid_token_ids: 0`，唯一缺的是那个布尔；
而同目录的 `accuracy.json` 明确写着 `passed: true`、`exact: 12`、`total: 12`。两份
文件在同一个门禁目录里给出相反的可读性：看账本的字段会得到"没测"，看证书会得到
"12/12 通过"。两行都判 `rejected`、`perf_index` 为 `1.0`、`failure_reasons` 为空，
所以它们不进入任何 accepted 通道。

**分母在、分子不在的还有三行。** `total == 12` 而 `exact is None` 的是 `000002`、
`234625`、`235159`，三行 `passed` 都是 `false`。也就是说"这一轮扫了 12 个用例"这句话
写了，"命中几个"没写；读者无法把 0/12 与"没算"分开。

**这个布尔不是本轮判决。** `accuracy.passed` 为 `true` 的 114 行里，只有 11 行是
accepted，97 行是 rejected，6 行是 inconclusive——它是"精度子门"的结论，跟本轮
`decision` 解耦，读它当判决会读反 97 行。

**谁在读。** A12 的 `_a12_view`（`check_evidence.py:755-773`）把这四个精度叶子从
`comparison` 抄成一份视图跟行比，比的是"行是否忠实复制了那份 comparison"——两份都为
`null` 时它无话可说，而经手人从来不是 `accuracy.json`。A16（`:1990-2040`）确实要求
`exact == total` 且 `passed is True`，但它只遍历 `decision == "accepted"` 的行（11 行），
读的也是证书而不是行。`:6055-6109` 那一带只在"行声称有精度结果而 `accuracy.json`
不存在"时报错；这里证书存在、结论相反，不在它的射程内。

**计数口径。** 883 是带 `accuracy` 字典的行数（884 行里 1 行为 `null`）；九键/四键按
`tuple(sorted(block))` 去重计数；`passed` 的三态按 `is True` / `is False` / 其余
（含键缺失）划分——本快照里没有"键缺失"的情形，`null` 都是显式写出的；"116 行两个集合
相等"是用集合相等判定的，不是仅比数量；`(None, 12)` 与 `(12, 12)` 都按字面值判等，
`12.0` 视为相等（本快照无浮点形态）。本节只对 884 行的当前快照成立。

### 7.56 lane 块里中心量只有中位数，而 CV 的分母是均值

`metrics` 在 885 行里是 `None` 786 行、`dict` 99 行，其中 88 行三车道齐全、11 行是空
`{}`（`043001-r2` 之前的空 dict 计数见 §7.52）。88 行 × 3 车道 × 2 侧 = 528 个 lane
块，每个块恒为同样 9 个键：`out_tok_s` / `decode_tok_s` / `primary_tok_s` /
`primary_tok_s_values` / `primary_tok_s_cv` / `ttft_p50_ms` / `ttft_values` / `ttft_cv` /
`samples`，528/528 无一例外，没有第 10 个键，也没有缺键的块（键集形状只有 1 种）。

**1）报告值全是中位数，不是均值。** `scripts/run_gate.py:312-320` 的 `collect()` 逐字段
写死：`out_tok_s` 是 `median(out_values)`（`:312`）、`primary_tok_s` 是 `median(primary)`
（`:314`）、`ttft_p50_ms` 是 `median(ttft_values)`（`:317`）、`samples` 是 `len(primary)`
（`:320`），而 `median()`（`:279-281`）就是 `statistics.median`。归档里可复算：把每块自己的
`primary_tok_s_values` 取中位数，与 `primary_tok_s` 相对误差 <1e-9 的是 **528/528**；换成
算术均值则 **0/528**。`ttft_p50_ms` 与 `median(ttft_values)` 的 528/528 相对误差是 0.0。
所以任何一个"B8 tok/s 是这 8 个样本的平均"的说法都与产物不符；`RELEASE_STANDARD.md:134`
的"取中位数"才是对的，`:331` 把 `median` 与 `CV` 并列列出也是对的。

**2）但 `*_cv` 的分母是均值。** `cv()`（`run_gate.py:284-291`）用 `statistics.fmean` 与
`statistics.pstdev`，即总体标准差除以均值；`collect()` 在 `:316`、`:319` 把同一个
`primary`/`ttft_values` 列表交给它。实测同样可判：`primary_tok_s_cv == pstdev/mean` 是
**528/528**，`== pstdev/median` 是 **0/528**（`ttft_cv` 同结论）。于是同一块里"中心量"是
中位数、"离散度"却围绕均值——中位数与均值一旦分开，`primary_tok_s_cv` 就不是"报告值周围的
抖动"。差得最多的一格是 `023149` 的 `prefill_512.candidate`：中位 0.8810、均值 0.9466，相对
差 **6.92%**，而它的 `primary_tok_s_cv` 仍按均值算；528 块里有 **102** 块中位与均值差超过
1%。引用某行的 CV 时必须写成"围绕该侧样本均值的总体标准差"，不能写成"围绕该行的
`primary_tok_s`"，否则在 102/528 块上会差出 1% 以上。

**3）两侧关系可闭式复算。** `ratio_tok_s` 等于 `candidate.primary_tok_s /
baseline.primary_tok_s`，`decode_b8` 与 `decode_b1` 合计 **176/176** 精确成立（`run_gate.py:454`
就是这么算的）；`prefill_512` 的 `ratio_ttft_base_over_candidate` 等于两侧
`ttft_p50_ms` 的反比，**88/88** 成立。`primary_tok_s` 本身只是按车道取的别名：
`prefill_512` 两侧 `decode_tok_s` 全为 `None` 且 `out_tok_s == primary_tok_s`（**176/176**），
两条 decode 车道反之——`out_tok_s` 与 `primary_tok_s` 不同值（**352/352**），
`decode_tok_s == primary_tok_s`（**352/352**）。`collect()` 的 `primary = decode_values or
out_values`（`:311`）就是这个别名的出处，A149 在 `check_evidence.py:13139-13144` 把
"prefill 侧的 `decode_tok_s` 必须是 `null`" 单列成校验项，与 176/176 的观测一致。

**4）`samples` 只被一半校验覆盖。** A66（`check_evidence.py:6602-6672`）把
`samples` 与 `len(primary_tok_s_values)` 对齐，不一致记 `A66-dispersion-drift` 的 WARN
（`:6664-6672`），528 块上漂移 0 次；但它只比 `primary_tok_s_values` 这一个向量，同一块里的
`ttft_values` 长度无人对齐。这两条向量在归档里恰好总是等长——`len(primary_tok_s_values) ==
len(ttft_values)` 是 **528/528**，且两者都等于 `samples`（各 528/528）——所以未校验的那一半
目前没有被打破，但这属于"观测成立、机制未守"，写证据时要分清楚。样本数本身不是常量：
516 块 n=8、**12 块 n=6**，且 n=6 只出现在两行——`010008`（inconclusive）与
`20261130-004831`（accepted，即 v001 那一版）。也就是说 11 个 accepted 行里 10 行 n=8、
1 行 n=6，而 `max_cv` 这条闸门对 n=6 与 n=8 一视同仁。

**5）`kind` / `rounds` / `gate_artifact` 是同一件事的三个投影。** 88 个真实 lane 行里，
`kind == "gate_comparison"`、`rounds` 非空、`gate_artifact` 是字符串，三条恰好同时成立且
各 **60** 行；其余 **28** 行三者同时缺席（`kind` 为 `None`、无 `rounds`、`gate_artifact` 为
`None`）。按判决拆：60 行里 accepted 4 / rejected 54 / inconclusive 2，28 行里 accepted 7 /
rejected 17 / inconclusive 4。所以"有逐轮记录"与"命中几次门禁"是同一批行，引用 §7.53 的 60 行
rounds 分母时不必再筛 `kind`。

计数规则：lane 块总数 = 非空 `metrics` 行 × 6（不是 × 3）；"中位数成立"的分母是 528 个块而
不是 88 行；CV 分母是均值，与 `primary_tok_s` 的中位数不是同一套矩；`samples` 的对齐只对
`primary_tok_s_values` 生效。以上全部只用归档行内字段与 `run_gate.py` / `check_evidence.py`
的常量复算，未跑门禁、未改阈值。

### 7.57 `model` 块只有四种形状，记录身份的 60 行恰好就是跑过门禁的 60 行

886 行里 `model` 是 `null` 的 59 行、是 dict 的 827 行，而这 827 行按 `path` 的类型再分三
类，四类合计正好 886，没有第五种：`model: null` 59 行、`{path: null, sha256: null}` 723 行、
`path` 本身又是一个 model 块 44 行、真正带路径与哈希 60 行。

**1）真身份只出现在 60 行，且是全档同一个值。** 这 60 行的 `model.path` 恒为
`/data/home/lucasbai/models/Qwen3-0.6B`（60 个不同值只有 1 个），`model.sha256` 恒为
`f47f71177f32bcd101b7573ec9171e6a57f4f4d31148d38e382306f42996874b`（60 个不同值只有 1 个），
`config.threads` 恒为 8。这个 sha 不是自说自话：`run_gate.py:588-589` 就是对本机
`model.safetensors` 跑 `sha256sum`，本机实测同一个 64 位十六进制串。所以"这 60 行记录的是哪份
权重"是可复算的，路径里也没有出现早前讨论过的另一种家目录拼写（§7.40 一带已 refuted 的
symlink 议题在这里再确认一次：60/60 单一路径）。

**2）这 60 行就是 §7.56 里的那 60 行。** 按 `kind` 交叉：真身份的 60 行全是
`kind == "gate_comparison"`；`model: null` 的 59 行 `kind` 全为 `None`（版本快照行）；
`{path: null}` 的 723 行与嵌套的 44 行全是 `kind == "no_gate"`。所以"`model` 有身份"与"有逐轮
记录"是同一批行——§7.56 第 5 条给出的 60/28 分界在这里有第四个同构投影，引用时不必再筛
`kind`。

**3）44 行的 `path` 里套着另一个完整的 model 块。** 形状是
`{"path": {"path": null, "sha256": null}, "sha256": null}`——写者把整块当成了路径字段的值。
这 44 行分布很散（`000007` 起、`235006` 止，按文件名排序贯穿全档），全部是
`no_gate` + `rejected`，且 `provenance` 与 `metrics` 都缺席。全档唯一读 `model.path` 的校验
是 A20（`check_evidence.py:2325-2400`）：它只遍历 `versions/vNNN/manifest.json` 里登记的
`run_id`（`:2352-2365`），并且对没有 `config`/`provenance` 的行按 legacy 直接跳过
（`:2378-2381`）——这 44 行两条豁免都命中，所以从未被那条 `str(model.get("path") or "")`
（`:2387`）读到。这条要按"潜在"记：如果某一行的 `path` 是这种嵌套形状、同时又带上了
`config`/`provenance` 并且被 accepted，`:2387` 会把整个字典的字符串当成 basename 去和
`contract.model` 比，必然报漂移；现在没报是因为它进不了那两层的入口，不是因为它被校验过。

**4）accepted 行里记录身份的是少数。** 11 个 accepted 行中 4 行（都是
`gate_comparison`）带路径与哈希，另外 7 行（`20261130-004831`、`011820`、`031005`、`040006`、
`042006`、`044012`、`081008`，即 v001–v007）`model` 整块是 `null`。也就是说"这版是用哪份权重
跑出来的"在 7 个已落地版本上无法从行本身回答，只能靠版本快照或本机现状去推，引用时必须标成
不可复算。

计数规则：`model` 是 dict 不等于"记录了身份"——827 个 dict 里 767 个 `sha256` 为 `null`
（723 个平铺 null + 44 个嵌套 null），真正有值的分母是 **60**；四种形状
60 + 44 + 723 + 59 = 886 可以当作行总数的一条自检式；`model.path` 的类型检查目前没有校验项
覆盖，只有 A20 那条按 accepted 版本行取值的绑定。以上全部由归档行内字段、`run_gate.py` 的
哈希命令与一次本机 `sha256sum` 复算，未跑门禁、未改阈值。

### 7.58 `provenance.argv` 是十种命令行，`out` 那项只在 31 行指向本行自己的归档目录

`provenance` 是 dict 的行恰好 60（887 行里其余 827 行整块缺席），键集只有两种：48 行 6 键
（`argv`、`gate_script_sha256`、`python_version`、`torch_version`、`platform`、`cpu_count`），
12 行多出 `env_start`/`env_end` 共 8 键。四个环境常量在 60/60 上完全一致：`cpu_count` 32、
`torch_version` `2.15.0+cpu`、`python_version` `3.11.6`、`platform`
`Linux-6.6.119-49.27.tl4.x86_64-x86_64-with-glibc2.38`；`argv[0]` 也 60/60 是同一个绝对路径。
所以"这 60 行跑在同一台机器同一个解释器上"是可复算的。

**1）`argv` 不是一条命令行的拷贝。** 60 行里出现的选项集合有 **10** 种，重复度最高的一种只有
23 行；`rounds` 那一项 60/60 都是 `4`（正好印证 §7.53 里"每行 4 条 round 记录"的前提），
`reps` 那一项只在 35 行出现、另外 **25** 行整项缺席，`run-id` 出现 **33** 行而其中 **31** 行
的值等于本行 id（例外是 `113627` 与 `122003`，`argv` 里分别写着 `aa9_113627` 与
`aa10_122003`），`golden` 只出现 1 次（`231304`）。`accuracy` 开关出现 **58** 行，而
`accuracy.passed` 为 `true` 的也正好是这 **58** 行——两条计数互为交叉验证：`113627` 与
`122003` 既没开这个开关，`accuracy` 块也整体是 `null`（§7.55 的三态在门禁行上的分布就是
58 真 / 2 空 / 0 假）。A70（`check_evidence.py:7080-7120`）把开关的"出现与否"绑定到
`config.accuracy`，把 `reps`/`rounds` 分别绑定到 `config.reps`/`config.rounds` 与
`rounds` 数组长度，所以这 58/2 的对应是被校验过的；缺项的行按 legacy 跳过而不判错。

**2）`out` 那项不是归档位置。** 以 `benchmarks/results/gates/<本行 id>` 为值的只有 **31**
行；**26** 行的值在 `/tmp/` 下（`/tmp/gate001005`、`/tmp/aa9_113627` 之类），另外 3 行是
`benchmarks/results/gates/045005/gate.json`、`benchmarks/results/gates/231304/gate.json` 与一个
`dsh_output/cycle-215701/...` 路径——后两者把文件当成了目录。真正说明"这一行的对比产物在哪"
的是 `gate_artifact`：**58** 行写成规范的
`benchmarks/results/gates/<本行 id>/comparison.json`，2 行（`124848`、`130141`）写成
`/tmp/...`，而且这两个路径在本机**并不存在**。把 `dirname(gate_artifact)` 与 `argv` 的 `out`
对齐，33 行相等（其中 2 行是那两条 `/tmp`）、**27** 行不等。计数规则：要定位产物只认
`gate_artifact`；`argv` 的 `out` 只是当时那个进程写的临时目录，60 行里有 29 行不在归档里。

**3）测量脚本的身份记了 6 个不同摘要，没有一个等于今天的文件。** `gate_script_sha256` 在 60
行里取到 **6** 个不同值，分布是 28 / 17 / 12 / 1 / 1 / 1；三组多值行的 id 区间互相交叠
（28 那组 `045005`–`231304`，17 那组 `001005`–`215701`，12 那组 `033005`–`130001`），
所以"从行 id 猜是哪版门禁"不成立。本机现存的 `scripts/run_gate.py` 摘要与这 6 个值**全不
相同**，也就是说没有任何一行记录的是树里这份实现；能验证的只有"该摘要是否为某个历史提交里
的内容"，这一点由 A73（`check_evidence.py:7560-7640`）负责，它把仓库里所有历史内容加工作区
一起收进来做成员判断。

**4）起止负载只有 12 行有，且与某一版实现重合。** 带 `env_start`/`env_end` 的 12 行恰好就是
上面 12 那一组（`a25e61a9…`）的行，两组集合完全相等；每行两侧都是 3 个浮点数（就是
`os.getloadavg()` 的三元组），A153（`check_evidence.py:13361-13422`）要求恰好三个有限非负数、
并且必须成对出现。其余 48 行没有这对快照，规范里"起止负载"的要求在那些行上无从核对。

**5）`out` 那一项没有任何校验读它。** 读 `argv` 的手臂分三处：A70（`check_evidence.py:7080-7120`）
绑 `reps`/`rounds`/精度开关三件事到 `config`，A75（`:7724-7760`）绑 `baseline-ref`、
`model`、`candidate-repo` 三件事到行里的 `baseline.ref`/`model.path`/`candidate.repo`，
A13 的两个取值函数（`:988-997`、`:1015-1040`，调用点 `:1116-1118`）只对带 manifest 的
accepted 版本行生效。**`out` 不在任何一条绑定里**，`gate_artifact` 与它的关系也没有校验项；
60 个有 `argv` 的行里被 A13 覆盖的只有 4 行（`033005`、`082254`、`091641`、`172002`）。
所以第 2 条那些 `/tmp`、把文件当目录、以及 `gate_artifact` 指向本机不存在路径的行能一直留在
档里：不是被判过没问题，而是没有人拿 `out` 与归档位置对过。

以上全部由归档行内字段、`check_evidence.py` 的取值点与一次本机文件比对得出，未跑门禁、未改
阈值。

### 7.59 `config` 是冻结的验收函数：18 个键里 15 个常量，3 处变化各自能对上 `argv`

`config` 是 dict 的行也是 **60**（888 行里其余 828 行整块缺席），而且只有 **1** 种键集形状：
18 个顶层键，60/60 完全相同。其中 **15 个在 60 行里取值恒定**——`min_perf_index` 1.03、
`max_cv` 0.08、`min_samples` 2、`reps` 1、`rounds` 4、`threads` 8、`prefix_cache` false、
`burn_in` 1、`cooldown` 2.0、`sentinel_min_ratio` 0.9、`sentinel_max_cv` 0.2、`cases`
恒为三条车道、`sentinel_cases` 恒为空列表、`floors` 恒为 `{decode_b1:0.98, decode_b8:0.98,
prefill_512:0.95}`、`order` 恒为同一句
`warm engines, ABBA x rounds, two passes with opposite start order`。

**1）`floors` 与规范表逐格一致。** `RELEASE_STANDARD.md:256-258` 的 `T_b1` 0.98、`T_b8` 0.98、
`P_512` 0.95 与 60/60 的 `floors` 完全对上（`:27` 的 G3 行是同一组数字）。`order` 那句话也与
§7.53 数出来的 `ABBA,BAAB,ABBA,BAAB` 顺序自洽：60 行的 `order` 都是同一句，说明这 60 次门禁
用的是同一种采样编排，而不是各写各的。

**2）只有 3 个键会变，且每个变化都能指到具体行。** `accuracy` 58 行 `true` / 2 行 `false`，
两个 `false` 正是 §7.58 里 `argv` 不带精度开关的那两行（`113627`、`122003`，它们的
`accuracy` 块整体是 `null`）；`golden` 59 行是绝对路径，唯一的相对路径
`benchmarks/golden/golden.json` 属于 `231304`——正是 §7.58 里唯一在命令行上多带 `golden` 一项
的那行；`consistency` 59 行是 4 键（多一个 `enforced: true`），唯一的 3 键行是 `172002`。
换句话说，"验收函数有没有变"这件事在归档里是可枚举的：三处变化、四处例外行，其余全同。

**3）规范的枚举比产物少 8 个顶层键、1 个嵌套键。** `RELEASE_STANDARD.md:294-298` 说 `config`
"会原样记录上表所有阈值"，随后列了 10 个名字，并把 `consistency` 写成 `{enabled,rule,threshold}`
三键；产物实际是 18 个顶层键，`consistency` 在 59 行里是 4 键（多 `enforced`）。差集是
`cases`、`order`、`prefix_cache`、`reps`、`rounds`、`threads`、`min_samples`、`sentinel_cases`
这 8 个顶层键——它们不是阈值，是"怎么跑"的常量，规范那句话的语境（阈值）不算错，但按那份清单
去数键会少数 8 个，按它去数 `consistency` 会少数 1 个。写引用时要么照产物列 18 个，要么明确
说"规范列的是阈值子集"。

**4）`sentinel_cases` 60/60 是空列表，这让那类声明无从核对。** 规范 `:298` 举的 `011820`
是"accepted 但 CV 0.128/0.115，仅凭 `reason` 一句话声称 sentinel 案例"——而 `011820` 属于没有
`config` 的那批（`kind` 为 `null` 的版本快照行），所以它既没有 `sentinel_cases` 也没有
`max_cv` 可查；有 `config` 的 60 行里 `sentinel_cases` 全是空列表，`sentinel_min_ratio` 与
`sentinel_max_cv` 虽然都记着 0.9 / 0.2，却从未被任何一行启用过。计数规则：说"这一轮用了
sentinel 判定"必须有非空 `sentinel_cases`，60 行门禁行里这样的一行都没有。

**5）`reps`/`rounds`/`threads` 的常量与其它块互相咬合。** `rounds` 4 与 §7.53 的 240 条 round
记录（60 行 × 4）、与 §7.58 里 60/60 的 `rounds` 命令行项三方一致；`reps` 1 与
`primary_tok_s_values` 每侧 8 个样本（§7.56：4 round × 2 pass × 1 rep）自洽，而 `argv` 里那
一项在 25 行缺席并不影响 `config.reps` 仍是 1；`threads` 8 与 `model` 那 60 行的
`config.threads` 8（§7.57）是同一个字段的两次读取。以上全部由归档行内字段与规范表格比对得出，
未跑门禁、未改阈值。

### 7.60 `gate_artifact` 指向自己的产物，但 69 份 `comparison.json` 里只有 32 份的 `run_id` 等于所在目录名

`gate_artifact` 是 str 的 **830** 行、是 `null` 的 **59** 行，而这 59 行与 `model` 整块为
`null` 的 59 行是**同一个集合**（`010008`、`011820` 那批版本快照行）。830 个路径按文件名分三
类：`no_gate.json` **764**、`comparison.json` **60**、`proposals_decision.json` **6**；按是否
存在分，764 + 6 + 58 落在盘上，只有 **2** 个 `comparison.json` 指向的路径不存在
（`124848`、`130141`，§7.58 已记）。

**1）六行把产物指针写成了提案决定文件。** `224009`、`225006`、`230007`、`231008-r2`、
`232007`、`233007` 这 6 行都是 `no_gate`，却把 `gate_artifact` 写成自己目录下的
`proposals_decision.json`，而不是像另外 764 行那样写 `no_gate.json`。两份文件都在盘上，所以
"路径存在"这一层校验不会报；区别只是这 6 行的指针指向的是 TL 的决定而不是门禁记录。计数规则：
按 `gate_artifact` 的文件名统计产物类型时，`no_gate` 行的分母是 770 而不是 764+6=770——
两者都指向同一个目录里的不同文件，别把 6 当成异常文件缺失。

**2）目录名与 `comparison.json` 的 `run_id` 只有 32 份一致。** `benchmarks/results/gates/`
下 **854** 个目录，其中 **69** 个有 `comparison.json`。这 69 份里：32 份的 `run_id` 等于目录
名；**33** 份是 `20261203-005603` 这种"日期-时刻"形式（目录名却是 `004224` 这样的
`HHMMSS` 编号）；还有 4 份是别的写法（`113627` 里写 `aa9_113627`、`122003` 里写
`aa10_122003`、`105009` 里写 `aa-105009`、`104009` 里写 `repro-v007`）。所以**不能**用
`comparison.json` 的内部 `run_id` 去 join 归档行，只能用行里的 `gate_artifact` 路径反查目录；
§7.58 里"`gate_artifact` 才是位置"这条在这里得到第二重印证。

**3）目录比行多、行比目录多，两头都不对齐。** 854 个目录里有 **1** 个没有对应的 ledger 行
（`aa_calibration`）；反过来 **36** 个 ledger 行没有目录，且这 36 行的 `kind` 全是 `null`、
`gate_artifact` 全是 `null`（即上面那 59 行里的 36 行，另外 23 行虽无产物指针但目录存在）。
另外有 **11** 个目录存着 `comparison.json` 却不被任何行的 `gate_artifact` 引用：
`054005`、`063006`、`104009`、`105009`、`111014`、`112001`、`120804`、`122800`、`123839`、
`124848`、`130141`（后两个与 §7.58 的两条 `/tmp` 指针是同一批目录）。也就是说"归档里有 69 份
对比产物"和"有 60 行说自己跑过门禁"是两个不同的分母，差集正是这 11 个目录减去 2 个缺失指针。

**4）行内的 `kind` 与指针文件名一致。** 60 个引用 `comparison.json` 的行，`kind` 全是
`gate_comparison`（判决 54 拒 / 4 收 / 2 不确定）；764 + 6 个引用别的文件的行，`kind` 全是
`no_gate`。所以"`gate_artifact` 的文件名"可以作为 `kind` 的第四个同构投影（前三处见 §7.56
第 5 条、§7.57 第 2 条、§7.59），而这 6 行是这条投影里唯一的内部不一致——它们仍是
`no_gate`，只是指针指错了同目录的另一个文件。

以上全部由 `benchmarks/ledger/` 与 `benchmarks/results/gates/` 的目录/文件枚举、以及每份
`comparison.json` 的 `run_id` 字段比对得出，未跑门禁、未改阈值。

### 7.61 `gates` 是唯一 890 行全有的块：G3 为真与"被接受"是同一个集合，G6 恒为假

`model`、`provenance`、`config` 都只覆盖 60 行，`test_suite` 只有 4 行，`accuracy` 883 行，
而 `gates` 在 **890/890** 行都在、且只有一种键集：`G0_scope`、`G1_tests`、`G2_accuracy`、
`G3_performance`、`G4_reproducibility`、`G5_review`、`G6_merge` 七个布尔（个别为 `null`）。
这是全档唯一"每行都有"的结构块，也是引用"过没过 G3"时唯一可用的字段。

**1）`G3_performance` 为真与 `decision == accepted` 完全等价。** 11 行为真、11 行 accepted，
两个集合的对称差是**空集**。也就是说归档里"被接受"这件事已经被 G3 记录了，不必再筛
`decision`；反过来说，任何一行 G3 为真却没被接受、或接受了而 G3 为假的情况在这 890 行里一次
都没有。`G3_performance` 为 `null` 的只有 1 行（`094009`，同一行的 `G2_accuracy` 也是 `null`）。

**2）`G2_accuracy` 为真与 `accuracy.passed` 为真是同一个集合。** 两边都是 **114** 行，对称差
为空集——§7.55 数出来的"114 个 true"在 `gates` 里有一份逐行对应的副本，两条路径可以互相校验。
`G2` 为 `null` 的同样只有 `094009` 一行。

**3）`G6_merge` 在 890/890 行恒为 `false`，包括 11 个 accepted 行。** 而且 890 行里**没有任何
键名**含 `merge`（全档扫过一遍），所以"合入"这一步在 ledger 里没有记录：G6 是一个从未被置真的
占位格。引用"G6 通过"是引用不到的，能引用的只有 `decision == accepted`、`gates.G3_performance`
与版本快照三处。计数规则：不要用 G6 统计合入次数，它的分母是 890 而行恒为假；合入次数只能从
`decision` 或 `versions/index.json` 的 11 个快照去数。

**4）另外四个门禁格是真正的三态，且大多为假或空。** `G0_scope` 813 真 / 77 假（没有 null）；
`G1_tests` 673 真 / **215 null** / 2 假（`085813`、`105002`）；`G4_reproducibility` **779 null** /
82 真 / 29 假；`G5_review` 844 假 / 46 真。`G5` 为真的 46 行按判决拆是 35 拒 + 11 收——"review
通过"并不等于被接受，所以拿 G5 当接受信号会多算 35 行；`G4` 的多数是 `null`，拿它当"复现性
已验证"会把 779 行算成已验。`G1` 的 215 个 `null` 与 `test_suite` 只有 4 行是同一件事的两面：
测试有没有跑、跑成什么样，绝大多数行根本没记。

**5）`test_suite` 只覆盖 4 行，且两种形状。** 4 行是 `122003`、`231008`、`232002`、`233002`；
`122003` 是 8 键（`command`、`passed`、`failed`、`errors`、`skipped`、`duration_s`、`result`、
`baseline`、`artifact` 里挑出来的那套），`231008` 是 5 键的简写（`passed`、`failed`、
`baseline`、`raw`、`artifact`）。所以"pytest 全绿"在归档里的证据只有这 4 行；其余行的
`G1_tests` 为真并不附测试输出，属于"门禁自己说的"，不是"测试文件在盘上"。

以上全部由 890 份 ledger 的 `gates`/`accuracy`/`test_suite` 字段逐行比对得出（含一次全档键名
扫描确认没有 merge 相关键），未跑门禁、未改阈值。

### 7.62 复查 §7.51 的 `failure_reasons`：把"几条理由"拆成行列条字四层，并补上打印版与存储版的差

§7.51（`### 7.51` 节）已经把"空列表不是没问题"讲透：756 个空列表按 `metrics` 形状至少是四种
意思，11 个 accepted 行正在其中，读者全在刮字符串。那一节留了两个没钉死的口子：**计数没有分母
口径**（"124 行非空、255 条字符串、186 种写法"三个数分母不同），
以及**没有核对"理由文本里焊进去的数字"与行内字段的差**。这一节补这两点，归档此刻 891 行。

**1）四层计数必须分开报。** 891 行里 `failure_reasons` 是 `list` 的有 891 行（从不缺席、
从不为 `null`），空表 756 行 → **非空 135 行**。135 行里一共 **266 条**字符串，元素类型全是
`str`。逐字去重 **186 种**（与 §7.51 在 880 行时记的 186 相同——新增的十几条全是已有写法的
重复），把数字抹成占位符（`\d+\.\d+`→`<F>`、`\d+`→`<N>`）后只剩 **50 个句式**。所以
"266"是条数、"186"是字面种类、"50"是句式种类、"135"是有理由的行数、"891"是总行数，五个数
互不替代。每行条数：0 条 756、1 条 69、2 条 31、3 条 19、4 条 9、5 条 3、6 条 3、9 条 1
（`022341`，inconclusive，同时列 6 个 cv 越界 + `decode_b1_regressed:0.971` +
`perf_index=0.995<1.03` + `rounds_not_consistent:1.064,0.949,1.006,0.953`）。

**2）50 个句式里只有 6 个家族，另有一批是一次性散文。** `perf_index=<F><1.03` 60 条；
`decode_b<N>_regressed:<F>` 29；`rounds_not_consistent:<4 个数>` 28；
`<lane>.<baseline|candidate>.ttft_cv=<F>>0.08` 38；`<lane>.<baseline|candidate>.primary_tok_s_cv=<F>>0.08` 27；
枚举短词 38 行（`no_approved_perf_variable` 16 条、`construction_timeout` 15、`no_approved_proposal` 7、
`gate_not_run` 7、`candidate_worktree_dirty` 3、`expected_perf_index_below_1.03` 1）；剩下
**35 条自由散文分布在 20 行**（如 `gate not run: APPROVED:... was falsified by the pre-gate
microbench ...`），带数字但没有键值结构。50 个句式里 33 个只出现在 1 行、17 个出现在 ≥3 行。

**3）阈值字面量是齐的。** 60 条 `perf_index=` 的门槛**全部**是 `1.03`（= `config.min_perf_index`），
65 条 cv 越界的门槛**全部**是 `0.08`（= `config.max_cv`），28 条 `rounds_not_consistent` 全是
4 个数（= `rounds 4`）。没有一条理由在解释一个这套配置没在用的门槛。

**4）但引号里的 `perf_index` 是打印版，60/60 都不等于存储版。** 写的时候按 3 位小数格式化，
行里存的是全精度。差最大的是 `041002`：理由 `0.997`、行内 `0.9965074`，差 `4.9256e-4`；A132
（`scripts/check_evidence.py:11700` 的 `A132_REASON`，`check_failure_reason_numbers` 在 `:11703`，
比对在 `:11750-11790`）的容差正是"最后一位的半个单位"= `5e-4`，这条只剩 `7.4e-6` 余量。所以
做字符串等比会 60/60 判不一致，要比就得先按打印位数取整（A132 的算法）或直接比 `perf_index`。

**5）A132 读的是 `gate.json`，不是 ledger。** `:11703` 起这个 arm 遍历
`benchmarks/results/gates/*/gate.json`，取的是门禁产物自己的 `failure_reasons`；归档行里这 135 行的
副本没有对应 arm（全档只有 `A12_COPIED`（`:106`）提到该键名，那是"复制字段清单"）。
后果：§7.51 记的 756 个空表、这一节记的 35 条散文与 60 条 3 位小数引号，都不会被任何门禁判为
问题。引用它们只能当线索。

**6）判决维度补两个缺口。** `rejected` 854 行里 740 行理由是空的（86.7%）；`timeout` 17 行里
2 行空（`040005`、`200137`）；`inconclusive` 9 行里 3 行空（`000002`、`234625`、`235159`）。
所以"timeout 一定留了原因"也是假的。

以上由 891 份 ledger 的 `failure_reasons` 逐行统计（含数字归一化、阈值字面量抽查、逐条与
`perf_index` 求差）加一次 `check_evidence.py` 内 arm 定位得出，未跑门禁、未改阈值。

### 7.63 accepted 集的 cv 分母是 132 格，而门槛只在 4 个 accepted 行里找得到

§7.33 已经记了结论（v002 越界、按现行 `max_cv 0.08` 重算 11 个 accepted 行是 10 达标 1 超标）。
这一节只补 §7.33 没给的两件可复算的事：**分母是多少格**，以及**门槛该去哪一行找**。

**1）分母是 132 个格，不是 11 行。** 11 个 accepted 行每个都带完整 3 条 lane（`decode_b1`、
`decode_b8`、`prefill_512`）× 2 侧 × 2 个 cv 字段（`primary_tok_s_cv`、`ttft_cv`）= 12 格，
合计 **132 格**，132 格全是有限浮点、无 `null`。按侧切是 **66 + 66**（`baseline` 与 `candidate`
各 66 格）；越界的 2 格正好一格在基线、一格在候选（都在 `011820` 的 `decode_b8` 上，0.1280 与
0.1146），所以"cv 越界多半在基线侧"这个印象在 accepted 集里**不成立**——那是 §7.62 里
`<lane>_regressed`/`ttft_cv` 理由文本给人的错觉。

**2）合格行里最紧的一格离门槛只有 1.8%。** 130 个合格格里最大的是 `033005`（`v011`）的
`decode_b8.candidate.ttft_cv = 0.0786`，距 `0.08` 只剩 `0.0014`；次紧是 `031005`（`v003`）的
`decode_b1.baseline.primary_tok_s_cv = 0.0740`。引用"accepted 行 cv 都在 8% 以内"这句时，
真实余量是"最紧一格 7.86% 对 8%"，不是宽松通过。

**3）11 个 accepted 行里只有 4 个记了 `config`。** 带 `config` 的是 `033005`、`082254`、
`091641`、`172002`（都是 `max_cv: 0.08`、`min_perf_index: 1.03`），另外 7 个（含 `011820`）没有
`config` 块，`config` 全档只覆盖 60 行。所以对 `011820` 的越界只能说"按今天的口径越界"，
不能说"当时违反自己的门槛"——那一行没留门槛。引用 accepted 行的门禁结论时，
门槛必须从 `config` 或 `versions/vNNN/manifest.json` 找；找不到就不许替它补一个 0.08。

以上由 11 个 accepted 行的 `metrics` 逐格统计（132 格 cv + `config` 存在性）得出，未跑门禁、
未改阈值、未重算任何一格的 cv（算法见 §7.56）。

### 7.64 `manifest.cv_max` 是"被判字段"的百分数：decode 看 primary、prefill 看 ttft（11/11 可复算）

§7.33 只说了 `cv_max` 是百分数（2.56 … 12.8）而账本是小数。它到底是**哪个字段**的最大值，
此前没钉死；钉死之后它是 11/11 可复算的，而且这条规则本身就说明了门禁在看什么。

**1）规则：每条 lane 只算它被判的那个 cv，再乘 100 取两位。** decode 两条 lane 看
`primary_tok_s_cv`（吞吐），`prefill_512` 看 `ttft_cv`（首字延迟）。用这条规则从 `ledger_entry`
指向的台账行重算，11 个版本的 `cv_max` **逐个对上**（差都在四舍五入内）：v001 2.56 / v002 12.8 /
v003 7.4 / v004 4.32 / v005 3.39 / v006 2.93 / v007 4.17 / v008 3.27 / v009 4.43 / v010 5.51 /
v011 7.58。**另外两种读法都会出错。** 换成"所有 cv 取最大"，11 个版本里只有 v002/v003/v004 三个与
`cv_max` 相同，另外 8 个都会偏大（v001 3.50 vs 2.56、v005 4.77 vs 3.39、v006 4.01 vs 2.93、
v007 4.53 vs 4.17、v008 3.88 vs 3.27、v009 5.25 vs 4.43、v010 6.03 vs 5.51、v011 7.86 vs 7.58）；
换成"只取 `primary_tok_s_cv` 最大"也会错两个（v001 2.5861 会读成 2.59、v010 5.4278 会读成 5.43）。
所以 `cv_max` 既不是"最大 cv"也不是"最大吞吐 cv"，是"**每条 lane 被判的那个** cv 的最大值"。

**2）prefill 用 ttft 而不是吞吐，和台账里 prefill 行没有 `decode_tok_s` 是同一件事。**
prefill lane 的 `decode_tok_s` 恒为 `null`（§7.56），它被判的稳定性指标就是首字延迟；
`cv_max` 的规则正好印证了这一点。反过来说：想知道"这一版稳不稳"，`cv_max` 已经替你选了字段，
但它**不含没被判的那一半**——v011 报 7.58 时，它的 `decode_b8.candidate.ttft_cv` 是 7.86，
比 `cv_max` 还大，只是那一格不参与判定。

**3）其余键是常量或半常量。** 11 个 manifest 都是同 22 键：`contract` 全同
（`model: Qwen3-0.6B`、`dtype: float32`、`device: cpu`、`threads: 8`）、`gate: 1.03` 11/11、
`baseline_ref: "prerelease"` 11/11、`accuracy` 全为字符串 `"12/12"`、`agent` 全为 `""`、
`schema_version: 1`、`files` 11/11 都是同样 6 个名字（`manifest.json`、`ledger.jsonl`、
`metrics.csv`、`trend.json`、`dashboard.html`、`README.md`）且 6 个文件在 11 个目录里**全部存在**、
`ledger_entry` 11/11 都指到真实台账行。`decision` 11/11 是 `accepted`，`cycle` 是
1, 3, 8, 11, 12, 13, 29, 76, 216, 218, 316（单调、有间隔，与 `run_id` 两套编号）。

**4）`snapshot_at` 只在 4 个版本里是"快照时刻"。** v008–v011 的 `snapshot_at` 比 `created_at`
晚 2–3 秒（真快照）；v001–v007 的 `snapshot_at` **全是同一个秒** `2026-11-30T09:56:25+0800`，
比各自的 `created_at` 晚 5–9 小时——这 7 个是同一批补做的快照。所以"`snapshot_at` 是那一轮门禁的
时刻"只对后 4 个成立，对前 7 个只能说"这批快照重建于 09:56"。

**5）`reason` 是散文，里面的 CV 数字和 `cv_max` 只"大致"一致。** 11 个里 10 个有 `reason`
（`v011` 是空串），其中 6 个带 `CV` 字样：v002 写 `CV 1.3%`/`CV 11.5%`（分 lane 报，而
`cv_max` 记 12.8）、v003 写 `CV<=7.4%`（= 7.4）、v004 `4.3%`（= 4.32）、v005 `3.4%`（= 3.39）、
v006 `2.9%`（= 2.93）、v007 `CV 1.5-4.2%`（= 4.17 取整）。同一份文件里同一个概念有"散文里的
区间""`cv_max` 的两位小数""台账里的全精度"三种写法，引用时必须说清是哪一种。

以上由 11 个 `versions/vNNN/manifest.json` 与其 `ledger_entry` 指向的台账行重算得出
（`cv_max` 规则逐版验证、`files`/`contract`/时间戳/`reason` 逐字段统计），未跑门禁、未改阈值。

### 7.65 `trend.json` 的 `points` 是 `created_at` 名次，不是文件名序号，而且发布即冻结

每个 accepted 版本包里那份 `trend.json` 只有四个键 `this_version_perf_index`、`cumulative`、
`gate`、`points`；`points` 每项六个键 `n,run_id,created_at,decision,perf_index,cumulative`
（`scripts/version_snapshot.py:382-400`）。读它的三条规矩：

- **`n` 是"按 `created_at` 排序后的第几名"，不是台账文件名顺序。** `load_cycles` 先
  `entries.sort(key=(created_at, run_id))`（`benchmarks/make_dashboard.py:165`），再
  `enumerate(entries, start=1)` 得到 `n`（`:170-172`），`version_snapshot.py:519` 把这个 `n`
  直接存成 `manifest.cycle`。实测 11 个包全部相等：v001–v011 的 `manifest.cycle` 是
  `1,3,8,11,12,13,29,76,216,218,316`，与今天用 894 行账本现算的名次逐个相同
  （894 行的 `created_at` 无重复，所以名次唯一）。
- **文件名不能当序号用。** `benchmarks/ledger/` 里的名字是 `000001`、`000002-r2`、`000002`、
  `000007`… 与时间戳式的 `20261130-004831` 混排，字典序既不等于时间序也不等于轮次顺序：
  按文件名排 v011 是第 **134** 个，按 `created_at` 排是第 **316** 个；894 行里**没有一行**
  两种名次相同，最大差 854（`20261130-004831` 文件名第 745、时间第 1）。§7.11 里"即它在
  `benchmarks/ledger/` 里排第 316"按文件名读是错的，正确说法是"按 `created_at` 排第 316"。
- **`points` 是"到该轮为止的前缀"，发布那一刻就冻住。** `_trend_json` 只保留
  `c["n"] <= cycle["n"]` 的记录（`scripts/version_snapshot.py:393`），`_version_dashboard`
  用同一个前缀（`:452`），副标题写死"截至第 N 轮"（`:462`）。所以 v011 的 `points` 是
  316 条，而账本今天已有 894 行——**版本包里的趋势永远是发布时的历史，不是今天的曲线**。

逐点核对（v011 的 316 个点 × 5 个字段，与当前账本同名次行比对）：

- `n/run_id/created_at/decision/perf_index` **0 处不一致**，`points[].perf_index` 与账本行的
  `perf_index` 全等，没有取整或重算。
- 从 1.0 起只乘 `decision=="accepted"` 且 `perf_index is not None` 的点，316 个点逐点等于
  存下来的 `cumulative`（差 <1e-12）；末点 2.8371683108159402 就是 §7.4 那条 accepted 链的
  乘积。
- 点里 11 accepted / 9 inconclusive / 296 rejected，其中 **62 个 rejected 点带着真实
  `perf_index`（≠1.0）却一个都不进 `cumulative`**；另有 **51 个点 `perf_index` 为 null**
  （无门禁记录），它们的 `cumulative` 与前一点相同。规矩：图上每个点都是"那一轮测到什么"，
  累计只吃 accepted——"趋势图上的点都被算进累计"是误读。

冻结这件事没有校验兜底：`prelease_publish.py --check`（`:906` 的 `git status --porcelain --
benchmarks`，`:916-921` 打印"无（产物已是最新）"）是**重跑发布器后看工作区有没有被改写**，
而版本包按 `run_id` 幂等、目录已存在就整包跳过。于是 v011 的 `trend.json` 停在 316 条、
`live` 页读到 894 行时，`--check` 依旧绿："最新"= 没有 tracked 产物被这次重跑改写，
不等于"包里的数等于今天的账本"。引用"第 N 轮 / 累计 ×x"时必须说清是包里的冻结前缀
（11 个版本各一份）还是今天的账本行数（894）；同名次同值，但长度不同。

### 7.66 看板表里的"原因"只印前 150 字，结论通常正好被切掉

看板 `benchmarks/results/dashboard/index.html` 的 cycles 表最后一列是账本行的 `reason`，
渲染代码在 `benchmarks/make_dashboard.py:776-777`：

```
reason = (cycle["reason"] or "").strip()
reason_short = reason[:150] + ("…" if len(reason) > 150 else "")
```

`:790` 把它写成 `<td class="reason" title="{全文}">{前 150 字}…</td>`（`_esc` 在 `:352-359`
转义 `& < > "`，所以 36 条带双引号的原因不会撑破属性）。于是**表格里能看见的只有前 150 个字符**，
全文只在 `title=` 悬浮提示和账本原文里。

895 行实测：`reason` 为空 100 行，**非空且超过 150 字的 717 行**（约 80% 的行在表里是被截断的），
非空原因长度中位数 349 字、最长 2766 字。更要紧的是**结论的位置**：717 条被截断的原因里，
**585 条的最后一句起点在 150 字之后**——也就是说那句"规矩/结论/引用方式"在表格里根本看不见，
屏幕上只剩铺垫。本轮之前的几条 release-safety 记录尤其如此：长原因的前 150 字是"哪条 lane 关了、
测了什么"，"所以引用时要说 X 不是 Y"落在末尾。

两条读法：

- **引用看板可见文字等于只读了半句。** 要引用某轮的原因，读 `title`、读账本
  `benchmarks/ledger/<id>.json` 的 `reason`，或读 `docs/CYCLE_RUNBOOK.md`；把表格里那句以
  `…` 结尾的片段当完整理由会漏掉结论。
- **短原因反而全可见。** 本轮这类 43 字的样本（`reason` 固定为
  `release-safety record: no perf lane is open`）在表里完整显示——同一列里既有一眼读懂的
  一句话，也有被切成半句的两千字，看板上两者长得一样。

### 7.67 `ledger-index.json` 只有四个键：顺序逐位比、`count`/`gate` 比数值，`generated_at` 没人读

`benchmarks/results/dashboard/ledger-index.json` 是看板那套产物里唯一的"台账清单"，实测四个键：

```
{"count": 896, "gate": 1.03, "generated_at": "2026-12-08T06:11:03+0800", "runs": [...]}
```

`runs` 是 896 个 `run_id`，顺序**逐位等于** `created_at` 再 `run_id` 的排序（与 §7.65 的
`n` 同一个排序键，实测 0 处不一致、无重复 id）；`count` 是自报行数（896，与账本一致）；
`gate` 是 1.03。校验只有一条 **A26**（`scripts/check_evidence.py:2975-3043`）：

- `:3007-3023` 先把账本按 `(created_at, run_id)` 排好，然后**按下标逐位**比 `runs[i]`；
  下标错位就是 ERROR —— 但每轮最多报 3 条 `runs[i]` 差异（`id_bad < 3`），中间插入一行会让
  后面所有位置全部错位，而报出来的只有前三条加一条长度差。
- `:3026` 用 `_a22_num(index.get("count"))` 比 `len(found)`，`:3030` 比 `gate == BAR`——
  两者都走数值强制，所以 `"896"` 这种字符串也过。
- **`generated_at` 从头到尾没被读。** 这个字段是唯一的时间戳证据（发布时写的），但一条臂都不拿它
  跟账本最新行的 `created_at` 比，所以一份 `runs` 正确、头部时间戳过期的索引照样 PASS。本轮实测
  它是 `06:11:03`，比最新账本行 `061001-r2` 的 `06:11:00` 晚 3 秒——这是"当下对得上"，不是
  "有检查保证它永远对得上"。
- `:2978` 文件不存在直接 `return`：A26 没有"缺文件"这条错误，索引是整个看板产物里**缺席也不报**
  的那一件（`dashboard.json`、`index.html` 都有别的臂盯着）。

引用规矩：`ledger-index.json` 能回答"账本里有哪些 run_id、第几名是谁"，**不能**回答"这份索引是
什么时候生成的"以及"行的决策/数值"——它一个决策字段都没有，要这些回账本或 `dashboard.json`。
### 7.68 `PERF_TREND.md` 的表格是全量 897 行：原因写全，但精度列印的是 `None/None`

`benchmarks/results/PERF_TREND.md` 里那张表（渲染在 `benchmarks/make_trend.py:186-210`）和看板
是两份不同的"同一批行"：

- **行数等于账本行数**：实测 897 行（表头之外），第 897 行就是最新的 `062003`；十列
  `#,run_id,时间,决策,perf_index,B1,B8,prefill,精度,原因`。
- **原因写全，不截断**：`:198` 只做一件事——`.replace("|", "\\|")`（16 条原因里带竖线，不转义
  会把表格撑破）。`024001-r2` 那一行整行 2151 字符，最长一行 2865 字符。同一句原因在
  §7.66 的看板表里被切成 150 字加省略号，在这里是全文——**要引用长原因读 PERF_TREND 或账本，
  不要读看板**。
- **占位符一行里两种写法**：数字走 `fmt`（`:52-58`，`None` → `—`），所以没测过的行是
  `— → —`；但精度列是裸 f-string `f"{acc.get('exact')}/{acc.get('total')}"`（`:197`），
  缺值直接印出 **Python 的 `None`**。实测 897 行里 `None/None` **778 行**、`12/12` 116 行、
  `None/12` 3 行——同一行里既有一横杠又有 `None/None`，读的人得知道两者都表示"这轮没测"。
- **决策列有第五种取值**：`accepted` 但 canonical 判据不通过时印
  `accepted（canonical 判定不通过）`（`:202-205`）。当前 897 行里这种 0 行——这是"曾经可能发生"
  的兜底，不是历史事实，别拿它当"存在被推翻的 accepted"的证据。

引用规矩：`PERF_TREND` 行号 `#` 与 §7.65 的 `n` 同一套（`created_at` 名次），可以互相对照；
它的 `精度` 列只能回答"exact/total"，`None/None` 不等于 0/0，也不等于失败。
### 7.69 `run_id` 只有时分秒，不含日期：`-rN` 后缀实际是"日期序号"

账本文件名与行内 `run_id` 逐字相同（898/898 实测，0 处不一致），命名规则是门禁开始时刻的
`HHMMSS` 再加可选的重跑后缀 `-rN`。于是**同一个 `run_id` 前缀会在不同日期反复出现**：

- 898 行只有 **780 个不同的 base id**；**95 个 base 对应 2–4 行**（76 个 2 行、15 个 3 行、
  4 个 4 行），后缀分布是 `780 个无后缀 / 95 个 -r2 / 19 个 -r3 / 4 个 -r4`——每个重复 base
  恰好有一个 `-r2`。
- **重复从不发生在同一天**：95 个重复 base 里，不同日期数最少 2、最多 4，"同一天两行同 base" 是
  0 个。例：`135001` 的四行是 12-02 13:56、12-03 13:51、12-04 13:50、12-05 13:51；`191001`
  是 11-30 19:14、12-03 19:12、12-04 19:11、12-05 19:15——**同一个 minute 每天同一时刻触发**，
  后缀事实上在替代日期位。
- 后缀由 `scripts/cycle_guard.py:363-371` 分配：从 1 开始找第一个"账本里没有、门禁目录也没有"
  的 `-rN`（`:348` 判存在），所以选后缀看的是归档占用，不是日期。

读法（和 §7.65 的排序坑配套）：

- **引用 `run_id` 必须带后缀**：`000002`（12-03）和 `000002-r2`（12-06）是两行、两天、两次测量；
  把后缀当"同一个实验的第二次"或直接去掉后缀，都会指到另一行。
- **不要按 id 排序**：id 只是当天时钟，跨天完全无序；要顺序就用账本的 `created_at`
  （§7.65 的 `n`）。
- 唯一不带 `HHMMSS` 形状的是 `20261130-004831`（v001，898 行里 1 行），它是带日期的历史写法，
  按 id 排序时会被排到 `0xxxxx` 后面，仍必须按 `created_at` 读。
### 7.70 live 载荷的 `cases` 块有 6 个键，A25 只对齐 2 个：`ratio` 是方向敏感的，`cv` 是跨边取大

`benchmarks/results/dashboard/live-cycles-data.js` 每行带一个 `cases` 块，页面靠它画三个赛道的
base→cand。这个块**在台账里不存在**：899 行的 `ledger/*.json` 里带 `cases` 键的是 **0 行**，块是
生成器里的 JS 归一化函数现算的（`make_live_cycles.py:281-302`），从 `metrics.<case>.<side>` 读值。

**结构（899 行实测）**：每一行都恰好是 `decode_b1` / `decode_b8` / `prefill_512` 三个 case，每个 case
恰好 6 个键 `{label, kind, baseline, candidate, ratio, cv}`（`make_live_cycles.py:302`），无一例外。
`label` 和 `kind` 是常量：全表只有 3 个 label（`B1 decode`、`B8 decode`、`prefill 512 TTFT`）和 3 个
kind（两个 `tok_s`、一个 `ttft`），来源是内嵌的 `CASES` 表（`make_live_cycles.py:244-246`），不是行上的
数据。也就是说 899×3×2 = 5394 个字符串格全是复制品。

**对齐面（`scripts/check_evidence.py`）**：读这份载荷的只有两个 arm，A25 和 A38。

- A25（`:2922-2950`）逐 case 只比 `baseline` / `candidate` 两个格——`_a23_metric` 取
  `metrics.<case>.<side>.primary_tok_s`，tok_s 缺值时回落到 `out_tok_s`（`:2930-2936`、`:28176-28183`）。
  此外它比 `perf_index`、`accuracy.exact/total`、`run_id`、`created_at`、`decision`、`proposal_id`。
- A38（`:4256+`）比 `accepted`、`stamp`、`cumulative`（`:4330-4358`）。

**没有任何 arm 读 live 载荷里的 `ratio`、`cv`、`kind`、`label`**。注意别把它和另外两个 arm 混起来：
A13 读的是版本 bundle 的 `manifest.json` 里同名的 `cases.<case>.ratio`（`:1194-1201`），A31 读的是静态
`index.html` 的 max CV 列（`:3478-3599`）——两者都不看这份 JS。

**`ratio` 的方向**（`make_live_cycles.py:291,296`）：两个 decode 格用 `block.ratio_tok_s`，prefill 格用
`block.ratio_ttft_base_over_candidate`，即 **tok_s 是 cand/base、ttft 是 base/cand（越小越好所以要倒过来）**。
实测 264 个非空格：与台账的对应 `ratio_*` 键 **264/264 相等**（1e-12 内，无一格需要走 `:296-297` 的
`baseline/candidate` 兜底）。用“统一 cand/base”去复算会**错掉全部 88 个 prefill 格**，例如
`20261130-004831` 的 prefill 格存的是 `1.0156153841497386`（比值 >1，即 TTFT 变慢），cand/base 只会得到小于 1 的数；`010008` 存的是 `0.9826414584349967`（<1，即变快）。

**`cv` 的口径**（`make_live_cycles.py:290,295,299-301`）：单个 case 的 `cv` 是**该 case 两边
(baseline, candidate) 的 CV 取大**，行级 `cv_max` 再对三个 case 取大。实测 **264/264** 个 case 格符合
跨边取大，**88/88** 行符合跨 case 取大。谁贡献行级最大值是可变的：`decode_b1` 60 行、`decode_b8` 14 行、
`prefill_512` 14 行——所以“拿 b8 的 cv 当 cv_max”会错 74 行。

**空值只有两种形态**（计数规则：一份载荷 = 899 行 → 3×899 = 2697 个 case 格）：

| 形态 | 行数 | 格数 | 构成 |
|---|---|---|---|
| 三格全 null | 811 | 2433 | 从没跑过门禁的行 |
| 三格全有值 | 88 | 264 | rejected 71 + accepted 11 + inconclusive 6 |

没有“部分空”的格（例如 baseline 有值而 candidate 为空），0 例；三个 case 的 `baseline/candidate/ratio/cv`
四个格是**同生同灭**的。`primary_tok_s → out_tok_s` 的回落在这 88 行的 528 次读数里**一次都没用到**，
即该兜底在今天的归档上是死代码（但 A25 用同一套回落规则，所以真出现也能对齐）。

计数命令（一份载荷、一份台账）：

```python
import json, os, collections
t = open("benchmarks/results/dashboard/live-cycles-data.js", encoding="utf-8").read()
i = t.find("window.__CYCLES__")
d = json.JSONDecoder().raw_decode(t[t.find("{", i):])[0]
rows = d["cycles"]                                    # 899
led = {}
for fn in os.listdir("benchmarks/ledger"):
    if fn.endswith(".json"):
        j = json.load(open("benchmarks/ledger/" + fn, encoding="utf-8")); led[j["run_id"]] = j
nulls = collections.Counter(); ratio = collections.Counter(); cv = collections.Counter()
for r in rows:
    for c, b in r["cases"].items():
        nulls[(b["baseline"] is None, b["candidate"] is None,
               b["ratio"] is None, b["cv"] is None)] += 1
        if b["ratio"] is None: continue
        blk = (led[r["run_id"]].get("metrics") or {}).get(c) or {}
        key = "ratio_tok_s" if b["kind"] == "tok_s" else "ratio_ttft_base_over_candidate"
        ratio[abs(blk[key] - b["ratio"]) <= 1e-12 * max(1, abs(blk[key]))] += 1
        cv["cases"] += 1
print(nulls)   # {(True,True,True,True): 2433, (False,False,False,False): 264}
print(ratio)   # {True: 264}
assert "cases" not in led[rows[0]["run_id"]]           # 台账不带 cases，0/899
```

脆弱点：A25 把 `cases` 当“行自己写的东西”来对齐，但 `cases` 是生成器算的，`ratio`/`cv` 又没人复核。
若生成器把 prefill 的比值方向写反（cand/base 而不是 base/cand），页面会把“变快”标成“变慢”，而
A25 照样全绿——它只读 `baseline`/`candidate`，两个数没被这条规则碰过。改方向必须靠人工看
`ratio_ttft_base_over_candidate` 这个键名，或者在 §7.70 这样的普查里重新算一遍。

### 7.71 门禁目录里躺着 91 个探针脚本和 210 份没人读的 server 日志：它们是证据，但没有一条臂把它接回主张

`benchmarks/results/gates/<run>/` 不只有 JSON。今天的 865 个门禁目录里，**60 个（6.9%）**带 `.py`，
**73 个**带 `.log`。这些脚本是某一轮真跑过的探针（`profile_b1_leaf.py`、`step_split.py`、
`bw_ceiling.py`、`insitu_norm_decomp.py` 这种名字），事后没人再打开。

**脚本面（实测）**：91 个 `.py`，**91/91 都在 git 里**（不是本地残留），合计 8507 行 / 372 KB，
最大的 `192001` 下那份 9605 字节 / 230 行；目录跨度 `042106` → `192001`。逐个查首次入库提交：
**91/91 的首次 add 提交里同时 add 了同目录的某个 `.json`**，也就是它们是被那一轮的发布提交一起归档的；
没有一个 `.py` 有第二次 add 提交（没有回填、没有改过）。

**但账本不认它们**：

- 本轮 91 个文件里，**0 个**出现在自己那行账本的 `changed_files` 里（`changed_files` 是手写子集，见 §7.39）。
- **17 个**能在自己那行的任意 JSON 文本里被搜到（多半是 `notes`/`reason` 顺口提了文件名），其余 74 个
  在账本里没有任何指针。
- 脚本自己留了线索：**62/91** 的正文里写着自己的文件名（docstring/usage），**34/91** 带一个 run-id 形态
  的六位字面量，**42/91** 引用了 `benchmarks/results` 下的路径，**46/91** `import mini_vllm`、**50/91** `import torch`。

**谁读它们**：只有 9 条源码 AST 臂会把 `benchmarks/` 下的 `.py` 全量解析一遍——
`check_regex_literal`(:18434)、`check_encoding_name`(:18564)、`check_path_join`(:18630)、
`check_except_order`(:18689)、`check_unpack_arity`(:18755)、`check_format_percent`(:18821)、
`check_exception_name`(:18912)、`check_call_signature`(:18966)、`check_env_default`(:19064)，
各自 walk 在 `:18459/:18588/:18655/:18714/:18781/:18848/:18938/:18992/:19090`。它们检查的是
“这段源码里有没有 `re.compile` 吃不下、`open` 编码写错、`except` 顺序反了”这类**语言层**毛病，
**不知道也不关心这个脚本支撑的是哪一条主张**；没有任何臂执行它们，也没有任何臂把脚本与同目录
`no_gate.json`/`comparison.json` 的某个数字对上。换句话说：脚本一旦和它当年量出的数对不上，
归档里没有任何东西会响。

**日志面（实测）**：门禁目录顶层 238 个 `.log`，只有 6 种文件名：

| 文件名 | 份数 | 有人读吗 |
|---|---|---|
| `baseline_server_p1.log` / `p2`、`candidate_server_p1.log` / `p2` | 52 × 4 = 208 | 没有 |
| `gate.log` | 2 | 没有 |
| `pytest.log` | 28 | 有（见下） |

也就是说 **210/238 的日志没有任何读取方**。唯一读日志的臂只认 `pytest.log` / `pytest.txt` 两个叶子
（`:23431`），取文本里最后一个 `N passed` 去对同目录 `pytest.json` 的 `passed`（`:23400-23440` 的
docstring 与实现）。另有 13 份日志在子目录里（`073009/aa/` 下的四个 server 日志等），
合计 git 里追踪的 `.log` 是 251 份。

计数命令（`gates/` 一份、`ledger/` 一份）：

```python
import os, json
root = "benchmarks/results/gates"
led = {}
for fn in os.listdir("benchmarks/ledger"):
    if fn.endswith(".json"):
        j = json.load(open("benchmarks/ledger/" + fn, encoding="utf-8")); led[j["run_id"]] = j
dirs = [d for d in sorted(os.listdir(root)) if os.path.isdir(os.path.join(root, d))]   # 865
pys, logs = [], []
for d in dirs:
    for fn in os.listdir(os.path.join(root, d)):
        (pys if fn.endswith(".py") else logs if fn.endswith(".log") else []).append((d, fn))
print(len(dirs), len(pys), len({d for d, _ in pys}), len(logs), len({d for d, _ in logs}))  # 865 91 60 238 73
hits = sum(1 for d, fn in pys
           if any(fn in str(x) for x in (led.get(d, {}).get("changed_files") or [])))
print("in changed_files:", hits)   # 0
```

脆弱点：`changed_files` 漏写它们不影响任何检查（A50 只核“写了的路径存在”），所以“这一轮改了什么”
在账本上永远是产物 JSON，而真正跑出数字的那 8507 行代码只能靠 `git log` 反查。写新章节引用
探针结论时，正确做法是**同时给出脚本路径和它那轮的 run_id**，而不是只引脚本名——同名脚本在
不同轮里可能被改过语义（虽然今天 0/91 有第二次 add 提交，但复制同名新文件不会被这条计数看见）。

### 7.72 "pytest 全绿"的 4490 个用例里 71.8% 在测检查器本身：301 份 arm 测试覆盖 271/310 个 arm id

门禁要求 `pytest` 全绿，但那个绿色大部分不是性能/引擎的证据。今天 `python -m pytest tests -q --collect-only`
收 **4490** 个用例（2.05s，与每轮手写的 `pytest.json` 里 `suite_size: 4490` 相同；该字段没人读，见 §7.20），
来自 **430 份文件**。按文件名分组：

| 组 | 用例数 | 占比 | 归组规则（文件名子串） |
|---|---|---|---|
| 检查器 arm 测试 | 3222 | 71.8% | `test_check_evidence*` |
| 引擎 / API | 772 | 17.2% | 其余全部 |
| 发布工具 | 299 | 6.7% | `prelease` / `cycle_guard` / `live_cycles` / `ledger` / `release` |
| benchmark / 报表 | 197 | 4.4% | `benchmarks` / `trend` / `report` / `dashboard` |

`tests/` 下 433 个 `.py`（含 `conftest.py`、`__init__.py`），其中 **301 份**是 `test_check_evidence*.py`，
合计 **39,604 行**；309 份文件里出现 `check_evidence` 字样。这些测试不联网、不起子进程（只有 23 份
文件 import `subprocess`），做法是 import 检查器、在临时目录里造一份假 gate/台账，然后调某个 arm 的
`check_*` 函数断言它报不报错——`make_gate` 这个构造器只在 `test_check_evidence.py` 里定义一次，
其余 300 份复用它。

**arm 覆盖面（实测）**：`scripts/check_evidence.py` 里出现的 arm 标签共 **310** 个（`A<数字>-` 形态），
301 份 arm 测试提到其中 **271** 个；**40 个 arm 一次都没被测试文件提起**：

- `A43`、`A92`、`A192` —— 三个孤立 id；
- `A97`、`A98`、`A100`–`A122`（`A99` 不在其中，那一段共 25 个 id）；
- `A230`–`A241` 连续 12 个。

也就是说「跑一遍 pytest 就说明所有检查臂都被验过」不成立：这 40 个臂的行为只有它自己的源码和
`check_evidence.py` 的实跑输出为证。反过来，测试文件名与 arm 也不是一一对应（301 份文件对 310 个臂），
一个文件常常覆盖同一族的几个臂。

`tests/js/` 只有 1 个 `dom_shim.js`，pytest 收 **0** 个别名（4490 个 node id 全部是 `tests/test_*.py::`），
所以 JS 相关断言不在“全绿”里。

计数命令（分组是**按文件名**的启发式，改名前请重跑）：

```python
import collections
ids = [l for l in open("/tmp/ids.txt")]          # pytest --collect-only 的 node id 列表
c = collections.Counter(l.split("::")[0] for l in ids)
print(len(c), sum(c.values()))                   # 430 4490
def group(f):
    b = f.split("/")[-1]
    if b.startswith("test_check_evidence"): return "arm"
    if any(k in b for k in ("prelease", "cycle_guard", "live_cycles", "ledger", "release")): return "tooling"
    if any(k in b for k in ("benchmarks", "trend", "report", "dashboard")): return "report"
    return "engine"
g = collections.Counter()
for f, n in c.items(): g[group(f)] += n
print(g)   # arm 3222 / engine 772 / tooling 299 / report 197
```

脆弱点：这 4490 是**收上来的用例数**，不是断言数；301 份 arm 测试里大量用例是“同一份假归档换个字段”
（`make_gate(..., perf_index=…)` 之类），一个字段变体算一个用例。所以用它当“覆盖面”的分子会高估：
真正的信号是 271/310 这个 arm 覆盖率，而不是 3222 这个用例数。

### 7.73 文档里的 217 处 `文件:行` 引用：213 处落在有内容的行上，4 处指着空行

`docs/` 下 39 份 `.md` 一共写了 **217 处**「文件名 + 冒号 + 行号」形式的引用（单行或 `起-止` 两种写法）。
把每处解析成真实文件、取那段行，按“**整段全是空白**”判定失效，今天的结果是 **213 有效 / 4 空行 /
0 越界 / 0 无法解析**。引用最多的是 `CYCLE_RUNBOOK.md`（115 处），其次 `RELEASE_STANDARD.md`（27）、
`SCHEDULED_CYCLE_PROMPT.md`（17）。

四处指空的（修之前）：

| 文档 | 指到 | 实际情况 |
|---|---|---|
| `docs/CYCLE_RUNBOOK.md` | `make_dashboard.py` 第 166 行 | 排序语句在 **165** 行（`entries.sort(...)`），166 是空行——本节顺手改掉了 §7.19/§7.65 的那处 |
| `docs/CYCLE_RUNBOOK.md` | `check_evidence.py` 第 7639 行 | 空行 |
| `docs/CLOSED_DOORS.md` | `RELEASE_STANDARD.md` 第 243 行 | 空行 |
| `docs/TEAM_PROTOCOL.md` | `CYCLE_RUNBOOK.md` 第 170 行 | 空行 |

**解析规则**（不写清就会把“简写文件名”误判成坏引用）：先按文档里的字面路径找；找不到就按 basename
在全仓唯一匹配；同名多份时依次偏向 `scripts/`、`benchmarks/`、`docs/`；仍不唯一再按后缀匹配。按这套
规则，217 处**全部**能解析到文件——文档里没有指向已删除文件的引用，也没有行号越过文件长度的。

**这个审计查不到什么**：它只判断“那几行是不是空白”。行号整体偏移、指到了同函数的另一句、或者
或者 `check_evidence.py` 的 2930-2944 那段其实只覆盖一半（§7.70 那种），都不会被这条计数发现。真正的
语义核对要么人读，要么像 §7.70/§7.71 那样重跑一遍数字。所以引用行号时**应写“函数名 + 行号”**，
函数名能在漂移后仍然指对地方；只写行号的话，一次插入就会把它变成空行——上面四处里有一处就是本
runbook 自己在几十次插入之后偏移的。

复现（只读文档 + 源码，不写文件）：

```python
import os, re, collections
index = {}
for dp, dn, fn in os.walk("."):
    dn[:] = [d for d in dn if d not in (".git", "__pycache__", ".orchestrator", ".pytest_cache")]
    for f in fn:
        index.setdefault(f, []).append(os.path.join(dp, f)[2:])
pat = re.compile(r"([A-Za-z0-9_./-]+\.(?:py|md|sh|json|js|txt))\s*:\s*(\d+)(?:\s*-\s*(\d+))?")
stat = collections.Counter()
for d in sorted("docs/" + f for f in os.listdir("docs") if f.endswith(".md")):
    for m in pat.finditer(open(d, encoding="utf-8", errors="replace").read()):
        f, a, b = m.group(1), int(m.group(2)), int(m.group(3)) if m.group(3) else None
        path = f if os.path.isfile(f) else None
        if path is None:
            c = index.get(os.path.basename(f)) or []
            path = c[0] if len(c) == 1 else None
            for pref in ("scripts/", "benchmarks/", "docs/"):
                sel = [x for x in c if x.startswith(pref)]
                if path is None and len(sel) == 1: path = sel[0]
        if path is None: stat["unresolved"] += 1; continue
        lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
        hi = b or a
        if a < 1 or hi > len(lines): stat["out_of_range"] += 1; continue
        if all(not s.strip() for s in lines[a-1:hi]): stat["blank"] += 1; continue
        stat["ok"] += 1
print(stat)   # Counter({'ok': 213, 'blank': 4})  —— 修掉 §7.65 那处后再跑是 214/3
```

计数规则：一处引用 = 一个 `文件:行` 或 `文件:起-止`；同一句里重复出现算多处的只有字面重复（今天没有）；
`行` 指文本文档行（1-based，含空行），不是 AST 行号。

### 7.74 39 份文档的 1118 处被引用里只有 47 处来自代码：63.7% 是门禁目录里的回声，28 份文档在 `scripts/` 和 `tests/` 里从没出现过

`docs/` 下有 39 份 `.md`。本节量的是"谁提到它们"，不是"谁真的读它们"——后者见 §7.73（唯一逐行读全部文档的是 `scripts/check_evidence.py:5646` 起步的 `os.walk(docs)`，`:5657` 逐个 `open`）。计数口径：`git ls-files` 里所有 `.md/.py/.sh/.json/.js/.html/.csv/.txt`，对每份文档用**basename 子串**匹配，排除文档自身，**按文件计次**（同一文件提 10 次算 1）。实测快照：

| 引用来源 | 文件数 | 占比 |
| --- | --- | --- |
| `benchmarks/results/gates/*`（门禁目录里的 `no_gate.json`、探针脚本、日志） | 712 | 63.7% |
| `benchmarks/ledger/*.json`（ledger 行的 `notes`/`reason` 散文） | 209 | 18.7% |
| `docs/`（文档之间互引） | 86 | 7.7% |
| `benchmarks/`（非 ledger、非 gates：`make_*.py`、`results/*.md`） | 64 | 5.7% |
| `tests/` | 35 | 3.1% |
| `scripts/` | 12 | 1.1% |
| 合计 | 1118 | 100% |

也就是说"文档被引用"这件事 **95.8% 发生在散文里**（gate 目录 + ledger + 文档互引 + benchmark 报告），代码侧只有 47 个文件（12 scripts + 35 tests，4.2%）。按文档切：

- 39 份文档里有 **28 份在 `scripts/` 和 `tests/` 里一次都没出现**——22 份 `ANALYSIS_*` 里 21 份如此（唯一例外 `ANALYSIS_CV_SPLIT_COST.md`，被 `tests/test_check_evidence_decision_references.py`、`tests/test_check_evidence_document_references.py` 各提 1 次），外加 `BRANCH_INVENTORY.md`、`BRANCH_TRIAGE.md`、`OPTIMIZATION_CHARTER.md`、`PROPOSAL_DECISION_REPRODUCIBILITY.md`、`PROPOSAL_HOST_ADMISSION.md`、`PROPOSAL_NON_PERF_LANDING.md`。
- 只有 **5 份文档全仓库只被提到 1 次**：`ANALYSIS_AA_QUIET_HOST.md`（只在 `benchmarks/ledger/111224.json`）、`ANALYSIS_ALLOCATOR_PROBE.md`、`ANALYSIS_AUX_RULE_COUNTERFACTUAL.md`、`ANALYSIS_CV_PERSISTENCE.md`、`ANALYSIS_PAIRING_AND_NOISE.md`（各只在门禁目录的一份 `no_gate.json` 里）——它们的全部"引用生命"就是那一行散文。
- 代码里写死的文档路径只有 **4 处**：`RELEASE_STANDARD.md` 3 处（`scripts/check_evidence.py:6293`、`:6411`、`:7412`）、`CYCLE_RUNBOOK.md` 1 处（`A100_DOC`，`:9918`，经 `os.path.join('docs', ...)`）。其余"代码提到某文档"全部出现在**告警消息字符串**里，不构成读取。
- 引用数前三仍是老面孔：`RELEASE_STANDARD.md` 247、`CYCLE_RUNBOOK.md` 145、`SCHEDULED_CYCLE_PROMPT.md` 111，三者合计 503（45.0%）——但其中来自 gate 目录的分别是 176 / 105 / 71，来自 ledger 的 42 / 24 / 23，即这 3 份"最重要文档"的引用同样以回声为主。

对一轮 release-safety 记录的意义：文档的"可达性"不能当成"被校验"。一份 `ANALYSIS_*` 即使写在 `docs/` 里、被某一轮 `no_gate.json` 的 `reason` 提过名字，也没有任何检查会因它过期/写错而失败；反过来，只有 `RELEASE_STANDARD.md` 和 `CYCLE_RUNBOOK.md` 有硬编码读取点，而这两处读取假的是命令/阈值漂移（A100/A101/A102/A103 那一族），不是文中数字。

**这条口径抓不到什么**：(1) 子串匹配会把"在散文里被顺带提一句"和"被当作依据"算成同一件事，本节的 1118 就是这种混合计数，不能读成 1118 处"承重引用"；(2) 影子副本不算——`benchmarks/results/gates/*` 里的 `no_gate.json` 是历史快照，往 `docs/` 里加文件不会让旧 gate 目录里的回声消失或增加，所以这个分布会随归档增长而单向漂移；(3) 改名的文档会瞬间把引用数打成 0，而本节无从区分"重命名"和"真没人引用"；(4) 4 处硬编码路径是**字面量**统计，通过变量、`glob`、`os.walk` 拿到文档的读取（如 §7.73 的审计器）不在其中。

### 7.75 "已关闭的门"表：16 行、56 个 run id，全部解析得到；但 30 个 id 只活在表外散文里，没有任何一条臂核对"引的是不是那扇门"

`docs/CLOSED_DOORS.md` 是唯一写死"下一轮不得重新提案"的文档。本节量的是它的**证据可解析性**，不是它的结论对不对。计数口径：`\b\d{6}(-r\d)?\b` 形式的 token 即 run id；第 6 行给出约定——`` `115006` `` 指 `benchmarks/results/gates/115006/no_gate.json`，**其余** `NNNNNN` 指 `benchmarks/ledger/NNNNNN.json`。按这个约定逐个查存在性，不查内容。

实测快照（`git ls-files` 之下的当前树）：

- 文档 258 行，正文由三层组成：1 个标题、**16 行编号门**（#1–#16）、以及表外一大段作废/更正登记（`DW1-E1`、`GOV-E1`、`BC1-E1`–`BC1-E8`、"不占行的 132037"、"141216 新登记"等）。
- **16 行里的 26 个不同 run id 全部解析得到**：全文档不含任何 `-rN` 后缀 id；48 个 id 同时有 `benchmarks/ledger/<id>.json` 和 `benchmarks/results/gates/<id>/`，**0 个悬空、0 个只有门禁目录没有 ledger 行**。
- 全文档一共 **56 个不同 run id**（170 次出现）。按第 6 行约定分：**48 个两边都有**、**8 个只有 ledger 行**（`061009`、`073004`、`074008`、`080007`、`084008`、`091006`、`093004`、`102001`），0 个缺失。也就是说"其余 `NNNNNN` 指 ledger"这条约定被 8 个纯 ledger 引用真实验证过，没有反例。
- **证据列只有 23 个 id**；行的"实测"散文里另有 3 个 id 从未进证据列（`003246`、`045010`、`125347`）——只扫最后一列的读者会漏掉这三条出处。
- 表外散文里有 **40 个不同 id**，其中 10 个同时在表内出现（`091006`、`115006`、`120804`、`122800`、`125347`、`130009`、`131730`、`133419`、`192001`、`231304`），**剩下 30 个只出现在表外**（`065005`、`080017`、`081007`、`082007`、`083004`、`084003`、`085003`、`104154`、`105040`、`132037`、`141216`、`142146`、`143001`、`200001`、`201005`、`203001`、`204001`、`205057`、`210002`、`211001` 等）。它们同样全部解析得到，但**不在 1–16 的编号体系里**，所以"本表只登记已实测的死路"这句话对它们不适用：它们是更正与作废，读者无法从编号判断其效力。

对一轮 release-safety 记录的意义：这张表的**链接完整性是好的**（56/56 可解析，且 ledger/gates 两套目录都真的在树上），缺的是**链接语义**。检查器里唯一碰到这份文档的代码路径是 A183 的文档小数见证（`scripts/check_evidence.py:15963` `check_doc_quoted_decimals`，注释在 `:15968` 提到本文件"prints candidate tok/s"）：它只回答"这个十进制数在归档里存不存在"，不回答"这条证据是不是 #N 那扇门的那次测量"。所以一张行内证据被换成另一扇门的合法 run id，仍然全绿。

**这条口径抓不到什么**：(1) 只查 token 存在，不查 id 与该行主张的对应关系——把 #3 的证据换成任意一个碰巧存在的 run id，本节和 A183 都不会响；(2) 表外 30 个 id 不带效力标记，"作废的探针"和"现行禁提案"在同一段散文里外观相同，本节只数个数；(3) 括号里的 `gates/...`、`ledger/...` 路径前缀只被当作散文，未与 token 交叉验证（同一 id 的 ledger 行与门禁目录可以互相矛盾而两边都存在）；(4) `-r2` 这类后缀被当作 token 的一部分计入，若某轮把既有 id 重建成 `-r3`，本节只会看到"多了一个 id"。

### 7.76 自称 DRAFT 的文档有 10 份，而"决策件"里点名的是 5 份：没有任何一条臂读 `DRAFT` 这个词，投票状态只能靠人记

`docs/DECISION_PACKET_GATE.md:12` 写的是"`docs/` 里躺着 **5 份 DRAFT**，散在 5 个文件、口径各不相同，谁都没法一票裁"，随后用一张表点了 `PROPOSAL_GATE_CALIBRATION.md`、`PROPOSAL_CV_DECOMPOSITION.md`、`PROPOSAL_HOST_ADMISSION.md`、`PROPOSAL_DECISION_REPRODUCIBILITY.md`、`PROPOSAL_NON_PERF_LANDING.md`。本节量的是这个清点本身还准不准。计数口径：**前 6 行内**出现 `DRAFT`，且该行是**状态行**（含"状态"）或**标题行**，才算"自称 DRAFT"；正文里提到 DRAFT 的文件（如 `ANALYSIS_ARCHIVE_RETRY.md`、`ANALYSIS_ADMISSION_SIGNAL.md`）不计。

实测快照（当前树，905 行 ledger）：

| 文档 | 自称 DRAFT 的位置 | 头部 `cycle` 戳 | 该 cycle 之后新增的 ledger 行 |
| --- | --- | --- | --- |
| `PROPOSAL_GATE_CALIBRATION.md` | 第 3 行 | 无 | — |
| `PROPOSAL_CV_DECOMPOSITION.md` | 第 3 行 | 仅第 113 行"证据附注（cycle `144009` 追加）" | 378 |
| `PROPOSAL_HOST_ADMISSION.md` | 第 3 行 | 无 | — |
| `PROPOSAL_DECISION_REPRODUCIBILITY.md` | 第 3 行 | 无 | — |
| `PROPOSAL_NON_PERF_LANDING.md` | 第 3 行 | 无 | — |
| `DECISION_PACKET_GATE.md` | 第 3 行 | `115006-r2` | 485 |
| `BALLOT_GATE.md` | 第 3 行 | `143007` | 385 |
| `ANALYSIS_NULL_RECALIBRATION.md` | 第 3 行 | `112156` | 503 |
| `ANALYSIS_ROUNDS_VS_REPEATS.md` | 第 3 行 | `113001` | 499 |
| `BRANCH_TRIAGE.md` | 第 1 行（标题里写"（DRAFT 证据文件）：`093001`"） | 无 | — |

也就是说：**今天是 10 份，不是 5 份**。多出来的 5 份是 `DECISION_PACKET_GATE.md` 自己、`BALLOT_GATE.md`（143007 才出现，晚于 115006-r2）、`BRANCH_TRIAGE.md`、`ANALYSIS_NULL_RECALIBRATION.md`、`ANALYSIS_ROUNDS_VS_REPEATS.md`——前两份都是"等人类一票"的决策件，恰恰是那份枚举"要裁决什么"的文档最容易漏掉的两份。反过来，被点名的 5 份里**有 4 份连头部 `cycle` 戳都没有**，只有 `PROPOSAL_CV_DECOMPOSITION.md` 靠一条追加附注留了 `144009`，`BRANCH_TRIAGE.md` 的 `093001` 只写在标题里；所以"某份 DRAFT 等了多久"这件事，单看文档无法回答，必须去翻 git 历史。

投票状态没有任何自动化：`grep -c DRAFT scripts/check_evidence.py` = **0**，`check_evidence.py` 里既不出现 `DRAFT` 也不出现 `draft`，`docs/` 的 DRAFT 状态、票数、是否已裁决都不进任何检查。

同族的 `docs/BALLOT_GATE.md` 是这 10 份里唯一带"多选题"的：5 个选项 A–E 在文档表里与 `benchmarks/results/gates/143007/ballot_cost.json` 的 `options`（一个 5 元素的 list，每个元素带 `bar`/`cv_clear`/`false_accepts_per_100_draws` 等字段）一一对应，其中**选项 A 的 bar 就是现行默认值**（`scripts/run_gate.py` 的 `--min-perf-index` 默认 `1.03`，见该文件第 117 行），即这张票的 5 个选项里有一个是"什么都不改"——它从 143007 起已经过了 385 行 ledger，仍没有任何机制在轮次里提醒"有一张票没投"。

同一个 `1.03` 也被归档侧钉住：`scripts/check_evidence.py` 第 47 行的 `GEN2, BAR` 就是这一对值。

对一轮 release-safety 记录的意义：`DRAFT` 是本仓库里唯一表示"算完了但没生效"的状态词，而它是**纯散文**。一轮循环如果把某份 DRAFT 当成依据引用，不会触发任何告警；反过来，一份 DRAFT 被人类裁决后改成别的措辞，也不会有任何臂发现"清点表过期了"。这与 §7.74 的结论同源：文档的可达性与承重性都不在检查面上。

**这条口径抓不到什么**：(1) 判据是"前 6 行 + 状态/标题词"，只在正文深处写"本节仍是 DRAFT"的文件（如给 `PROPOSAL_CV_DECOMPOSITION.md` 追加附注的写法）会被算成一次、而另一种写法会被漏掉；(2) 只数"有几份自称 DRAFT"，不判断这 5 份之间是否互相矛盾、是否有一份已经事实上被别的文档取代；(3) 无 `cycle` 戳的 4 份在这里只能记"—"，本节的"等待行数"对它们不适用，不能读成"刚提出"；(4) 没有读 `.orchestrator/` 里可能存在的投票记录（那是 gitignore 的本地状态），所以"人类投过票但文档没改"这一情形既看不见也无法排除。

### 7.77 906 行 ledger 与 `prerelease` 上 1801 个提交对账：871 行能在提交信息里找到自己的 run id，35 行一处也找不到（但都留着门禁目录）

ledger 行与提交是两套账：一行 ledger 由 `record_ledger.py` 写，提交由人/循环提，二者之间唯一的桥是**提交信息里的 run id**。本节量这座桥的覆盖率。口径：取 `prerelease` 全部 1801 个提交的 subject + body（`%s%x1f%b`），把 906 个 ledger run id 逐个做**词边界**匹配（前后不得是数字，`020001-r2` 整体算一个 token），"出现"= 至少一个提交信息里含该 id。

实测快照：

- **871 / 906 行（96.1%）** 至少在一个提交信息里出现；其中 **805 行**出现在 subject 里，其余 66 行只在 body 里。
- **35 行在任何提交信息里都找不到自己的 id**。这 35 行**全部有 `benchmarks/results/gates/<id>/` 目录**——证据在树上，只是提交信息没提它。其中 4 行带 `-rN` 后缀（`020001-r2`、`021001-r2`、`024001-r2`、`102001-r2`），31 行是普通 6 位 id；时间上从 `051153`、`053158`、`055008`（12-07 上午）一直到 `193249`、`192012`（12-07 晚间），不是集中在某个单一批次。
- 反方向干净：**没有任何一个 `release(<id>)` 提交指向不存在的 ledger 行**（0 个）。
- `release(<id>)` 这个前缀本身只有 **17 个提交、覆盖 16 个不同 run id**：`052001`、`053001-r2`、`054001`、`055002`、`060001-r2`、`061001-r2`、`062003`、`063001-r2`、`064001`、`065001`、`070002-r2`、`071001`、`072001`、`073001`（**两次**）、`074002`、`075002-r3`。也就是说这套"归档提交"写法只覆盖最近的 16 行，其余 **890 行**的提交用的是别的写法（`bench(...)`、`evidence(...)`、`chore`、`wip` 等）；`prerelease` 上 subject 前缀的前几名是 `bench` 245、`docs` 146、`chore` 136、`wip` 85、`fix` 74、`release` 17。
- `073001` 的两个 `release(...)` 提交是同一轮里第二次补丁（A18 的 `proposals.record` 指针修正）；这说明"一行 ledger 一个归档提交"并不是硬约束，重复是允许的，本节只把它记成一个 id 的两条记录。

对一轮 release-safety 记录的意义：`record_ledger.py` 保证行本身进树，但**不保证它被一次提交"署名"**。当一行 ledger 只被 `git add -A` 顺带提交、而提交信息写的是"归档"而不带 id 时，事后想从 `git log` 反查"这一行是哪一轮、哪次改动带来的"就只能靠文件路径（`benchmarks/ledger/<id>.json` 的首次 add 提交），而不能靠提交信息。本轮的 35 行就是这种情形：它们的第一条（也是唯一一条）add 提交信息里没有 id。

**这条口径抓不到什么**：(1) 提交信息里的 id 只证明"提到过"，不证明那个提交就是写这一行的提交——把 id 写进一条无关提交也算命中；(2) 只匹配词边界内的 6 位数字，若某轮把 id 写成 `run-051153` 或写进文件名而非信息，本节视作未出现（前者能命中，后者不能）；(3) `073001` 这类重复提交被计成"1 个 id 有 2 条提交"，本节无法区分"修错重提"与"两次独立归档"；(4) 35 行的门禁目录存在性只查目录，不查目录里是否只有 `no_gate.json` 而没有真正的测量产物。

### 7.78 8 份 worker 提案的唯一副本在 `.gitignore` 里：`.orchestrator` 有 693 轮、2747 个 JSON，git 里只剩被批准的那一个 id

每轮循环都要写 8 行 worker 提案（`{agent,claim,measured,variable,verdict,id}`），TL 只批准其中 1 行。本节量这两类东西各自落在哪里。口径：`git check-ignore` 判定归属；`.orchestrator/proposals/<run>/` 的目录数按 `os.path.isdir` 统计；"被追踪"= 出现在 `git ls-files` 或 `git grep` 里。

实测快照：

- `.gitignore` 第 11 行是 `.orchestrator/`，上一行注释写的是"Orchestrator runtime state (cycle lock, local agent logs)"。这个目录当前 **3090 个文件、26 MB**；其中 `.orchestrator/proposals/` 占 **693 个 run 目录、2747 个文件、22 MB**——每轮 8 行 worker 提案、1 行 TL 裁决、以及被批准 lane 的施工记录都在这 22 MB 里。
- **907 行 ledger 里，只有 693 行还有本地提案目录**，其余 **214 行**的 `.orchestrator/proposals/<run>/` 已经不在磁盘上（`000002`、`001005`、`001511`、`002004`、`002252`、`003246` 等最老的一批全在其中）。目录一旦删除或换机器，那 214 轮的 8 行提案就没有第二份副本。
- ledger 行的 25 个键里与提案有关的只有 **3 个字符串**：`proposal_id`（被批准的那一个）、`tl_approval`、`tl_signoff`。**8 份提案的 `claim`/`measured` 文本没有任何一个字进 ledger 行**（`080050.json` 的键是 `accuracy, agent, baseline, branch, candidate, config, created_at, decision, failure_reasons, gate_artifact, gate_duration_s, gates, kind, main_touched, metrics, model, notes, perf_index, proposal_id, provenance, reason, rounds, run_id, schema_version, tl_approval, tl_signoff`）。
- git 侧还能看到**被批准 lane 的 8 个 id**：`benchmarks/results/gates/*/no_gate.json` 里有 192 个被追踪文件含 `-w8` 这类后缀 id；但被否掉的 7 行的正文（"refuted: folded into the approved w1 lane" 那一句）在**全部被追踪文件里出现 0 次**——它只存在于 `.orchestrator/proposals/<run>/proposals.json`。
- `no_gate.json` 的 `proposals` 字段本身也不统一：801 份 `no_gate.json` 里 **532 份是 dict、133 份是 list、136 份根本没有这个键**；`filed` 的基数从 1 到 12 都有（98 份 dict 的 `filed` 是 8 元素 list，157 份 dict 的 `filed` 是整数 8，另有 226 份只记 1 个 id，38 份是 `null`）。所以即使只看被追踪的那半边，"这轮提了几份、都叫什么"也没有稳定形状。

对一轮 release-safety 记录的意义：这套流程的核心产物是"8 个只读 worker 各提了什么、为什么 7 个被否"，而它的**唯一副本被 `.gitignore` 明确排除**。git 里能重建的只有：被批准的那个 id（ledger 行）、8 个 id 的名字（部分 `no_gate.json`）、以及 8 份提案的**结论**（ledger 的 `reason`/`failure_reasons`），但重建不出任何一份提案的**测量文本**。换句话说，`docs/TEAM_PROTOCOL.md` 说的"提案留档"在版本库里是空的，只在跑这一轮的那台机器上有。

**这条口径抓不到什么**：(1) 只数目录与文件，不读内容，所以"2747 个文件里有多少其实是空的或不完整的 proposals.json"本节不知道；(2) 214 行没有目录不等于"提案丢了"——它们可能从未写过提案（早期轮次结构不同），本节只报事实不判因；(3) `.orchestrator` 是 gitignore 的本地状态，换机器/清目录后本节的 693 这个数会单向变小，历史值不可复现；(4) `-w8` 的 192 个文件只说明"某个含 -w8 的字符串在文件里"，不证明那 8 个 id 都指向同一轮的 8 个 worker。

### 7.79 `gate_registry.json` 的派生口径：908 行登记表是怎么算出来的，以及它不证明什么

`benchmarks/results/gate_registry.json` 是本仓唯一一份"对全部历史记账做二次判定"的派生物。
它的输出路径写死在 `scripts/gate_registry.py:47`，`build_registry()`（`scripts/gate_registry.py:167`）
的输入只有两样东西：`benchmarks/ledger/*.json` 与归档证据目录是否存在；不加载模型、不读 git、不看时钟。
机器可读 JSON 用 `sort_keys=True` 序列化（`scripts/gate_registry.py:345`），同目录的
`benchmarks/results/GATE_REGISTRY.md` 由 `render_markdown()`（`scripts/gate_registry.py:253`）
从同一个 dict 渲染，两者不会各说各话。

下面这张表是 082002-r2 轮在 base `b33dc429` 上实测的快照。

| 项 | 值 |
| --- | --- |
| ledger 条目数 / registry `entries` 长度 | 908 / 908 |
| `benchmarks/results/gates/` 下的目录数 | 873 |
| 有登记行但磁盘上没有目录 | 36 |
| 磁盘上有目录但登记表里没有行 | 1（`aa_calibration`） |
| `status = not_assessed` | 797 |
| `status = measured_clean` | 59 |
| `status = measured_unstable` | 29 |
| `status = recorded_true_unmeasured` | 23 |
| `recorded_g4` 为 None / true / false | 797 / 82 / 29 |
| `structural_g4` 为 None / true / false | 820 / 59 / 29 |
| `metrics` 为 null / measured / empty | 809 / 88 / 11 |
| `evidence = no_gate.json` | 802 |
| `evidence = comparison.json` | 67 |
| `evidence = —` | 36 |

**计数规则**（照这四条读，表才闭合）：

1. 一行 = 一个 `benchmarks/ledger/*.json` 文件，不是一次 gate、也不是一个目录。
   `ls benchmarks/ledger/*.json | wc -l` 得 908，与 `entries` 长度相等；因为 `aa_calibration`
   这样的手工标定目录没有账本行，所以目录数 873 比行数少，差额与"有行无目录"的 36 不能互相抵消。
2. `status` 是四值互斥的：`_status()`（`scripts/gate_registry.py:112`）只吃
   (`recorded_g4`, `structural_g4`, `metrics`) 三元组；`metrics` 的三态由
   `_metrics_state()`（`scripts/gate_registry.py:101`）从 null / `{}` / 有值折成 null / empty / measured。
   797 + 59 + 29 + 23 = 908，四类不漏不重。
3. `evidence` 列由 `_evidence()`（`scripts/gate_registry.py:139`）扫 gate 目录得到，扫不到就写 `—`。
   写 `—` 的集合与"有行无目录"的集合严格相等（各 36 条），所以这一列可以直接当目录存在性用。
4. 两个 `false` 集合完全重合：`recorded_g4` 为 false 的 29 条与 `structural_g4` 为 false 的 29 条是同一批编号；
   两者不一致的行恰好 23 条，也正是 `recorded_true_unmeasured` 的 23 条（`:208` 的 `moves`）。
   也就是说这份登记表里**不存在**"structural 为 false 而 recorded 为 true 以外"的漂移方向。

**内置不变量**：`invariant` 声明 boundary 为 `131730`、豁免 23 个 run_id、`violations` 为空。
按该规则独立重算一遍（boundary 之后、不在豁免名单、`recorded_g4` 为 true 且 `metrics` 非 measured），
命中数仍为 0，与文件自述一致。

**这条口径抓不到什么**：

1. 它不重跑任何东西。`measured_clean` 只说明"这一行有 metrics 且结构规则判过"，
   与 perf index、与准确性、与门禁是否该通过都无关；把 59 当"59 次合格性能验证"读是错的。
2. `—` 不等于未测。36 个没有 gate 目录的行里有 18 行 `metrics = measured`，证据来自账本自带的
   metrics 字段，"没有归档目录"和"没有做过测量"是两件事。
3. 797 个 `not_assessed` 是 no_gate 轮次的默认归宿，不是失败率：802 行 `evidence = no_gate.json` 里
   没有任何一行 `metrics = measured`，其中 6 行（`110009`、`113036`、`114011`、`115006`、`125347`、`130009`）
   还是历史误记的 true。
4. 豁免名单目前是冗余的：23 个豁免编号全部排在 boundary `131730` 之前，把它们从 `exempt_run_ids`
   里删掉，`violations` 依然为空。换句话说这条不变量当下是空约束，它证明不了"131730 之后的记账器没再误记"；
   要让它真正有约束力，得出现一条 boundary 之后、`recorded_g4` 为 true 且 `metrics` 非 measured 的行——
   现在恰好 0 条。
5. `aa_calibration` 那一侧完全看不见：那里是 `gate_aa`、`gate_aa2`、`gate_aa3`、`gate_aa4`、
   `gate_aa105009` 五个手工标定产物加一个 `summary.json`，登记表按账本驱动，天然不登记它们。

### 7.80 11 个版本快照 `manifest.json` 的 `cases` 能反算出 `perf_index`，`cycle` 不是轮次号而是账本序号

`benchmarks/results/versions/vNNN/manifest.json` 是唯一一份"把一次通过的性能测量按版本存档"的文件。
本轮把 11 个快照和账本行做了逐项对照，结论有两条：`cases` 里三个比例用几何平均能一位不差地还原
`perf_index`；而 `cycle` 这个字段根本不是"第几轮"，它是该账本行按 `created_at` 排序后的 1 基序号。

| 项 | 值 |
| --- | --- |
| `benchmarks/results/versions/v*/` 快照数 | 11 |
| 账本中 `decision = accepted` 的行数 | 11 |
| 两个集合的 `run_id` 是否完全相等 | 是 |
| 每个快照的 `cases` 条目数 | 3（`decode_b1`、`decode_b8`、`prefill_512`） |
| 由 `cases` 三比例几何平均反算 `perf_index` 与存档值一致的快照数 | 11 |
| 反算偏差（浮点尾差） | 除 v003 有一个 ulp 级尾差外，其余 10 个完全相等 |
| 账本行里存在 `cycle` 字段的行数 | 0 |
| `manifest.cycle` 等于该行按 `created_at` 排序的 1 基序号 | 11 / 11 |
| `manifest.accuracy` 被压成字符串 `12/12` 的快照数 | 11 |
| `accuracy` 明细里带 `mode`、`git_commit`、`model_sha256`、`golden_sha256`、`invalid_token_ids` 的快照数 | 3（v009、v010、v011） |
| 带 `cv_max` 的快照数 | 11 |
| 顶层带 `cv_max` 键的 accepted 账本行数 | 0 |

`perf_index` 的还原口径就是门禁自己的公式：`run_gate.py:418` 写的
`(r_b1 * r_b8 * r_pre) ** (1.0 / 3.0)`，`run_gate.py:701` 又从三元组重算一次。三个 ratio 的乘积开三次方
即几何平均，所以这一步验证的是"快照有没有把三个比例原样存下来"，不是"这次测量准不准"。

`manifest.cycle` 的真实含义可以直接对出来：把全部账本文件按 `created_at` 升序排，accepted 行分别落在
第 1、3、8、11、12、13、29、76、216、218、316 位，与 11 个快照里写的 `cycle` 一一相等。
账本行本身没有 `cycle` 键（一条 accepted 行只有 20 个键），所以这个数字是快照时现算的，不是抄来的。

**计数规则**：

1. 一个 `manifest.json` = 一个 `vNNN` 目录 = 一次 accepted；目录数、accepted 行数、manifest 数三者都是 11，
   且 `run_id` 集合完全相等，所以"11 个版本"不靠目录名数，靠 `run_id` 对账。
2. 反算前必须确认 `cases` 里恰好是三件套；少一个 case 的旧格式无法反算，本轮 11 个都齐。
3. `cycle` 的序号必须对**全部**账本行排序后取位置，不能用 accepted 子集排序——后者会得到 1 到 11，
   与存档里的数字完全不同。
4. `accuracy` 是单向投影：账本里是 `{passed, exact, total, token_agreement, ...}` 字典，快照里是字符串
   `12/12`；只能从快照回查账本，账本侧没有同名键可用于反向核对。

**这条口径抓不到什么**：

1. 几何平均恒等式近乎定义成立：`cases` 与 `perf_index` 出自同一次 comparison 的同一次计算，
   还原成功只说明快照没有丢字段、没有换权重口径，它对 ratio 本身的测量质量没有任何约束。
2. `cycle` 是派生值，会整体漂移：它按 `created_at` 排序得出，任何一条更早时间戳的行被追加进来，
   之后所有版本的 `cycle` 都会加一；稳定的主键只有 `vNNN` 目录名与 `run_id`。
3. `cv_max` 是快照独有字段，账本行顶层没有它，所以本轮的"11 / 0"只能读作"快照多存了一列"，
   不能用它去校验账本，也不能用账本去校验它。
4. 11 个版本只覆盖 909 条账本行里的 11 条：版本目录连续无空洞，只说明拒绝轮次从不生成快照，
   不代表每一次被拒的测量都被复核过。

### 7.81 压测提示词是仓库自己的文本：语料取 README 与示例脚本（`LICENSE` 缺失静默跳过），golden 只取 README，且已与今天的 README 分叉

`benchmarks/bench_cpu.py` 的压测语料不是数据集，是仓库里的几份文本：`load_corpus()`
（`benchmarks/bench_cpu.py:271`）依次读 `README.md`、`LICENSE`、`examples/api_client.py` 三份文件，
用两个换行拼起来当 token 流，全部读不到才退回一句重复 500 次的占位文本。
`benchmarks/make_golden.py` 的门禁提示词更窄：`build_perf_cases()`（`benchmarks/make_golden.py:73`）
只读 `README.md`，切成 8 段 128 token 的 decode 块加一段 512 token 的 prefill，并要求 README 至少有 1536 个 token。

本轮实测到的四件事：

| 项 | 值 |
| --- | --- |
| `README.md` 字符数 | 14196 |
| `LICENSE` 是否存在 | 否（0 次提交，文件不在树里） |
| `examples/api_client.py` 字符数 | 3583 |
| 今天 `load_corpus()` 实际拼出的字符数 | 17779 |
| 今天 `README.md` 的 token 数（Qwen3 tokenizer） | 6854 |
| `benchmarks/golden/golden.json` 的 sha256 | `654aaf2a236d93e461ad4c350047d82c183f5da370e0ec1750d4c4368fd03f85` |
| 该 sha256 是否等于 v009、v010、v011 的 `golden_sha256` | 是 |
| 冻结的 512 token prefill 与今天 README 前 512 token 的差异 token 数 | 304 |
| 首个差异位置（0 基） | 205 |
| 8 段 128 token 块中与今天 README 完全一致的数量 | 1（只有第 0 段） |
| 1024 个块 token 中不一致的数量 | 812 |
| `benchmarks/results/` 下出现 `corpus` 字样的文件数 | 0 |
| 精度用例数量 | 12（全部是写死的短句，与 README 无关） |

也就是说：门禁用的提示词是 12 月某次从 README 切出来后被冻结的；今天的 README 只在第 205 个 token 之前
与它相同，再往后就分叉了。精度侧的 12 条用例是常量字符串，不受影响；受影响的是 `decode_b1`、`decode_b8`、
`prefill_512` 三个性能用例的 prompt 内容。

**计数规则**：

1. "语料字符数"按 `load_corpus()` 的口径算：只有 `path.exists()` 为真的文件才参与，缺文件不报错也不补位；
   因此 14196 + 3583 = 17779，不是"三份文件之和"漏算，而是第三份从来不存在。
2. "分叉"用同一 tokenizer（`/data/home/lucasbai/models/Qwen3-0.6B`）编码今天的 README，与 `golden.json` 里
   冻结的 `prompt_token_ids` 逐位比较；首个不相等的下标即分叉点，不是按行号或字符数判断。
3. `golden_sha256` 只能证明文件没被重写，不能证明它与今天的 README 一致；这两个结论必须分开记。
4. 归档侧没有任何语料哈希可查：`benchmarks/results/` 下 `corpus` 出现 0 次，所以历史 bundle 无法反推出
   当时送入的提示词文本，只能反推出 `golden.json` 的哈希。

**这条口径抓不到什么**：

1. 这次分叉不影响任何一个历史门禁数字：`run_gate.py` 读的是冻结的 `golden.json`，不是当场从 README 生成，
   所以已归档的 `perf_index` 与今天的对比如旧可比；分叉只意味着"再跑一次 `make_golden.py --force` 就会得到不同的提示词"。
2. 缺 `LICENSE` 是静默失败：守卫只判 `exists()`，没人会收到告警；只要有人往树里补一份 LICENSE，
   语料长度、prompt token 流、块哈希都会变，而 `load_corpus()` 的注释仍写"三份文件"。
3. 精度 12/12 与语料无关，故不能用它来兜住这类漂移：那 12 条用例是常量短句，README 怎么改都不会动。
4. 这三份文件里 `README.md` 有 230 次提交、`examples/api_client.py` 只有 1 次，所以语料实际上常年随文档一起变；
   想稳定复现，只能记录语料哈希或把提示词自身入库——当前两者都没有。

### 7.82 11 个 `MINI_VLLM_*` 开关：9 个在文档里一个字都没有，2 个连测试都没有，而门禁产物里没有任何结构化字段能记下"这一轮设过它"

引擎和基准工具的行为靠 11 个环境变量开关控制。本轮把它们分成三处覆盖来数：代码读点、文档提及、测试覆盖，
再看门禁产物有没有记下它们的取值。

| 变量 | 代码读点 | 文档提及的文件数 | 测试文件数 |
| --- | --- | --- | --- |
| `MINI_VLLM_BENCH_MODEL` | 基准/门禁入口 | 2 | 2 |
| `MINI_VLLM_PREFILL_THREADS` | `mini_vllm/platform.py:70`、`:95`、`:104`、`:109` | 1 | 3 |
| `MINI_VLLM_KV_MIRROR_MB` | `mini_vllm/engine/model_runner.py:301` | 0 | 6 |
| `MINI_VLLM_KV_MIRROR_MAXLEN` | `mini_vllm/engine/model_runner.py:304` | 0 | 4 |
| `MINI_VLLM_ATTN` | `mini_vllm/platform.py:52`、`:56` | 0 | 2 |
| `MINI_VLLM_DEVICE` | `mini_vllm/platform.py:16` | 0 | 0 |
| `MINI_VLLM_COMPILE` | `mini_vllm/platform.py:117` | 0 | 0 |
| `MINI_VLLM_GATES` | 校验脚本 | 0 | 3 |
| `MINI_VLLM_GATE_MODEL` | 门禁入口 | 0 | 2 |
| `MINI_VLLM_API_KEY` | 服务端示例路径 | 0 | 2 |
| `MINI_VLLM_CGROUP_ROOT` | 基准工具 | 0 | 3 |

汇总成四个数：11 个变量、文档覆盖 2 个、零测试 2 个（`MINI_VLLM_DEVICE`、`MINI_VLLM_COMPILE`）、
其中能直接改变吞吐的 6 个（`MINI_VLLM_DEVICE`、`MINI_VLLM_ATTN`、`MINI_VLLM_COMPILE`、
`MINI_VLLM_PREFILL_THREADS`、`MINI_VLLM_KV_MIRROR_MB`、`MINI_VLLM_KV_MIRROR_MAXLEN`）。

再看记录侧：`benchmarks/results/gates/*/gate.json` 有 26 个键（`accuracy`、`perf`、`perf_index`、
`failure_reasons`、`min_perf_index`、`pytest`、`test_suite`、`errata`、`loadavg` 等），其中没有任何一个
是"环境开关取值"块；也就是说一次门禁跑完之后，产物能证明用了哪个模型、哪个基线、哪个阈值，
却证明不了 `MINI_VLLM_COMPILE` 是不是开着。归档里提到这些变量的产物有 27 个文件，
逐个解析后 27 个全部落在散文型字段（`note`、`one_variable`、`errata`、`deferred_findings`、
`proposals.gist`、`defect_provenance.measurement`、`correctness_evidence.regression_matrix`），
结构化字段里 0 个。

**计数规则**：

1. "文档提及"按文件计：在 `docs/` 与 `README.md` 里 grep 变量名，命中文件数，不是命中次数；
   命中 0 表示该变量在整个文档面里不存在。
2. "测试文件数"同样按文件计，范围是 `tests/`；0 表示没有任何测试读过这个变量名。
3. "能改变吞吐"只算出现在前向路径（平台选择、编译开关、注意力后端、prefill 线程池、KV 镜像分配）的开关；
   `MINI_VLLM_API_KEY`、`MINI_VLLM_GATES`、`MINI_VLLM_CGROUP_ROOT`、`MINI_VLLM_GATE_MODEL`、
   `MINI_VLLM_BENCH_MODEL` 只影响鉴权或工具入参，不计入。
4. 记录侧的数法是把 27 个命中文件的 JSON 递归展开，看命中字符串落在哪条键路径上；
   路径名是散文键就算散文，只有在类似 `env`/`config`/`knobs` 这种结构化块里才算被记录。

**这条口径抓不到什么**：

1. 它不说明门禁数字不可信：这 6 个吞吐开关默认都不开，而且基线侧与候选侧共用同一份环境，
   所以同一次门禁内部的比较仍然成立；风险只在"两次门禁之间环境变了而产物看不出来"。
2. 散文提及不算记录：27 个文件里那些句子能被人读到，但不能被查询，也不能阻止下一轮用不同的值再跑一遍。
3. 这里的"零测试"只表示没有测试引用变量名，不表示那段解析代码没被执行过——相邻的平台选择代码可能间接覆盖到。
4. A298 已经管了另一件事：同一个变量在不同站点的回落值是否一致。本节数的是文档、测试、产物三处的覆盖，
   与回落值口径不重叠，两边都通过也不代表环境面就被钉住了。

### 7.83 34 个引擎模块、5983 行：4 个空包标记、7 个模块没有任何测试直接 import、433 个测试文件里只有 75 个碰过引擎

`mini_vllm/` 是唯一不能改的部分（本仓库只允许改 docs/artifacts），所以"它到底有多大、被谁引用"值得单独数一次。
按 `mini_vllm/**/*.py` 逐个解析 AST 统计 import 边，再把 import 方按目录拆开，得到下面这组数。

| 项 | 值 |
| --- | --- |
| `mini_vllm/` 下的 `.py` 文件数 | 34 |
| 总行数 | 5983 |
| `__init__.py` 为 0 行的包标记 | 4（`engine`、`layers`、`server`、`utils`） |
| 最大的 5 个文件（行数） | `engine/model_runner.py` 812、`server/api_server.py` 735、`engine/async_engine.py` 519、`layers/attention.py` 418、`utils/loader.py` 389 |
| 最大 5 个文件占总行数 | 2873 / 5983 |
| `tests/` 下 `.py` 文件数 | 433 |
| 其中直接 import 过任一 `mini_vllm.*` 模块的文件数 | 75 |
| `scripts/` 下 `.py` 文件数 / 其中 import 引擎的 | 10 / 0 |
| `benchmarks/` 下 `.py` 文件数 / 其中 import 引擎的 | 101 / 45 |
| `examples/` 下 `.py` 文件数 / 其中 import 引擎的 | 2 / 1 |
| 没有任何测试文件直接 import 的模块 | 7（`__main__`、`engine/llm_engine`、`layers/activation`、`layers/layernorm`、`layers/rotary_embedding`、`models/llama`、`server/cli`） |

7 个"没被测试直接 import"的模块里有 5 个是被别的模块间接带进来的：`engine/llm_engine` 由 `engine/async_engine` 拉起，
`layers/activation`、`layers/layernorm`、`layers/rotary_embedding` 由 `layers/attention` 与模型定义拉起，
`server/cli` 由 `__main__` 拉起。真正只有入口才碰得到的是 `__main__.py`：全文件 8 行，只做一件事——
把 `python -m mini_vllm <command>` 转给 `mini_vllm.server.cli.main`。

另一个容易误读的比例是 75 / 433：多数测试文件根本不 import 引擎，它们测的是脚本行为、文档一致性、归档产物形状；
引擎侧的白盒测试集中在 75 个文件里，最大宗的入口是 `mini_vllm` 顶层包、`mini_vllm.engine` 与 `mini_vllm.layers`。

**计数规则**：

1. "模块"按文件算，一个 `.py` 一个模块，`__init__.py` 也算；34 这个数用 `rglob("*.py")` 得到，不含 `__pycache__`。
2. "直接 import"只认该文件自身 AST 里的 `import` / `from ... import`，不追传递依赖；所以"没被 import"
   与"没被执行"是两件事。
3. import 方按顶层目录拆开统计，`benchmarks/` 的 101 个文件里包含归档门禁脚本（`benchmarks/results/gates/*/*.py`），
   它们属于不可变证据，也一并计数，但没有任何一个 import 引擎。
4. 空包标记只数 0 行的 `__init__.py`；`mini_vllm/__init__.py` 有 18 行导出，`models/__init__.py` 有 25 行模型注册，都不算空。

**这条口径抓不到什么**：

1. "没有被测试直接 import"不等于没有覆盖：`layers/layernorm` 之类的模块被 `attention` 与模型定义间接调用，
   走的是端到端用例，删掉它一样会让 4490 个用例变红；只有 `__main__.py` 是纯入口。
2. 行数不是工作量也不是风险：`server/api_server.py` 的 735 行里大头是路由与协议适配，而 `platform.py` 只有 267 行
   却握着 6 个吞吐开关（见 §7.82），按行数排优先级会把它排到很后面。
3. 433 与 75 的差额不能读成"358 个测试与引擎无关"：很多测试通过 `benchmarks/` 的入口脚本间接驱动引擎，
   第 2 条规则已经把这类间接路径排除在计数之外。
4. 本轮只数静态 import 边，没有统计运行时真正加载了哪些模块；可选后端（`MINI_VLLM_ATTN`、`MINI_VLLM_COMPILE`）
   决定的分支在这张表里完全看不出来。

### 7.84 `requirements.txt` 与 `pyproject.toml` 是同一份清单的两份拷贝：9 行逐字相同、都没有上界，而 `requirements.txt` 被 0 个文件引用

依赖声明有两份：`pyproject.toml` 的 `[project].dependencies` 与仓库根目录的 `requirements.txt`。
本轮逐行比对，得到的结论是它们不仅一致，而且是同一份文本的两份拷贝——9 条依赖的行序与约束字符串完全相同。

| 项 | 值 |
| --- | --- |
| `pyproject.toml` 里的运行时依赖数 | 9 |
| `requirements.txt` 里的依赖行数 | 9（另有一行注释） |
| 两份清单中约束字符串逐字相同的条数 | 9 |
| 带版本上界的依赖数 | 0 |
| 带精确固定版本（`==`）的依赖数 | 0 |
| 带哈希校验的依赖数 | 0 |
| 仓库根目录的锁文件数（`poetry.lock`、`uv.lock`、`Pipfile`） | 0 |
| 引用 `requirements.txt` 的文件数（md/py/yml 全仓 grep） | 0 |
| 可选组 `dev` 的条目数 | 3（`pytest`、`httpx`、`requests`），只存在于 `pyproject.toml` |
| 可选组 `gpu` 的条目数 | 2，`pyproject.toml` 写 `triton>=3.0.0`，`requirements.txt` 的注释只写 `triton`（丢了版本约束） |
| 单文件使用的运行时依赖 | 4（`uvicorn`、`pydantic`、`xxhash`、`tqdm` 各只被 1 个 `.py` import） |
| `torch` 被多少个 `.py` import | 106 |
| 归档里 `env.json` 的数量 | 1（记录 python 3.11.6、torch 2.15.0+cpu） |
| 版本快照 `manifest.json` 的 `contract` 键数 | 4（`model`、`dtype`、`device`、`threads`） |
| 该 `contract` 里记录依赖版本的键数 | 0 |

也就是说：安装契约只有下界，"用哪一版 torch 跑的"这件事在归档侧只剩 1 份 `env.json` 与一句散文，
而 11 个版本快照的 `contract` 只记模型名、dtype、device、线程数，不记 torch 与 python 的版本。

**计数规则**：

1. "逐字相同"按 `pyproject.toml` 依赖列表与 `requirements.txt` 依赖行去除首尾空白后逐行比对，
   9 行全部相等；注释行与空行不参与比对。
2. "被引用"按文件计：在 `docs/`、`README.md`、`*.py`、`*.yml` 里 grep `requirements.txt`，
   命中 0；CI 用的是 `pip install -e ".[dev]"` 这条路，从不读这份文件。
3. "单文件使用"按 AST 顶层模块名统计 import 方文件数，动态导入（`importlib`）不计。
4. 可选组只数 `[project.optional-dependencies]` 下的条目；`requirements.txt` 里没有可选组，它的注释不构成声明。

**这条口径抓不到什么**：

1. 一致不等于可靠：两份清单同源只说明"抄得对"，它们同时放宽到"任何 >= 下界的版本"，所以下一条
   `torch` 或 `transformers` 小版本就能把 106 个 import 点带进一个新行为，而清单不会变。
2. 没有锁文件就不能从清单复现环境：归档里唯一的 `env.json` 是某次基准的副产品，不是安装输入；
   想复现 torch 2.15.0+cpu 只能靠这句记录，清单本身允许从 2.4.0 起任意版本。
3. `requirements.txt` 被 0 个文件引用，不代表它是死文件：外部使用者完全可能照 README 之前的版本手工 `pip install -r`，
   本轮只能证明仓库内的文档、CI 与代码都不读它。
4. 依赖使用深度只说明"多少文件 import 了它"，不说明运行期是否必需：`uvicorn` 只在启动服务时用到，
   但它是 `mini-vllm serve` 的硬依赖，单文件并不等于可删。

### 7.85 把本手册当审计日志来数：84 节、3215 行、21 张表，只有最近 11 节写了"这条口径抓不到什么"，而 §7.2 排在 §7.1 前面

§7 已经写了 84 节，每节都是一轮不可施工时的替代产出。本轮把这份手册本身当成一个被测对象，数它的结构。
下面的数字是本节写入前的快照，因此本节的标题行数（+1 节）不计入表内。

| 项 | 值 |
| --- | --- |
| `docs/*.md` 总行数 | 8447 |
| 其中 `CYCLE_RUNBOOK.md` 行数 | 3215 |
| §7 的节数 | 84（编号 1 到 84，无缺号、无重号） |
| §7.1 到 §7.84 的行数：最少 / 最多 / 平均 | 16 / 96 / 35 |
| 表格数（分隔行只有横线与竖线的表） | 21 |
| 至少引用一处"文件名:行号"的节数 | 28 |
| 写了"这条口径抓不到什么"小节的节数 | 11 |
| 这 11 节是哪几节 | §7.74 到 §7.84，连续 11 节 |
| 编号顺序出现断裂的位置 | 1 处：§7.2 出现在 §7.1 之前 |

两个发现值得单独记：

1. **反面证据的写法是最近才引入的**。§7.1 到 §7.73 这 73 节没有一节写"这条口径抓不到什么"，
   从 §7.74 起才连续 11 节都写。也就是说前 73 节读者只能看到"抓到了什么"，看不到这条口径的边界，
   而它们的正文并没有因此变短（平均 35 行，比含边界小节的平均值还高）。
2. **§7.2 排在 §7.1 前面**。编号本身连续（1 到 84 一个不缺、没有重号），但文档顺序在第 2 节处断裂：
   实际顺序是 §7.2、§7.1、§7.3……这是本轮唯一发现的排序缺陷，且不影响任何一节的内容。

行数分布上，最短的节 16 行、最长的 96 行；84 节合计 3215 行，占 `docs/` 全部 8447 行的三分之一以上，
所以这份手册已经不是一个附录，而是文档面的主体。

**计数规则**：

1. 一节 = 一行 `### 7.<数字> ` 开头的标题；正文范围到下一个 `### 7.` 标题或 `## 8.` 之前，
   代码块里的 `###` 不计数，因为标题行以 `### ` 顶格开头。
2. 表格只数分隔行（`| ---` 开头）；同一张表里多列分隔符只算一张表。
3. "引用文件名:行号"用行内反引号里的 `xxx.py:NN` 模式匹配，只有写出具体行号的才算，只写文件名的节不算。
4. 编号连续性用"1 到 84 的集合差"判断，与文档顺序无关；顺序断裂单独用相邻编号差是否为 1 判断。

**这条口径抓不到什么**：

1. 它不评价内容质量：一节 35 行也可能全是废话，16 行也可能把一条口径钉死了，行数与可靠性没有单调关系。
2. "写了边界小节"只是形式合规：那 11 节里的边界是不是真边界，需要逐条回读源码才能判断，本节只数有没有这一节。
3. 这次普查的对象是手册自身，不构成任何关于引擎、门禁或产物的结论；它唯一能支持的说法是"这份日志的结构在最近 11 节发生了变化"。
4. 顺序缺陷只在编号层面被检出：如果某两节内容被互换但编号仍递增，本节看不出来。

### 7.86 门禁只在"要求"里是 8 线程：四条改线程的路径、四套环境变量，和归档里唯一一份写着 16 的 env.json

8 线程是门禁的常量：`comparison.json` 的 `config.threads` 在 69 个门禁目录里全是 8，一个例外都没有（§7.57 量过这个字段）。但**进程实际开了几个线程**，归档里没有任何结构化字段记下来。这一节把仓库里改线程的四个入口逐行量一遍，并用实测证明："写了 8" 与 "跑在 8" 之间隔着三套环境变量和一次 import 顺序。

**1）归档里所有与线程数有关的记录，全量。**

| 位置 | 字段 | 值 | 份数 |
| --- | --- | --- | --- |
| `benchmarks/results/env.json` | `threads` | torch 16、interop 1、OMP 未设、MKL 未设 | 1 |
| `benchmarks/results/env.json` | `cpus` | 逻辑 32、亲和 32、物理 16 | 1 |
| `benchmarks/results/hw.json` | `torch_threads` | 16 | 1 |
| `gates/*/comparison.json` | `config.threads` | 8 | 69 |
| 嵌套与改名的 comparison 变体 | `config.threads` | 8 | 12 |
| `gates/*/accuracy.json` | 无任何线程键（共 17 键） | — | 122 |
| `gates/*/*.run.json` | 文件不存在 | — | 0 |

合计 **81 个文件**写下 `config.threads` = 8（69 个门禁目录根 + 5 个嵌套在 `aa` 子目录里的 + 7 个改名的 `comparison_attempt1/attempt2/precommit_dirty`、`attempt-1-comparison`、`endpoint_ab.comparison`），无一个非 8。计数口径：`benchmarks/results` 下 2641 个 JSON 全部解析，只统计**键名或末级键名**含 `thread` 的字段，再加上 `omp`/`mkl` 两个短键；结果 126 个文件命中，除上表外全是人工探针（如 `071007/b8_gemm_ceiling.json` 的 `head_thread_scaling`、`082007` 与 `083004` 的 `threads_seen`）。880 个 gate 目录里 238 个 `.log`、2600 个 JSON，**没有一份 `*.run.json`**——那是 `bench_gate.py` 自己产物的固定文件名（`run_gate.py:469` 用日志名换后缀），一个都没进归档。

两处反证值得并排看：唯一的 `env.json`（`2026-11-29T21:42:55+0800`）与 `hw.json` 都写 **16**，而门禁要求的是 8；两份文件都不是门禁产物，是压测脚本与硬件探针各自在 torch 默认值下的快照。**能查到"机器平时是 16"，查不到"门禁这几次是 8"。**

**2）四条路径，四个不同的变量集合。**

- **库内只有一处。** `mini_vllm/platform.py:62 prefill_threads()` 算宽池（32 逻辑核的主机上返回 24，见 `:112-113` 的 `physical * 3 // 2` 与 24 上限），`MINI_VLLM_PREFILL_THREADS` 在 `:104` 只覆盖宽池。真正调用 `torch.set_num_threads` 的只有 `mini_vllm/engine/model_runner.py:718`（放宽）与 `:722`（`finally` 里恢复），且只在 `target > configured` 时才动。**`mini_vllm/` 目录内 0 处设置 `OMP_NUM_THREADS`/`MKL_NUM_THREADS`。**
- **门禁服务端（`bench_gate.py`）四套变量。** `:55-58` 依次设 `OMP_NUM_THREADS`、`MKL_NUM_THREADS`、`OPENBLAS_NUM_THREADS`、`NUMEXPR_NUM_THREADS`，都在 `:63 import torch` 之前，顺序是对的；`main()` 的 `:298-299` 再设 torch 池（intra 8、interop 1）。它其实**准备了一份能自证的记录**——`:351-354` 的 `config` 里有 `threads`、`omp`、`mkl`、`interop`——但 `:318-321` 在 `--serve` 分支里 `return`，整段 payload 组装与落盘（`:334 payload = {` 之后、`:366` 才写盘）全被跳过，而 `run_gate.py:474` **每一轮门禁都带 `--serve`**。所以这份记录从未被写出来：归档里 `config.omp`/`config.mkl` 命中 0 次。
- **精度校验（`check_accuracy.py`）两套变量。** `:42-43` 只设 OMP 与 MKL（**没有** OPENBLAS、NUMEXPR，与门禁服务端不同），同样在 `:48 import torch` 之前；`:96-97` 设 intra 8、interop 1。它的 payload（`:163-182`，17 键）里**一个线程字段都没有**，12/12 的判定因此不携带任何线程证据。
- **压测脚本（`bench_cpu.py`）零套变量。** 全文件**不设**任何一个线程环境变量；`main()` 只在 `--threads` 非 0 时调 `torch.set_num_threads`（该参数默认 0，即"用 torch 默认"，`:1243`），`:1272` 把 interop 压到 1 且有 `try/except`（进程内二次调用会抛 `RuntimeError`）。它只在 **S9 的子进程**上补环境变量：`:1069-1071` 给 `python -m mini_vllm` 服务端塞 OMP/MKL——那是唯一"父进程把线程数传下去"的地方，且只传两个变量。它自己保存/恢复 torch 池的两处是 `:845` 与 `:856`（`scenario_threads` 扫 8/16/32）。
- **golden 生成器（`make_golden.py`）用 setdefault。** `:108-109` 是 `setdefault`，所以**外部 shell 的值优先**；`:118` 再按 `--threads` 设 torch 池。同一个数字有两个主人，且不是同一优先级。

汇总成四个数：**`torch.set_num_threads` 共 8 个调用点、分布在 5 个文件**，其中库内 2 个（同一对放宽+恢复），3 个入口各 1 个、1 个压测脚本 3 个；`set_num_interop_threads(1)` 3 个调用点，只有 `bench_cpu.py:1272` 包了 `try/except`；环境变量集合大小依次是 4 / 2 / 0 / 2（setdefault）；归档里记录实测线程数的字段 **0 个**。

**3）实测优先级：环境变量只在 import 之前有效，`set_num_threads` 永远赢。**

| 场景 | 观测 |
| --- | --- |
| 什么都不设 | intra 16、interop 32 |
| 设 OMP 4 再 import torch | intra 4 |
| 设 OMP 4 再 `set_num_threads(8)` | intra 8（覆盖环境变量） |
| import 之后再改 `os.environ` | intra 仍是 16（完全不生效） |
| `prefill_threads()` / `wide=False` / 配置 0 | 24 / 16 / 1 |

四行一次性的解释器实测，与 `tests/test_prefill_threads.py:72-78` 的断言（24、4、24、12）互相印证：**宽池 24 与窄池 16 都在同一进程里、由形状触发切换**（`model_runner.py:651 wide_prefill_applies`）。第 4 行是这一节的重点——凡是把环境变量放在 import 之后设置的写法都是空操作；仓库里三个入口恰好都写对了（`bench_gate.py:55` 在 `:63` 之前、`check_accuracy.py:42` 在 `:48` 之前、`make_golden.py:108` 在 `:113` 之前），**但没有任何测试守着这个顺序**。

`tests/` 里只有 2 个文件碰线程：`tests/test_prefill_threads.py`（8 个用例，覆盖宽/窄、上限、env 覆盖、恢复）与 `tests/test_benchmarks.py`（`:263` 断言 `env.json` 有 `threads` 键、`:272` 断言 `threads.torch >= 1`）。后者对 `OMP_NUM_THREADS` 为 `null` 完全无感——今天那份真实 `env.json` 就是 `null`。`tests/test_make_report.py:63` 的夹具更把 `OMP_NUM_THREADS` 写成 `"16"`，所以 `make_report.py:644` 那条 `OMP=未设置` 分支**在测试里从没跑到过**，而它正是真实归档会走的分支。

**这条口径抓不到什么**：(1) 全文只量"设置点"与"记录字段"，门禁进程在测量瞬间的 `torch.get_num_threads()` 从未被采样，所以"这一轮真跑在 8"是**从代码推的**，不是从产物读的；(2) 一次门禁里宽池被打开过几次、每次持续多久，归档无字段，只有 `082007`/`083004` 两个人工探针文件的 `n_threads_moved_since_last` 是例外，那不是门禁产物；(3) 上面的优先级表是 5 次单行解释器观测，没有做 profiler 级线程数采样，也没验证 OMP 池与 torch 池在 8 线程下是否真的一一对应（两者是同一份 OpenMP 运行时，但本轮没有取线程名/亲和性证据）；(4) `env.json` 全归档只有 1 份、且早于所有最近门禁，所以"历史上每轮跑几线程"这个问题用归档回答不了；(5) 未覆盖 GPU 路径（`device=cuda` 时 `torch.set_num_threads` 的意义不同）与 `MINI_VLLM_COMPILE` 打开后的编译线程，那属于另一条口径。


### 7.87 一个硬编码的"8 版"流进 4 份交付物：常量在 `make_dashboard.py:65`，而同一页上写着 11 个 accepted

累计加速那一行永远带一句免责说明："N 版逐轮同轮 ABBA 比值连乘，非端到端"。这句里的 **N 是一个常量字符串**，不是从账本算出来的。今天 accepted 版本是 11 个、账本 916 轮，而 4 份已经交付出去的文件仍在印 **8 版**——其中 `PERF_TREND.md` 的下一行就把同一件事写成了 `11 / 916`。这一节把这根线从头牵一遍。

**1）今天还在印"8 版"的文件（全量）。**

| 文件 | 行 | 同一页里的 accepted 数 | 生成于 |
| --- | --- | --- | --- |
| `benchmarks/results/PERF_TREND.md` | 9 | `11 / 916`（第 10 行） | 每次 publish 重生成 |
| `benchmarks/results/versions/v011/README.md` | 8 | 该快照是第 11 个 accepted | `033005` |
| `benchmarks/results/versions/v010/README.md` | 8 | 该快照是第 10 个 accepted | `091641` |
| `benchmarks/results/versions/v009/README.md` | 8 | 该快照是第 9 个 accepted | `082254` |

计数口径：在 `benchmarks/` 与 `docs/` 下 grep 字面量"8 版逐轮"（连同空格一起匹配），命中 6 个文件——上表 4 个、常量源 `benchmarks/make_dashboard.py:65`、以及一个 `__pycache__` 里的编译副本；`benchmarks/results/dashboard/index.html` **不在内**（它出现 1 处"几何链乘"，0 处"8 版"）。

关键不是"文档过时"这种笼统说法，而是**同一个渲染函数把新算的数字和旧硬编码的版数焊在同一行**：`PERF_TREND.md:9` 的累计倍数每轮都被重写，`PERF_TREND.md:10` 的 accepted 计数也是从账本数的，中间那句版数却是冻结的。三份 README 更直接：v009 是第 9 个 accept 时生成的，出生那天就已经把"8 版"写进交付物了。

**2）它是怎么被写死的。** 常量定义在 `benchmarks/make_dashboard.py:65`，被两处 import——`benchmarks/make_trend.py:21` 与 `scripts/version_snapshot.py:47`——并在这两处各渲染一次（`make_trend.py:165` 写 `PERF_TREND.md`，`version_snapshot.py:414` 写每个新版本的 `README.md`）。所以"改版数"要动 1 个常量，而"漏改"只会在 2 个渲染点上游一处发生，4 份文件同时错。

**3）它当初是对的。** `git log -S "8 版逐轮"` 只有一笔：`2586c7d8`（2026-11-30，`docs(claims): stop presenting the cumulative chain product as an end-to-end speed-up`）。在该 commit 里 `benchmarks/results/versions/` 恰好有 8 个目录（v001 到 v008），常量也写着 8。也就是说：**这个数字在写入当天准确，之后随着 3 次 accept 变成 9、10、11，但文字没动。** 免责说明的本意是"链乘不是端到端"，这一句仍然成立；不成立的是它顺带举的那个版数。

**4）为什么没有任何检查拦住它。** 三道关口都只看数字，不看版数：
- `scripts/check_evidence.py:17741` 的 `_A263_CUM` 正则只抓 `几何链乘（非端到端）：**<数字>×**`，`:21343-21367` 的比对清单是 heading、`perf_index`、`cumulative`、`accuracy`、`cv_max` 和三条 case 行——**没有任何一处读"版逐轮"**；
- `tests/test_chain_label.py` 有 5 个用例，钉的是免责说明里的端点数字与出处（`2.01`、`1.90`、`2.11`、`204001`）以及 trend 行里的倍数与看板重算值一致，**不钉版数**；
- 另一个相关测试文件 `tests/test_check_evidence_endpoint_claim.py`（8 个用例）同样只围绕端点声明。

顺带一个自相矛盾：`scripts/check_evidence.py:4026` 与 `tests/test_check_evidence_endpoint_claim.py` 的 docstring 都写着"`CHAIN_NOTE` tells the reader the 8-version chain product"，把 8 当成事实抄进了代码注释——**过时的数字在源码注释里也被复制了一份**，只是注释不进产物、也不被任何臂读。

**这条口径抓不到什么**：(1) 本节只追"8 版"这一个字面量，没有清查仓库里其它硬编码的版本数/轮次数（同样的形状可能存在多份，只有被 grep 到才会进这张表）；(2) "当时正确"是靠 `git ls-tree` 数那个 commit 的 `versions/` 目录得到的，如果历史上有过快照被删除或改写，这个回溯就不成立，而归档是非 append-only 的目录树，本轮无法证明它没被动过；(3) 三份 README 的"出生时版数"是用"该快照是第 N 个 accepted"推的，没有一个字段直接记录"生成时的 accepted 计数"；(4) 免责说明的**该不该**随版本数变化是判断题——如果作者本意是把"8 版"当成那次端点测量的历史背景（端点实测就是拿当时那 8 版比的），那它反而是对的，本节只能证明"它与同页的 11 个 accepted 并列时会被读错"，不能证明作者写错；(5) 没有覆盖 `docs/` 之外的读法：外部读者从 `versions/v009/README.md` 单独拿走这一句时，没有任何上下文能让他发现 8 是旧值。


### 7.88 看板目录六个文件的三种数据落点，以及只盯其中一种的门禁

`benchmarks/results/dashboard/` 里共六个文件，都是发布流水线写出来的，但数据落点分三种：

| 文件 | 字节 | 数据落在哪 | 谁写 |
| --- | --- | --- | --- |
| `index.html` | 2310220 | 全内联：5 个 `<svg>`、2 个 `<table>`、923 个 `<tr>`、1 个 `<script>`，没有独立的 JSON 载荷 | `make_dashboard.py:1069` |
| `dashboard.json` | 236193 | 机器可读的同源模型 | `make_dashboard.py` |
| `live.html` | 49976 | 页内 `<script id="seed" type="application/json">` 一段 20132 字节，占全页四成 | `make_live_dashboard.py:762` |
| `live-cycles.html` | 42886 | 零字节数字：只有外壳，2 个 `<script>` 标签 | `make_live_cycles.py` |
| `live-cycles-data.js` | 772012 | 旁挂载荷：917 个 cycle 对象，首行自述 `generated by benchmarks/make_live_cycles.py — do not edit` | `make_live_cycles.py:50` |
| `ledger-index.json` | 11486 | http 下先取它的 count 与末条 run_id 做指纹 | 同脚本 |

三种落点各有代价。`index.html` 单页 2.3 MB，但打开即看、不联网；`live.html` 把 11 份 manifest 摘要压进 20 KB 的 seed，所以新增一个 `vNNN` 就会让它过期（`prelease_publish.py:92-93` 的注释正是这么写的）；`live-cycles.html` 干脆一个数字都不带，每次刷新读同目录的 `live-cycles-data.js`（`make_live_cycles.py:1056` 的页脚也这么声明），因此 917 轮每多一轮，都要重写 772 KB 的载荷，而外壳永远不变。

发布侧把六份都算进比对集，不多不少：`DASHBOARD_FILES` 两份（`prelease_publish.py:88-90`）加 `LIVE_FILES` 四份（`prelease_publish.py:100`），`--check` 的差集因此覆盖整个目录。生成侧也是同一处调用点，主路径在 `prelease_publish.py:880-883`，临时目录干跑在 `:237` 与 `:270`。

第四个产物名存在但从不出厂：`make_live_cycles.py:51` 定义了 `STATIC = "live-cycles-static.html"`，`:1078-1079` 给它拼一段内嵌 `window.__STATIC__ = true` 的 data block，`:1134` 才是落盘分支，但 `benchmarks/results/dashboard/` 里没有这个文件，`LIVE_FILES` 里也没有它。也就是说"单文件快照"这条路径有代码、有页脚文案（`:1061`）、没有实际产物。

门禁的覆盖是不对称的。A25 只盯旁挂载荷：`check_evidence.py:2836` 与 `:4285` 读 `live-cycles-data.js`，`:2947` 的 `A25-live-cycles-drift`、`:4363` 的报错文案都写死这个文件名。`index.html` 反而有近十个臂逐格核对（`:3047` 头版 KPI、`:3158`、`:3247` 轮次轴、`:3365`、`:3474` 实测格、`:3600` CV 与理由列、`:3721` 热力格、`:4014` 时间轴条、`:4252` 决策行）。两端都有覆盖，夹在中间的 `live.html` 的 seed 没有被逐字段比对——它带着 11 份 manifest 摘要，只靠 `--check` 的文件级哈希兜底。

这条口径抓不到什么：

1. 字节数只在当前归档上成立；每轮发布都会改 `index.html` 与 `live-cycles-data.js`，上表的两个大数字会漂。
2. "占全页四成"是 20132 与 49976 的比值，不是渲染后的占比：`live.html` 的 CSS 本身也有 10 KB 量级，我没有把 `<style>` 单独切出来称。
3. `dashboard.json` 只给了字节数，没有证明它与 `index.html` 同源；那属于 A 系列别的臂，本文不做交叉验证。
4. A25 读的是旁挂载荷，我引用的是它在 `check_evidence.py` 里的落点，没有逐条复算它 917 轮比对了哪些字段。
5. `live-cycles-static.html` "从不出厂"是就 `benchmarks/results/` 而言；手工带 `--static` 跑一次就会落地，但它不在 `--check` 集合里，落地后也没人比对。

### 7.89 `pytest.json` 的 `passed` 有 514 个不同取值，只有 159 份写了 `suite_size`

`benchmarks/results/gates/` 下 865 份 `pytest.json`，同一个文件名承载过四种互不兼容的写法：

| 维度 | 实测 |
| --- | --- |
| 键集大小 | 2 到 16 个键，共 15 种；最常见的 9 键 386 份，5 键 219 份 |
| `passed` 取值类型 | 整数 858 份，布尔 6 份，null 1 份 |
| 整数取值个数 | 514 个不同值，最小 0，最大 4490 |
| 出现最多的值 | 4490 有 101 份，4489 有 81 份，1295 有 60 份，1275 有 12 份 |
| `suite_size` 字段 | 只有 159 份写；写了就一定等于 `passed`（不符者 0 份） |
| `failed` 字段 | 29 份没有这个键；有该键且大于 0 的 23 份 |

四种写法各有出处。`scripts/ci_local.sh:41` 在跳过测试时写 `{"passed": null, "skipped": true}`，`:44` 绿时写 `{"passed": true}`，`:46` 红时写 `{"passed": false}` —— 布尔不是计数。而绝大多数归档件是计数形状 `{"passed": N, "failed": M, "raw": ...}`，所以 `passed` 在同一个文件里既是"结论"又是"通过数"。`scripts/record_ledger.py:157-190` 把这件事写成口径：布尔 true 只表示"跑过且绿"，`{"passed": 0}` 因为没有 `failed` 而算未知形状，`{"passed": 0, "failed": 0}` 算"什么都没测"。它读的不是命令行参数，而是比较文件旁边的同名件（`:357` 用 `comparison` 的父目录拼路径）。

`passed` 还是两个不同命名空间里的词：`scripts/run_gate.py:648` 的 `"passed": False` 是**门禁判决**（比较是否达标），跟 pytest 的通过数毫无关系；同名不同义。

514 个不同值不是抖动，测试集本身在长：4490 最早出现在 `000007`，4489 最早出现在 `000849`，此后两者长期并存——这也正是 A119 那条 WARN 的来处：README 写 4489，而当前 `pytest --collect-only` 收 4490。两个数都真实，只是取自不同时刻。

三个更值得看的异常。其一，`failed` 大于 0 的 23 份里有 12 份是同一个形状：`passed` 1275、`failed` 20，落在 `065005` 到 `085003` 之间，同一组 20 个失败被反复归档，说明那段时间存在一个稳定复现、又没被当成红灯的失败集。其二，`failed` 为 1 的 8 份（`031012`、`104950`、`105920`、`110939`、`112435`、`113341`、`114408`、`124848`）里，后七份连 `raw` 都没有，只剩两个数字。其三，`passed` 为 0 的两份（`181004`、`183701`）意味着"零个测试通过"，`scripts/record_ledger.py:190` 专门要求绿的形状还得至少有一个通过的测试，否则不算绿。

这条口径抓不到什么：

1. 我按整数计数，没验证这些值是不是同一台机器、同一组 `-q` 参数跑出来的；计数可比不代表性同一。
2. 865 份是"存在的文件数"，不是"跑过测试的轮次"，缺文件的轮次不在这张表里，A7 那条臂才管缺席。
3. 15 种键集我只数了大小，没逐种列出差异；"9 键"与"5 键"是两个具体形状（前者含 `baseline`/`command`/`errors`/`new_tests`/`skipped`，后者含 `artifact`/`suite_size`），中间的 13 种没有归类。
4. `suite_size` 等于 `passed` 只能说明写入者抄了同一个数，证明不了它真的采集过测试总数。
5. 12 份 `failed` 20 的归档件是否对应同一次失败，我只看了 `passed` 与 `failed` 两个数相同，没比对 `raw` 里的时间与用例名。
6. 4490 与 4489 谁"对"，取决于 `pytest --collect-only` 跑在哪个 commit 上，本文不做判定。

### 7.90 534 份提案裁决书：313 份没写 `approved`，426 份没有 `record`，`approved` 有两种时代的形状

`benchmarks/results/gates/*/proposals_decision.json` 共 534 份，全部可解析、全部是对象。但"裁决书"这三个字之下的字段很不统一：

| 维度 | 实测 |
| --- | --- |
| 文件数 | 534 |
| `approved` 是对象 | 221 |
| `approved` 缺席 | 313 |
| 带 `record` 字段 | 108 |
| 键数 20 的 | 309 |
| 键数 12 的 | 207 |

`approved` 缺席不是错误：`scripts/prelease_publish.py:435` 写的是 `(decision.get("approved") or {}).get("id")`，缺键时退化成空对象、返回 None、直接跳过对照。313 份里多数是早年只归档了投票与门槛、没有指定"批的是哪条提案"的轮次。

221 份写了 `approved` 的，分两个时代。老形状 102 份是 `id`/`kind`/`landed`/`single_variable`/`tl_approval`/`why` 六键，另有 6 份多一个 `archive`、3 份多 `known_limits`、1 份多 `scope_decision`、1 份把 `landed` 换成 `proposed_by`；`landed` 是嵌套的落盘清单，`scripts/check_evidence.py:2245` 就是顺着 `approved.landed.files` 去核对文件集。新形状 108 份刚好是 `cycle`/`id`/`note` 三键，并且**只有**这 108 份带 `record` —— `record` 指向 `.orchestrator/proposals/<run>/proposals.json`，即提案原件；两者同时出现不是巧合，是同一套新写法一起引进来的。

对加载器来说，两种时代都读得动，但有一种形状会让它崩：`approved` 若是**字符串**而不是对象，`:435` 的 `.get` 会抛 `AttributeError: 'str' object has no attribute 'get'`。归档里现在没有这种形状（0 份），但它是这条路径唯一没做类型防御的地方——缺席被 `or {}` 兜住，字符串不兜。这正是 082002-r2 那轮发布失败的原因：把 `approved` 写成裸 slug 就炸在发布最后一步，改成 `{cycle,id,note}` 才过。

A18 是这条链上的门禁臂：`:2064` 逐轮重读 `gates/<run>/proposals_decision.json`，`:2128` 的 docstring 说它要求"TL 的裁决记录必须描述它批准的那份产物"，`:2235` 的 `A18-gate-approval-drift` 在对不上时开火。但 `:2072` 明确写着，文件不存在时这条臂直接放行（早年目录先于该文件存在）。所以 313 份缺席的裁决书不受 A18 约束，A18 真正覆盖的是那 221 份里有 `landed` 的部分。

这条口径抓不到什么：

1. 我只按 `approved` 与 `record` 两个字段分类，没证明缺席的那些轮次当时确实没有 TL 批准，可能批在了别处（比如 `.orchestrator/tl`）。
2. 键数 20 与 12 是"最常见"的两个值，不是全部；其余大小的分布没有列出。
3. "两种时代"是按键集推的，没有按提交时间验证先后；也可能两种写法长期并存。
4. `approved` 是字符串会崩，是我按代码路径判断的，归档里 0 例，没有可复现的现场。
5. 313 份缺席里有多少对应"本来就没有提案"（纯 perf 轮），我没去比对 `benchmarks/ledger/*.json` 的 `proposal_id`。

### 7.91 122 份精度归档件全是 12/12：这道门禁在归档里从没红过

`benchmarks/results/gates/*/accuracy.json` 共 122 份，逐项清点下来没有一份是失败的：

| 字段 | 实测 |
| --- | --- |
| `exact` / `total` | 122 份全部是 12 / 12 |
| `passed` | 122 份全部 true |
| `token_agreement` | 122 份全部 1.0 |
| `invalid_token_ids` | 122 份全部是空列表（0 个非法 token id） |
| `mode` | 122 份全部 `exact` |
| `kind` | 122 份全部 `accuracy` |
| `golden_sha256` | 122 份同一个前缀 `654aaf2a` |
| `duration_s` | 122 份都有，最短 `10.474280007183552`，最长 `31.94642959535122` |
| `git_dirty` | 61 份 false，61 份 true |

也就是说：精度这道门禁在这份归档里只留下过成功记录。12 个用例、全部逐 token 一致、零个非法 id、同一个 golden 指纹——四个维度同时满格，122 次。

`mode` 全为 `exact` 是值得单独提的：`benchmarks/check_accuracy.py` 支持 `--allow-approx` 的宽松口径（`--min-token-agreement` 与 `--min-exact` 只在那个开关下生效），但归档里没有任何一份是宽松模式跑出来的，所以"12/12"这个数没有掺过近似判定。

`git_dirty` 恰好一半一半，是这批文件里唯一有分裂的字段。合入前的临时合并（在本地工作的树上跑）会把工作区标脏，所以 61 份 true 不代表"在脏树上测的不可信"，而是"这 61 次跑在一个带未提交改动的检出上"。它同时也是这批归档件的局限：真正干净的对照只有那 61 份 false。

键集只有两种。常见的那套 18 键（`cases`/`duration_s`/`exact`/`git_branch`/`git_commit`/`git_dirty`/`golden_sha256`/`invalid_token_ids`/`kind`/`mode`/`model`/`model_sha256`/`passed`/`repo`/`schema_version`/`started_at`/`token_agreement`/`total`）覆盖 121 份；唯一例外是 `073351`，它换成 `arms`/`batched`/`batched_passed`/`sequential_passed` 这一组字段，是一次批量与逐条对照的实验，不是常规精度轮。

这条口径抓不到什么：

1. "没红过"只说归档里没红过。精度失败若发生在没烧门禁的轮次，根本不会写出这个文件，所以零失败不能推成"精度从未退化"。
2. 122 份只覆盖 880 个 gate 目录中的一小部分：多数轮次是文档与归档轮，压根没跑精度。
3. `golden_sha256` 只是前缀相同，我没逐字比对完整哈希，也没验证它等于 `benchmarks/golden/golden.json` 当前的值（那是 A50 一类臂的事）。
4. `duration_s` 的最短最长只说明这批跑动在 10 秒到 32 秒之间，不含机器负载信息，不能当性能指标用。
5. `git_dirty` 是真的布尔还是写入者默认值，我没有对着 git 时间线复核这 61 次检出当时是否真有未提交改动。
6. 12 个用例具体是哪些、覆盖哪些形状，属于 `cases` 的内容，本文只数了总数没展开。

### 7.92 242 个臂编号挂了 270 种失败名：编号不是不变量

`scripts/check_evidence.py` 的每条结论都写成 `"<A编号>-<slug>"`，编号像是"一条不变量一个号"。实际清点下来不是：

| 维度 | 实测 |
| --- | --- |
| 出现过的编号 | 242 个 |
| 出现过的 slug | 270 个 |
| 一个号带多种 slug 的编号 | 11 个 |
| 号段里从没出现过的数字 | 72 个，集中在 5、14、56 到 123、193、224 |

一个号带多种失败名最极端的是 `A13`：同一个编号下挂着 14 种 slug（`bundle-drift`、`bundle-incomplete`、`bundle-layout`、`bundle-unreadable`、`csv-drift`、`dashboard-drift`、`dashboard-unreadable`、`ledger-bytes`、`payload-drift`、`readme-drift`、`readme-unreadable`、`trend-drift`、`trend-unreadable`、`unscanned`）。也就是"A13"并不是"版本包没漂"这一条判断，而是"版本包相关的所有比对"，读者只记住 A13 并不能知道是哪一个文件出了问题。其余多 slug 的号：`A11` 四种（`envelope-malformed`、`envelope-missing`、`index-not-reproduced`、`unverifiable`），`A10` 与 `A16` 各三种，`A12`、`A15`、`A17`、`A36`、`A48`、`A54` 各两种。

这条口径正是 A273 那条 WARN 的一般化。A273 抓到的是 `check_ledger_accuracy` 声明 A16 却报在 A17 名下（`scripts/check_evidence.py:1958`），理由是"一个号同时代表两件事之后，顺着 finding 去查文档会查到描述另一件事的臂"。上表说明这种拥挤不是孤例，而是编号体系的常态：270 条 slug 挤在 242 个号里。

72 个空洞同样值得记一笔。`0` 到 `313` 这 314 个位置里，有 72 个从没被任何 `add()` 用过：单独一个 5、单独一个 14、连续一段 56 到 123、以及 193 与 224。连号段说明那不是"留着扩展"，更像是一次性回收：一整段编号在某次重构里被弃用，后续新臂从 124 之后继续往上排。

这条口径抓不到什么：

1. 我只抓了字面量形状 `"<编号>-<slug>"` 的调用；用变量拼出来的臂 id 抓不到，所以 242 与 270 是下界。
2. 同一个 slug 可能在多个编号下出现，我没有去查；"270 种失败名"是去重后的 slug 数，不是"270 条不变量"。
3. 72 个空洞里是否有些编号写在文档中但从未在代码里触发，我没比对 `docs/` 里的臂清单。
4. 编号与严重级别（ERROR/WARN）是多对多的，我没有统计同一个编号是否会既报 ERROR 又报 WARN。
5. 这段统计随代码增长会漂：每加一条臂，242 与 270 都会变，只有"一个号挂多个 slug"这个结构性问题不会自己消失。
6. 我用的正则是宽松版（不要求 `add(rep, ...` 前缀），所以比严格匹配多认出两个 slug，说明连"一条结论一次 add"这个前提本身也有例外。

### 7.93 30 份 `gate.json` 里有 2 份写着 `passed`：一个今天已经不存在的决策词

886 个 gate 目录里，`no_gate.json` 有 809 份、`comparison.json` 69 份，而 `gate.json` 只有 30 份。这 30 份是另一代记录格式，逐份读下来：

| 维度 | 实测 |
| --- | --- |
| 文件数 | 30 |
| `decision` 取值 | `rejected` 28 份，`passed` 2 份 |
| 键数 | 24 到 36 个，最常见 27 与 26 个 |
| `perf_index` | 30 份都有，最低 `0.9738011237857664`，最高 `1.1659242746272722` |

两个 `passed` 是 `082254` 与 `091641`，`perf_index` 分别是 `1.047965204985951` 与 `1.1659242746272722`，`passed` 都是 true。这两个 id 正好是 v009 与 v010 两个版本快照的来处——也就是说，当年"过门禁"这件事在记录里写成 `decision: passed`，与今天的词表不一致。

今天的词表里没有 `passed` 这个决策：`docs/SCHEDULED_CYCLE_PROMPT.md:30` 只列 `accepted|rejected|timeout`，`scripts/record_ledger.py:326` 的 `choices` 有 5 个但仍不含 `passed`，`passed` 只作为**布尔字段**（门禁是否达标）出现，从不是决策值。所以老 `gate.json` 把"结论"写进了 `decision`，新格式把"结论"写进 `passed`、把"记账"写进 `decision`——同一对词，语义对调了。

`gate.json` 在代码里仍有位置，但只是"替代品"身份：`scripts/check_evidence.py:201` 把 `no_gate.json` 与 `gate.json` 当二选一，两者都没有时报"gate dir has neither"；`:2133` 的 A18 说明里，门禁产物写成"`no_gate.json` 或 `gate.json`"；`:2247`、`:2281` 在校对 `changed_files` 时把 `comparison.json` 与 `gate.json` 一起当候选。没有一处把 `gate.json` 当主格式。

30 份也解释了它为什么停用：`rejected` 的 28 份里有大量 `perf_index` 低于 1 的负结果（最低 `0.9738011237857664`），这些轮次后来改用 `no_gate.json` 记录——那个格式只记"没烧门禁"，不假装有一个统一的门禁判决。

这条口径抓不到什么：

1. 30 份是"文件还在"的数量，早年被删或从未落盘的门禁产物不在其中，所以不能说"只有 30 轮烧过门禁"。
2. `decision` 只统计了两个值，我没有核对是否存在第三、第四种写法（键数从 24 到 36，字段集合本身就不统一）。
3. `passed` 与 v009/v010 的对应是我按 run id 对上的，没有去读这两份 `gate.json` 里的 `candidate_sha` 与版本 manifest 的 sha 是否一致。
4. `perf_index` 的最值只说明这 30 份记录的范围，不能当历史最好/最差成绩——未记录进 `gate.json` 的轮次不在样本内。
5. `gate.json` 由哪一代脚本写出，我没有从 git 历史里定位；这里只根据字段形状判断它是旧格式。
6. 我数了键的个数，没有逐份列出哪些键是这 30 份独有、哪些已被 `no_gate.json` 吸收。

### 7.94 `docs/` 的引用图：39 份文档 104 条边，5 份没人指向、11 份不指向别人

`docs/` 下 39 份 Markdown，共 8782 行。把它们互相的 `xxx.md` 引用连起来看，只有 104 条边，形状相当偏：

| 维度 | 实测 |
| --- | --- |
| 文档数 | 39 |
| 互相引用边数 | 104 |
| 被引次数为 0 | 5 份 |
| 被引 1 次 | 11 份 |
| 被引 2 次 | 10 份 |
| 被引最多 | `PROPOSAL_GATE_CALIBRATION.md`，12 次 |
| 随后 | `RELEASE_STANDARD.md` 9 次，`CLOSED_DOORS.md` 与 `PROPOSAL_CV_DECOMPOSITION.md` 各 7 次，`CYCLE_RUNBOOK.md` 6 次 |
| 一份都不引用的 | 11 份，全部是 `ANALYSIS_*` |

`ANALYSIS_*` 有 23 份，占 39 份的多半，但它们几乎只被读、不互相指。11 份"零出边"的文档全部属于这一族，说明这些分析是一次性快照：写的时候从数据出发，写完之后没有下游文档接过它们的编号。

5 份"零入边"的文档是 `ANALYSIS_JUDGE_REPLAY.md`（58 行）、`ANALYSIS_OPTION_REPLAY.md`（113 行）、`ANALYSIS_REDRAW_COST.md`（74 行）、`ANALYSIS_STEP_PROFILE_2026.md`（81 行）、`FINDING_THREAD_REACHABILITY.md`（306 行），合计 632 行。没有任何 `docs/` 内的文档引用它们，也没有别处按文件名指向它们——它们只能靠人主动打开，或者靠检索命中。

被引最多的 `PROPOSAL_GATE_CALIBRATION.md`（12 次）不是标准也不是手册，而是一份提案：门禁 bar 与 CV 规则的标定材料。`RELEASE_STANDARD.md` 与 `CYCLE_RUNBOOK.md` 反而分别只有 9 次和 6 次入边——规范文档不是引用图的中心，提案文档是。

这条口径抓不到什么：

1. 只统计了 `docs/` 内部的引用，来自代码、`README`、`.github/` 或台账散文里的 `docs/xxx.md` 没算，所以"零入边"不等于"没人读"。
2. 边是"文件里出现过这个文件名"，一次出现与十次出现都算 1 条，没有权重。
3. 引用是否指向真实存在的章节、是否过期（提到已删除的段落）不在检查范围，那是 A 系列别的臂的事。
4. 5 份零入边文档里，`FINDING_THREAD_REACHABILITY.md` 有 306 行，明显不是边角料；我没读内容，不能断言它们过时。
5. 39 份与 8782 行是当前快照，本轮正在往 `CYCLE_RUNBOOK.md` 里追加内容，行数随后就会变。
6. 我按文件名匹配，同一份文档若被写作 `./docs/X.md` 或绝对路径会被正则吃到，但若写成不带 `.md` 的裸名就漏掉了。

### 7.95 `figs/` 五个文件的 mtime 有三种含义：两张每次发布都被重写，三张从 base 提交起一个字都没再动过

`benchmarks/results/figs/` 里只有 5 个文件，96 KB。它们是本仓库唯一"手写 SVG 图画"类产物，
也是唯一一批既有文档嵌入、又有专门检查臂（A90 / A257 / A258 / A259）盯着、却没有任何人问过
"这张图的数字是什么时候的"的产物。下面这份表把三件事分开列：字节数、文件 mtime、以及 git 里
**内容真正变过**的提交数。

| 文件 | 字节 | 本工作副本 mtime | 改过内容的提交数 | 首次提交 | 最后一次内容变更 |
| --- | --- | --- | --- | --- | --- |
| `perf_trend.svg` | 57585 | `2026-12-08T10:50:22` | 875 | `581301f9` `2026-11-30T00:55:53` | `6be0d9e7` `2026-12-08T10:50:23` |
| `perf_abs.svg` | 24466 | `2026-12-08T10:50:22` | 90 | `581301f9` `2026-11-30T00:55:53` | `07474937` `2026-12-03T13:07:42` |
| `s1_threads.svg` | 2259 | `2026-12-01T09:02:08` | 1 | `9e4a2627` `2026-11-29T22:40:15` | 同左（从未变过） |
| `s2_batch.svg` | 2527 | `2026-12-01T09:02:08` | 1 | `9e4a2627` `2026-11-29T22:40:15` | 同左（从未变过） |
| `s3_prompt.svg` | 1797 | `2026-12-01T09:02:08` | 1 | `9e4a2627` `2026-11-29T22:40:15` | 同左（从未变过） |

**1）只有 2 张在图发布链上，另外 3 张没有调用者。** `scripts/prelease_publish.py:108-109` 写死了
`FIG_DIR = RESULTS / "figs"` 与 `FIG_FILES = ("perf_trend.svg", "perf_abs.svg")`——每轮 `--run-id`
都会重画这两张。另外三张的唯一生成点是 `benchmarks/make_report.py` 里的 `save()` 调用：
`:1046`（`s1_threads.svg`）、`:1053`（`s2_batch.svg`）、`:1067`（`s3_prompt.svg`），而 `make_report.py`
**只能手动跑**：`README.md:317`、`benchmarks/BENCHMARK.md:271`、`docs/RELEASE_STANDARD.md:419`、
`benchmarks/results/RESULTS.md:25` 四处都是让人自己敲 `python benchmarks/make_report.py`。
`scripts/` 下没有任何脚本调用它，`cycle_guard.py` / `record_ledger.py` / `prelease_publish.py` /
`gate_registry.py` 的产物清单里也都没有它。所以三张扫描图的全部 git 历史就是 `9e4a2627` 那一个
base 提交。

**2）mtime 是本工作副本的"最后一次写盘"，不是"数字的测量时刻"。** 三张 s 图的 mtime 是**同一秒**
`2026-12-01T09:02:08`（`ls -l` 逐字节相同），那是有人在这个目录里 checkout 过的时刻；两张 perf 图的
mtime 也是同一秒 `2026-12-08T10:50:22`，那是上一轮 `105004` 跑 `prelease_publish.py` 的时刻。于是
"`perf_abs.svg` 是今天 10:50 生成的"这句话在文件系统上为真，在内容上为假：它的最后一次内容变化
停在 `2026-12-03T13:07:42`（`07474937`）。

**3）同一秒重写 785 次，git 一次都没记。** 875 这个数不是发布次数，而是 `perf_trend.svg` **内容变过**
的提交数；`perf_abs.svg` 只有 90 次，且最后一次在 12-03。也就是说从 12-03 之后到今天的每一轮发布，
`prelease_publish.py` 都把 `perf_abs.svg` 从 `FIG_FILES` 里重画了一遍、写了新 mtime，而字节与上一个
版本完全相同，`git add -A` 什么都没留下。反过来，`perf_trend.svg` 几乎每轮都变——因为它画的是逐轮
的 perf_index 序列，而 `perf_abs.svg` 画的是 11 个 accepted 版本的绝对值，只有 accepted 时才可能动。
**"这张图刷新了"这件事在归档里既看不见（git 无提交），也不能反着读（mtime 天天变）。**

**4）五个文件都有读者，但没有一个读者问"新旧"。** `scripts/check_evidence.py:9339` 的
`A90_FIGURES = ('s1_threads', 's2_batch', 's3_prompt')` 只管这三张在不在、有没有混进 matplotlib 头
（判据在 `:9499`），以及图上的数字能不能在 `benchmarks/BENCHMARK.md` 里找到对应文字；A257（`check_sweep_figure_geometry`，
`:21821`）读三张 s 图的 `<circle>` 与 `<polyline>` 顶点是否重合；A258（`check_sweep_figure_geometry`
旁边的 `:21732` 那条）只读 s 图的刻度，A260（`check_figure_x_scale`，`:21574`）与 A261
（`check_figure_canvas_bounds`，`:21468`）在含 `perf_abs`/`perf_trend` 的页面上重读刻度与画框，
A259（`check_figure_legend_binding`，`:21663`）重读图例配色。`:21501`、`:21607`、`:21698` 三处循环都把五个名字并列，所以目录里没有"没人管的
图"。整套检查是**内容一致性**检查：只要图和它引用的那份文档（或那份 summary 行）互相对得上，
冻结五天也不会红。

**5）三张 s 图仍然和 `benchmarks/results/summary.csv` 对得上，但那份 CSV 也只有一次提交。**
`s1_threads.svg` 的三个顶点横坐标对应 `threads` 8 / 16 / 32，与 `summary.csv` 的 S1 行一致（20 行数据，
1 个提交 `9e4a2627`）；`s2_batch.svg` 的批大小序列 1 / 2 / 4 / 8 / 16 与 S2 行一致；`s3_prompt.svg` 的
128 / 512 / 2048 与 S3 行一致。所以"图旧"不等于"图错"——它们和同一批 base 数据是自洽的，只是
那份数据本身五天没动过。

**这条口径抓不到什么。**

1. mtime 表描述的是**本工作副本**。换一台机器 `git clone` 下来，五个文件会是同一个 checkout 时刻，
   上表右列全废；要跨副本比较只能用 `git log`。
2. "改过内容的提交数"依赖 SVG 序列化的确定性。如果哪天 `line_chart` 开始往文件里写生成时间戳或
   浮点尾数变一位，875 就会立刻虚高——我核对过今天这两张图的正文里没有日期字符串（
   `perf_trend.svg` 的 `<text>` 只有 1 个，是全轴标题），但这只是今天。
3. 90 与 875 的差我只归因到"绝对值 vs 逐轮序列"，没有逐提交去证明那 785 次重写到底是不是
   发布链写的；理论上人工重跑 `make_report.py` 也会留下 mtime 而不留提交。
4. 三张 s 图"没有调用者"是我按 `scripts/*.py` 与 `docs/*.md` 的静态引用查的。一个运维者手动跑
   `make_report.py` 不会在归档里留任何痕迹，所以"只有 1 个提交"不能证明没人跑过，只能证明
   **归档里没有证据**。
5. 我没有判断陈旧图是否真的误导了人。`benchmarks/results/RESULTS.md` 仍然把三张图嵌进报告正文，
   嵌入点是 `make_report.py` 的 `:716`、`:729`、`:741` 三行 `add()`，读者看到的是 11-29 的扫描；
   但"读者被误导"不是我这条口径能测的东西。
6. 96 KB 的图不占空间，也不进门禁的字节核对（A13 的 `BUNDLE_FILES` 只覆盖 `versions/vNNN/`），
   所以没有任何机制会因为它陈旧而失败——这条口径的正确用法是把它当**提示**，不是当红线。

### 7.96 两条 workflow 共 198 行：`scripts/` 里 9 个治理脚本在 CI 里出现 0 次，而"绝不碰 main"由一行 `permissions` 兜着

`.github/workflows/` 下只有两个文件：`ci.yml` 136 行、`perf-gate.yml` 62 行。本手册前 95 节一次
没提过它们（唯一沾边的是 §7.94 的免责句，那里说"来自 `.github/` 的引用没算"）。文档不是完全
不提：`README.md:288-292` 介绍了 `ci.yml` 的两个 job，`docs/RELEASE_STANDARD.md:55` 写了它的触发
时机、`:75` 提了 `perf-gate.yml`。但"这两条流水线里到底跑了什么命令、与今天的轮次契约差在哪"
没有任何一节数过。

**1）`perf-gate.yml` 是唯一会产出真实数字的地方，而它只 dispatch。** `:5-15` 只有
`workflow_dispatch`（连 `push` 都没有），两个输入都带默认值：`rounds` 默认 `"2"`、`min_perf_index`
默认 `"1.03"`。`:28` 要求 runner 带 `[self-hosted, mini-vllm-perf]` 两个 label，`:29` 超时 45 分钟。
`:39` 硬写了一条本机绝对路径存在性断言：
`test -f /data/home/lucasbai/models/Qwen3-0.6B/model.safetensors`，`:51` 又把同一个路径传给
`run_gate.py --model`。也就是说这台机器的目录布局是被提交进仓库的——换一台 runner 就算 label 对
得上，第一步 `Environment` 也会红。

**2）`rounds` 默认 2 与契约的 4 是同一个坑，但只有一个臂看着它。** `perf-gate.yml:52` 是
`--reps 1 --rounds "${{ inputs.rounds }}"`，输入留空就是 2 轮；而 `scripts/run_gate.py` 这一侧的
默认值是 4 轮。负责比对这一处的是 `A115`（常量 `A115_WF` 在
`scripts/check_evidence.py:10730`），它在今天的 395 条基线 WARN 里
（`A115-workflow-gate-setting`），也就是说**这个偏差是被记录下来的常态**，不是新发现。
反倒是 `--accuracy`（`perf-gate.yml:54`）和 `--min-perf-index`（`:53`）都对得上契约。

**3）治理链在 CI 里几乎不存在。** `scripts/` 下 10 个 `.py`，两条 workflow 里出现过名字的只有
`run_gate.py` 一个（`perf-gate.yml:48`，1 次）。其余 9 个——`check_evidence.py`、`record_ledger.py`、
`prelease_publish.py`、`check_release_state.py`、`cycle_guard.py`、`gate_registry.py`、
`version_snapshot.py`、`ledger_integrity.py`、`__init__.py`——在 136 + 62 行里出现 **0 次**。
所以 CI 绿了不证明归档自洽：台账行、`no_gate.json`、看板字节、`WARNINGS: 395` 全部在 CI 视野之外，
它们只在我这样的本地轮次里被检查。

**4）"绝不碰 main"在 workflow 层面是权限声明的结果，不是人自觉。** `ci.yml:15-16` 与
`perf-gate.yml:17-18` 都是：

```yaml
permissions:
  contents: read
```

两条流水线因此结构上无法 push 任何东西（`actions/upload-artifact` 不算）。要它们改归档，必须先改
这一行——这是仓库里唯一一处用权限而不是用纪律实现的红线。

**5）`ci.yml` 的三个 python 版本里没有本机那一个的对照。** `:37` 的矩阵是 `3.10` / `3.11` / `3.12`
（`:36` 的注释说"覆盖下界、本机版本、上界"，因为 `pyproject.toml:10` 声明 `requires-python = ">=3.10"`），
三个都跑 `pytest -v --durations=10`（`:65`）；`harness` job 固定 `3.11`（`:80`）。两处 pytest 调用
都不校验用例数——`pytest -q`（`perf-gate.yml:44`）与 `-v --durations=10`（`ci.yml:65`）都只看退出码，
而当前套件是 4490 个用例。唯一关心"数字对不对"的地方是 `A119`，它比的是 `README.md` 的 4489 与
实收集 4490（也在 395 条基线里），与 CI 无关。

**6）补 §7.95 一处说错的话：`make_report.py` 并非只能手动跑。** `ci.yml:108` 的
`python benchmarks/make_report.py --results /tmp/bench` 就是它的调用者，`:112-115` 紧接着断言
`figs/s1_threads.svg`、`figs/s2_batch.svg`、`figs/s3_prompt.svg` 三个文件非空。§7.95 里我写"`scripts/`
下没有任何脚本调用它"，这句话对 `scripts/` 成立、对整棵树不成立：**"生成器还活着"这件事有 CI
证明，"归档里那三份拷贝变没变"没人证明**——因为 CI 把产物写进 `/tmp/bench`，与
`benchmarks/results/figs/` 完全无关。这一节因此也把 §7.95 的结论从"没人跑"收紧成"跑了但没往归档写"。
顺带一句：`:126` 还断言报告里必须出现"结论摘要"、"硬件探针"、"瓶颈定位"三个小标题，
`:116-124` 用内联 python 断言每行 `status` 以 `ok` 开头且 `out_tok_s > 0`——这是全套里唯一
端到端跑 CLI 的地方。

**这条口径抓不到什么。**

1. 我只读了 yml 的静态文本，没有看任何一次真实的 Actions 运行记录（本机不进 GitHub，日志不在
   仓库里）。`perf-gate` 到底有没有被 dispatch 过、`rounds` 填的是几，归档里没有证据。
2. `A115` 是这条链上唯一的自动检查，而且只认 `perf-gate.yml` 一处正则
   （`check_evidence.py:10733` 的 `A115_CALL`）。`ci.yml` 的 `run:` 段落里若要塞一条 `run_gate.py`，
   没有任何臂会读它。
3. "治理脚本在 CI 里出现 0 次"是手段的缺席，不是目的的缺席。有人完全可以在 CI 之外每天跑一遍
   `check_evidence.py`；本节只能证明**归档里没有这条流水线的痕迹**。
4. `permissions: contents: read` 只约束 workflow 自己。人在本地仍然可以直接 push 到 `main`——
   这条红线对交互式操作没有约束力（本仓库对 `main` 的真实保护在 `cycle_guard.py` 的分支命名与
   `record_ledger.py` 的 `main_touched` 字段上，见 §7.21/§7.46）。
5. 三个 python 版本的矩阵说明"支持 3.10 到 3.12"，但不证明 3.10 与 3.12 上跑出来的数字与 3.11
   一致——`harness` job 只在 3.11 上跑真实入口，跨版本的数值差异没有对照。
6. 我没有评估 `harness` job 的价值。它造 tiny 模型、跑 S0-S3、断言 `status=ok`，能抓住"入口坏了"，
   但抓不住"数字变了"——`out_tok_s > 0` 这个下界，对一次 10 倍的性能回退完全无感。

### 7.97 体积账：已跟踪 29236990 字节，`.git` 132320143 字节，工作树里还有 15246725 字节字节码

一条提交链跑到第 900 多轮之后，"仓库有多大、大在哪"是没人问过的问题。下面三张表都是对当前
`prerelease` 工作副本的直接测量（`git ls-tree -r -l HEAD`、`du -sb`、`git log --oneline -- <path>`），
不是估计。

**1）已跟踪内容与历史各占一头。** `HEAD` 上一共 4612 个文件、29236990 字节（约 28 MB）；
`.git` 目录 132320143 字节（约 126 MB）。也就是说**历史是工作内容的四倍多**，而这个倍数不是靠
删代码得来的——它来自下面第 2 条。

**2）最大的十份已跟踪文件，一半是生成的看板。**

| 字节 | 路径 |
| --- | --- |
| 2326505 | `benchmarks/results/dashboard/index.html` |
| 1473785 | `scripts/check_evidence.py` |
| 891611 | `benchmarks/results/versions/v011/dashboard.html` |
| 778172 | `benchmarks/results/dashboard/live-cycles-data.js` |
| 633827 | `benchmarks/results/versions/v010/dashboard.html` |
| 624329 | `benchmarks/results/versions/v009/dashboard.html` |
| 521697 | `benchmarks/results/PERF_TREND.md` |
| 507258 | `benchmarks/results/gates/090007/branch_inventory.json` |
| 308879 | `docs/CYCLE_RUNBOOK.md` |
| 268304 | `benchmarks/results/gate_registry.json` |

十份里 6 份是产物（三份 `dashboard.html` 是 accepted 版本快照里的整页拷贝），唯一的源码是
`scripts/check_evidence.py`——**1473785 字节，比 39 份 `docs/*.md` 合计的 683892 字节还大一倍多**。
检查脚本比它守护的文档重，这是本仓库的一个稳定特征，不是某一轮的偶然。

**3）最贵的不是大小，是提交次数。** 这几份产物几乎每轮都被整份重写、整份提交：

| 路径 | 改过它的提交数 |
| --- | --- |
| `benchmarks/results/dashboard/index.html` | 1218 |
| `benchmarks/results/dashboard/dashboard.json` | 1218 |
| `benchmarks/results/dashboard/live-cycles-data.js` | 1158 |
| `benchmarks/results/PERF_TREND.md` | 929 |
| `docs/CYCLE_RUNBOOK.md` | 121 |

每轮发布只加一行台账，但 `prelease_publish.py` 会把整页看板重建一次，于是 2326505 字节的
`index.html` 被"改"了 1218 次。同一个目录里的 `dashboard.json`（按下表第 2 条那份 238458 字节的
数据文件）也是 1218 次——**一份数据在三个格式里各被提交了上千遍**（§7.88 数过它们的字节，
这一节数的是它们的提交次数）。`docs/CYCLE_RUNBOOK.md` 只有 121 次，因为人手写一节远比脚本重建
一页慢。

**4）工作树里另有一份 15246725 字节的字节码，谁都没跟踪。** `find . -name "*.pyc"` 得到 596 个
文件、15246725 字节，分布是 `tests/` 509 个 11892483 字节、`scripts/` 11 个 2331926 字节、
`mini_vllm/` 63 个 597114 字节、`benchmarks/` 11 个 415100 字节。`tests/` 的字节码是它 2247426
字节源码的五倍；`scripts/` 的字节码比它 1661271 字节源码还多。`.gitignore` 里 `__pycache__/` 与
`*.py[cod]` 两条规则（第 1、2 行）把两种形态都覆盖了，所以 `git ls-files -ci --exclude-standard`
输出为空、`git status --porcelain` 干净——**这份体积对版本库完全透明，只对磁盘和备份有意义**。

**5）一个反直觉的对照：`benchmarks/results/` 磁盘 21504942 字节、已跟踪 21473207 字节。**
两者几乎相等（差 31735 字节，是目录项与 `raw/` 下的零碎），也就是说这个占全仓库四分之三的
归档目录**没有任何未跟踪残留**：每一轮写进去的东西都被提交了。反倒是 `tests/` 磁盘 14139909
字节、已跟踪 2247426 字节，差值几乎全是上面那 11892483 字节字节码。

**这条口径抓不到什么。**

1. `.git` 的 132 MB 不是"提交次数乘文件大小"。git 对文本做 delta + zlib 压缩，1218 次提交的
   `index.html` 未必存了 1218 份；我没有跑 `git count-objects -v` 或 `git verify-pack` 去拆
   这 126 MB 里多少是新内容、多少是打包元数据。所以第 3 条只解释"为什么会有这么多历史"，
   不解释"为什么正好是 132 MB"。
2. `du -sb` 数的是磁盘字节（目录项、块对齐都算在内），`git ls-tree` 数的是 blob 字节。两者相差
   31735 字节那一条我用"目录项"解释，但没有逐文件核对。
3. 596 个 `.pyc` 是这一台机器、这一刻的状态。换一台机器、换一个 python 版本（本机 3.11），
   文件名里带版本号的字节码会重生成，总数与字节数都会变。
4. 第 2 条表里"十份最大"是按已跟踪文件排的。`benchmarks/results/dashboard/live.html` 这类
   49 KB 级的文件、以及 `.orchestrator/`（§7.78，被忽略所以不在 `ls-tree` 里）都不参与排序。
5. 我只算了字节，没算"值不值"。`check_evidence.py` 的 1473785 字节里有多少是文档字符串、
   多少是可执行逻辑，我没有拆；"检查脚本比文档大"是个观感，不是可判定的缺陷。
6. 没有任何门禁检查体积。A13 只对 `versions/vNNN/` 的固定清单做字节核对
   （`check_evidence.py:143` 的 `A13_BUNDLE_FILES`），本节的六个数字全部落在它的视野之外——
   这也正是它们能一直长下去的原因。

### 7.98 改 `RESULTS` 不会改 `FIG_DIR`：发布脚本的 9 个路径常量在 import 期就算好了，而 conftest 的 autouse 只挡住其中一根

`tests/conftest.py` 一共 55 行、5 个 fixture：4 个是 session 级的 tiny 模型/分词器（`tiny_model` 121 处、
`prompt_ids` 33 处、`tokenizer` 26 处、`tiny_llama` 7 处被测试函数取用），第 5 个是
`_no_live_gate_archive`——`autouse=True`、没有测试按名字取它、正文只有 3 行：从
`scripts` 里 import `prelease_publish`，然后把 `pp.GATES` 指到 `Path("/nonexistent/dsh-tests/gates")`
（`conftest.py:53-55`）。它的 docstring 说得很清楚：这样做是为了让"门禁跑完但还没写台账"这个中间态
不至于让某些测试由绿变红。

**1）被改的只有一根路径，而那个模块有 9 根。** `scripts/prelease_publish.py` 的模块级路径常量是：

| 常量 | 行 | 由什么算出 |
| --- | --- | --- |
| `ROOT` | `:54` | `Path(__file__).parent.parent` |
| `LEDGER` | `:62` | `ROOT / "benchmarks" / "ledger"` |
| `RESULTS` | `:63` | `ROOT / "benchmarks" / "results"` |
| `DASHBOARD` | `:64` | `RESULTS / "dashboard"` |
| `VERSIONS` | `:65` | `RESULTS / "versions"` |
| `GATES` | `:67` | `RESULTS / "gates"` |
| `PERF_TREND` | `:107` | `RESULTS / "PERF_TREND.md"` |
| `FIG_DIR` | `:108` | `RESULTS / "figs"` |
| `REGISTRY_FILES` | `:112` | 两个文件名，路径另由 `RESULTS` 拼 |

`:105-106` 的注释自己写着 "They are anchored at import (like ``DASHBOARD``) so tests that monkeypatch
``RESULTS`` for the registry do not redirect this check"——**这句话是给读者看的，也是本节要实测的**。
把 `RESULTS` 换掉之后，其余常量纹丝不动：

```
>>> pp.RESULTS = Path('/tmp/x/results')
>>> pp.FIG_DIR
.../benchmarks/results/figs
>>> pp.DASHBOARD
.../benchmarks/results/dashboard
```

`DASHBOARD`、`VERSIONS`、`GATES`、`PERF_TREND`、`FIG_DIR` 五个仍然指向真实归档。所以要"把发布脚本
挪到临时目录"，改一个根是不够的，必须逐个 `setattr`。

**2）测试确实是逐个 `setattr` 的。** 在 `tests/` 里数 `monkeypatch.setattr(pp, "<常量>", ...)`：
`LEDGER` 15 处、`GATES` 12 处、`VERSIONS` 7 处、`RESULTS` 1 处、`DASHBOARD` 1 处、`PERF_TREND` 1 处、
`FIG_DIR` **0 处**、`ROOT` **0 处**，分散在 12 个测试文件里。`FIG_DIR` 与 `ROOT` 一次都没被替换过——
它们要么用不到，要么由调用它们的测试间接避开。

**3）Autouse 的真正作用是把"全局默认"从真实目录挪开，而不是替所有测试做隔离。** 因为
`_no_live_gate_archive` 会先跑（autouse 在 session 内每个用例前执行），任何忘了 patch `GATES` 的
测试都会读到一个不存在的目录，于是走 `unrecorded_gate_dir` 的"空归档"分支，而不是真实那 890 个
门禁目录。这是一次**故意让测试失去输入**的选择，而不是一次隔离：真实归档的行为（比如"门禁目录
存在但没有台账行"这个 guard 本体）只能由自己建归档再 re-patch `GATES` 的测试来覆盖，docstring 最后
一句说的正是这件事。

**4）5 个 fixture 与 4490 个用例的比例说明这套测试几乎不用夹具。** 4 个 session 级夹具合计被
187 个测试函数引用（121 + 33 + 26 + 7），其余约 4100 个用例都自带 `tmp_path` 自己造假仓库。
这与 §7.72 的结论一致：`tests/` 的主体是"造一个假归档再喂给某个 arm"的测试，不是共享夹具的
集成测试——所以 conftest 才只有 55 行，而且唯一一个 autouse 夹具是为了**挡住真实数据**。

**这条口径抓不到什么。**

1. 我没有证明任何测试真的会写真实归档。`pp.main()` 被 5 处调用（`tests/test_ledger_integrity.py:133`、
   `tests/test_prelease_check.py:131`、`:138`、`:251`、`:255`），其中 `test_prelease_check.py` 只在
   `:45` 换 `DASHBOARD`、`:59` 换 `RESULTS`；`main()` 若在写完 `FIG_DIR` 之前就退出，真实 figs 不会
   被碰。要断定"安全"，得逐条走 `main()` 的控制流，本节没做。
2. `setattr` 计数是文本匹配（`monkeypatch.setattr(pp, "..."`），用 `pytest.MonkeyPatch()` 手动构造、
   或用 `unittest.mock.patch` 的替换不会计入；12 这个文件数因此是下界。
3. "9 个路径常量"只数了 `prelease_publish.py`。`record_ledger.py`、`check_evidence.py`、
   `cycle_guard.py` 各自的 import 期常量没有进入本节的分母，它们的 autouse 保护面是另一张图。
4. 我实测的那段 `>>>` 是在 python 3.11 的交互里换 `pp.RESULTS` 后立刻读五个常量，能证明"派生常量
   不跟随"；但它不证明有人在生产路径上这么干过——这只是一条**关于模块形状**的事实。
5. `:105-106` 的注释与本节结论方向一致，但注释只管 `PERF_TREND`（它说 "do not redirect this check"）。
   我把同一性质推广到 `FIG_DIR`/`DASHBOARD`/`VERSIONS`/`GATES`，依据是同一个 import 期赋值模式，
   不是注释的原话。
6. 这个 autouse 夹具只有 1 个模块的效果。任何在 `conftest` 之后才 import `prelease_publish` 的路径
   （例如子进程里跑的脚本）都不受它影响——`pytest` 起子进程跑脚本的测试若存在，隔离就断了。

### 7.99 夹具模型和真模型差在四处：90496 个权重对 12 个 golden case，"pytest 全绿"证明的是形状不是数值

`pytest` 那 4490 个用例里凡是需要模型的，拿到的都是一个 86 行的生成器
（`tests/tiny_model.py`）现造的随机权重 checkpoint。它和门禁里跑精度的那份真权重
（`/data/home/lucasbai/models/Qwen3-0.6B`）不是同一个东西，差距可以逐项列出来：

| 维度 | 夹具（`tests/tiny_model.py` 的 `TINY_CONFIG`） | 真权重（`config.json`） | 差在哪 |
| --- | --- | --- | --- |
| 词表 | 128（`VOCAB` 只有 `<pad>`/`<eos>`/`<unk>` 加 125 个 `wN`） | 151936 | 1187 倍 |
| hidden | 64（`:25`） | 1024 | 16 倍 |
| 层数 | 2（`:27`） | 28 | 14 倍 |
| intermediate | 128（`:26`） | 3072 | 24 倍 |
| 注意力头 | 4 / KV 2（`:28-29`） | 16 / 8 | 4 倍 |
| `max_position_embeddings` | 256（`:31`） | 40960 | 160 倍 |
| `rope_theta` | 10000（`:33`） | 1000000 | 100 倍 |
| `tie_word_embeddings` | `False`（`:34`） | `True` | 路径不同 |
| `rms_norm_eps` | 1e-6（`:35`） | 1e-6 | 相同 |

参数量：夹具 **90496**，真模型约 6 亿。也就是说每跑一次全套 pytest，实际数值只在一个比真模型小
四个数量级的张量上被验证过。

**1）夹具的确定性靠一个整数。** `build_tiny_model(dest, seed=0)`（`:49`）第一句就是
`torch.manual_seed(seed)`（`:50`），`build_tiny_llama` 同样（`:59`、`:61`）。所以同一台机器、同一个
torch 版本上，夹具权重逐位可复现；换 torch 版本或换 CPU 指令集，RNG 的产物就可能变，而没有任何
归档件记下"这一轮 pytest 用的夹具权重长什么样"——`pytest.json` 只记 `passed`（§7.89）。

**2）它证明什么：加载器、形状、mask、KV 分配、采样流程。** 32 个测试文件取用
`tiny_model`/`tiny_llama` 两个夹具（合计 128 处取用），另有 9 个文件直接 import `transformers`
用同一份权重做参照（例如 `tests/test_api_server.py:121` 的
`test_completion_matches_reference_greedy` 拿 HF 的 greedy 输出对齐）。这类对齐能抓住"形状接错、
mask 反了、KV 页面错位"这种结构性错误——因为参照实现跑的是**同一份权重**。

**3）它证明不了什么：`tie_word_embeddings` 这条路径在夹具里根本不存在。** 夹具把它设成 `False`
（`:34`），真权重是 `True`；于是"输出层与词嵌入共享同一个张量"这个分支在 pytest 里永远走不到，
只有真权重能走到。同理 `rope_theta` 差 100 倍、上下文上限差 160 倍，长上下文下的 rope 数值行为
在夹具里没有被覆盖。真权重上唯一的一道数值检查是门禁的 12 个 golden case（§7.91 数过：122 份
`accuracy.json` 全是 12/12、`token_agreement` 全为 1.0）——它在 pytest 之外，只在有人真的跑
`run_gate.py --accuracy` 时发生。

**4）"33 个文件提到真权重或 golden"不等于 33 个文件在真权重上跑过。** 这些文件里大多数是读
归档里的 `accuracy.json` / golden 夹具、或者检查门禁脚本的参数解析，不是自己加载 Qwen3-0.6B。
真正的权重加载只有一处入口：`run_gate.py --accuracy` 那条链路。

**5）夹具的 `VOCAB` 让"文本"退化成符号。** 128 个词、Whitespace 预分词、`w3 w4 w5 ...` 这种提示词
（`conftest.py:38` 的 `prompt_ids` 就是 `"w3 w4 w5 w6 w7 w8 w9 w10 w11 w12"`）。任何依赖真实
BPE 切分、数字切分、多字节字符、特殊 token 的行为，在夹具上都只会看到"一堆空格分隔的 id"。

**这条口径抓不到什么。**

1. 我没有在真权重上跑过任何 pytest 用例，所以"夹具测不到数值漂移"是从配置差异推出来的结论，不是
   一次对照实验。要验证它，得把同一个用例分别喂给夹具和真权重，比较是否都能通过——本节没做。
2. "真模型约 6 亿参数"是按 `config.json` 的 hidden/layers/vocab 估的，不是
   `sum(p.numel())`。`model.safetensors` 的字节数我也没有拿来反算。
3. 夹具的随机权重在某些数值上反而比真权重"更难"（方差大、没有训练后的平滑分布），所以
   "小模型测不出"不等于"小模型更容易过"。这一点我没有量化。
4. 我数的是"文件里出现 `tiny_model`/`tiny_llama` 字样"，包括只 import 没取用的文件；"128 处取用"
   是按 fixture 参数名匹配的，间接依赖（比如 `tokenizer` 依赖 `tiny_model`）不重复计入。
5. `test_completion_matches_reference_greedy` 这类对齐用例的严格程度我没读到底：它比的是文本还是
   逐 token logits，"文本相同"能容忍多少数值误差，取决于断言写法，本节只把文件名点出来。
6. 夹具的 `seed=0` 是否真的让不同机器产出相同权重，我没有跨机器验证。CPU 上 torch 的 RNG 通常
   与指令集无关，但这不是本节测过的事实。

### 7.100 `PERF_TREND.md` 的 929 行备注：最长 2767 字符的那一行，指数列写着 1.000

`benchmarks/results/PERF_TREND.md` 是发布链每轮重写的那份趋势页：963 行、522180 字节，表头在第 23 行，
10 列（序号 / run id / 时间 / 决策 / perf_index / B1 / B8 / prefill / 精度 / 原因），正文 **929 行**。
git 里改过它的提交是 **932** 个——文件每轮被整份重建，所以历史是快照而不是追加（提交数与字节数见 §7.97）。

**1）10 列是真的对齐的，但要按 A308 的切法读。** 用 `check_evidence.py` 自己的 `_markdown_cells`
（`scripts/check_evidence.py:18301` 起，反斜杠转义的竖线留在格子里）去切，929 行的格子数全部等于 10，
零例外。换成朴素的 `line.split("|")`，恰好 **16 行** 会被切成 11 到 14 格——它们的"原因"列里写着
`q\|k` 这类转义竖线。两种切法给出的结论完全不同：朴素切法会把最长备注算成 2427 字符、把"超过 1000
字符的行"算成 83 行；正确切法是 **2767 字符、92 行**。同一次普查，换个 20 行的解析器就少报 9 行。

**2）备注长度分布。** 929 行全部有备注，没有空串。

| 统计 | 值 |
| --- | --- |
| 行数 | 929 |
| 短于 100 字符 | 173 |
| 中位数 | 282 字符 |
| 平均 | 425 字符（整数除法） |
| 超过 1000 字符 | 92 |
| 超过 2000 字符 | 5 |
| 最长 | 2767 字符（第 142 行，run id `014602`） |

**3）备注越长，越可能什么都没测到。** 92 条"超过 1000 字符"的备注里，**87 条的 `perf_index` 是 1.000，
5 条是 `—`，没有一条落在真正测出指数的轮次上**。整张表的指数列里 1.000 出现 **791** 次、`—` 出现 51 次，
其余 64 个取值（0.994、0.995 等一直到 1.278）分摊剩下的行——也就是说 929 行里 842 行的指数列不含
任何测量信息。决策列的分组是 `rejected` 892、`timeout` 17、`accepted` 11、`inconclusive` 9，加起来
正好 929。这两个分布是同一件事的两面：一轮没有变量可测，能写的就只剩"我查了什么、为什么不动"，
散文于是变长；一轮真做出了指数，一行数字就结束了。

**4）这一列是归档里唯一的"叙事型证据"，也是唯一没人检查的一列。** 929 条备注里 101 条直接提到
`run_gate`，68 条带反引号包住的路径——内容质量相当高，但没有任何 schema 约束它：长度、语言、
格式都不受检查。而 A308 这条"表体行的格子数必须等于表头"的检查（`scripts/check_evidence.py:18360`）
虽然会走遍仓库里的 markdown，却在 `_A308_SKIP`（同文件 :18298）里排除了 `results` 目录，而这份趋势页
正躺在 `benchmarks/results/` 下。**这份被每轮重写、被看板与版本快照消费的页面，恰好落在表格形状检查的
豁免区里**；它能保持对齐，靠的是渲染器自己的转义，而不是任何检查。

**这条口径抓不到什么。**

1. 我只切了表格、数了字符，没有判断备注说得对不对。2767 字符那一行我只读了开头确认它是散文，
   它内部引用的路径与数字是否与归档一致，本节一条都没核。
2. "备注长 = 没测到东西"是相关性。也可能是某些轮次本来就复杂（跨轮 errata、门禁中途失败），
   复杂度同时带来了长备注与 1.000，我没有按失败类型分层。
3. 字符数是按 Python 的 `len` 算的，中文按 1 个字符计，与终端里的显示宽度不是一回事；"中位数 282"
   在偶数情形下没有取两数平均。
4. 我把"原因"列当成整份备注，但页面顶部还有摘要区（§7.6 数过它的四条 head-line），本节没读那部分，
   也没核对摘要与表格是否一致（`check_evidence.py` 里另有一条臂专门比对这两处，见 :16921）。
5. 转义竖线只影响解析、不影响渲染：浏览器里那 16 行是显示正常的。反过来说，如果将来有人写进未转义的
   竖线，A308 不会报警，本节这套切法也会把它当成多出来的格子而误算长度。
6. 提交数 932 与行数 929 差 3，我没有逐条确认那 3 个提交是建页/改表头还是别的；差值可能来自同一轮
   的二次修正，也可能来自一次非台账改动。

### 7.101 手册里 21 段代码块，其中 3 段是"打印出来的输出"，那些数字已经比现实少了近百个

`docs/CYCLE_RUNBOOK.md` 3952 行、328871 字节（200153 个字符），正文里带围栏的代码块 **21 段**：
7 段 bash、5 段 python、3 段 text、3 段无语言标注、2 段 json 示例、1 段 yaml。这是全手册唯一
"可以被别人直接执行"的部分，值得单独数一遍。

**1）命令段引用到的脚本全部存在，但门禁命令在全手册只出现一次。** 42 行可执行行（去掉注释与空行）
里出现的 `scripts/*.py` 恰好 5 个：`cycle_guard.py`、`record_ledger.py`、`prelease_publish.py`、
`run_gate.py`、`check_evidence.py`——**一个都不缺**（我在仓库里逐个确认过文件存在）。但参数的出现次数
极不对称：`--out` 出现 4 次、`--run-id` 3 次，而门禁真正要紧的 `--rounds`、`--accuracy`、`--reps`、
`--model`、`--candidate-repo` 各只出现 **1 次**。也就是说整个手册里只有一段代码块演示了门禁怎么跑，
剩下 20 段都是取锁、记账、发布、盘点这类外围操作。

**2）三段 text 块是"当时的输出"，它们不会自己更新。**

| 手册位置 | 手册里印的 | 今天实测 | 差 |
| --- | --- | --- | --- |
| 第 288 行（`check_evidence.py` 摘要） | `scanned 755 evidence dir(s)` | `scanned 854 evidence dir(s)` | +99 |
| 第 324 行（台账摘要） | `cycles 832 · accepted 11 · measured 781 · 累计 2.837×` | 930 行台账、accepted 11、累计 2.837× | cycles +98 |
| 第 356 行（sparkline） | `perf_index ▅▅▅▃▂▄▂█▃▃…（0.900–1.278）` | 未逐字符比对 | — |

第三行的累计值 `2.837` 与今天仍一致（因为整个会话里没有新的 accepted 轮次，累计值不动），
但前两行的计数已经落后近百：evidence 目录多扫了 99 个、台账多了 98 行。**这两行数字被写进手册时
是真的，现在不是了**，而它们印在最显眼的位置——一个照着手册判断"我们扫了多少证据"的读者会低报 99。

**3）没有任何检查会发现这件事。** `python scripts/check_evidence.py` 今天仍然 `ERRORS: 0`、
`WARNINGS: 395`、`RESULT: PASS`——它检查的是代码与归档之间的关系，不检查手册里印的输出样本。
于是"手册里的数字"是全仓库唯一一类既被反复阅读、又完全没人校验的数字：代码里的常量有臂在看，
台账行有 schema 在看，趋势页有摘要比对臂（:16921）在看，唯独这三行 text 块只看读者的记性。

**这条口径抓不到什么。**

1. 我只比对了能一眼对上生成命令的两段（evidence 摘要、台账摘要）。第 356 行的 sparkline
   我确认了它在手册里的存在与格式，但没有逐字符比对当前渲染是否仍是同一串方块。
2. `cycles 832` 我当成"台账行数"来比，但手册那句话的生成者可能统计的是别的口径（比如去重后的
   轮次数）。差 98 是"手册与今天的台账行数之差"，不是"手册算错了 98 行"。
3. `measured 781` 这个字段我没有找到当前对应值，所以上表第三列没敢填，只留了 cumulative 的对照。
4. 21 段代码块里我只验证了脚本文件存在，**没有逐条执行**，也没有校验每个 `--flag` 是否仍在对应
   脚本的 argparse 里（`--reps` 的默认值一类细节足以让示例与现状脱节）。
5. 第 2432 行那段 `{"count": 896, "gate": 1.03, ...}` 的 json 我读到了，但没能确认它描述的是哪个
   产物（`benchmarks/results/gate_registry.json` 是 dict，没有 `count`/`gate` 顶层键），所以本节
   没有把它算进"过期样本"。
6. "text 块不会自己更新"是结构判断：这些块是手写粘贴的，不是渲染生成的。反过来，如果将来有人
   把手册改成脚本渲染，本节这套比对就会失效——那时该查的是模板而不是这几行。

### 7.102 台账文件名只有 `HHMMSS`、没有日期：931 行里 480 对相邻行按名字排序是倒挂的

`benchmarks/ledger/` 有 931 个 json（每轮一行），文件名是 `<HHMMSS>.json` 或 `<HHMMSS>-r2.json`。
本轮把 931 行的 `created_at` 与文件名并排数了一遍：**930 行的 `created_at` 带 `+0800`，1 行带缺失时区**，
最早 `2026-11-30T00:55:53+0800`、最晚 `2026-12-08T12:02:53+0800`，跨 9 个自然日。

**1）名字里没有日期，所以名字序不是时间序。** 把 931 个文件名按字符串排好，逐对比较 `created_at`：
**480 对相邻行是倒挂的**（后一个文件的创建时间早于前一个），占 930 对的一半以上。最大的一处倒挂
跨 **192 小时**：按名字 `101004-r2.json` 排在 `101004.json` 后面，但前者建于 12 月 8 日 10:10、
后者建于 11 月 30 日 10:13——同一天同一时刻的两次运行，被名字排在相邻位置，实际隔了 8 天。
`090003` 与 `090005`、`105004` 与 `105009` 几对同理，倒挂都在 191 小时上下。这不是数据错误，
是命名口径的必然结果：同一天里"10:10 出发的轮次"每天都会出现一次，字符串排序把它们按小时对齐，
把日期打散了。

**2）而读台账的代码正好就是按名字序读的。** `scripts/check_evidence.py` 里至少有 8 处
`sorted(os.listdir(ledger))`（例如 `:6078`、`:6140`、`:6197`、`:7113`），`scripts/prelease_publish.py:459`
也是 `sorted(LEDGER.glob("*.json"))`。`:4764` 的 docstring 干脆把这件事说成是特性：
"the ledger rows the version arms read, sorted the way the archive orders them"。
**只要某条臂的结论依赖"先后"（首条、末条、单调性、上一轮），它依赖的就是名字序，而不是时间序。**

**3）931 行里正好有 1 行缺时区。** `084008.json` 的 `created_at` 是 `2026-11-30T08:52:29`，
没有 `+0800`；其余 930 行都有。这一行能被 `strptime` 的前 19 个字符正常解析，所以任何"取时间戳
前 19 位"的读者看不出差别；但任何把它与 `+0800` 行混在一起按 epoch 比较的读者，会把这轮
挪动 8 小时——并且由于它只有一行，混进去之后仍然"看起来正常"。

**4）驱动节律本身是均匀的。** 24 个小时桶里，每小时落在 32 到 45 轮之间（最高 17 点 45 轮、
最低 9 点 32 轮）；决策分布 `rejected` 894、`timeout` 17、`accepted` 11、`inconclusive` 9，合计 931。
这个均匀度说明台账是机器按固定间隔写的，不是人挑时间写的——也解释了为什么同名文件每天都会再生一次。

**这条口径抓不到什么。**

1. 我只比较了相邻两对（931 个文件、930 对）。480 是"相邻倒挂"的对数，不是"逆序对"总数；
   后者会大得多，本节没有算。
2. 我没有确认哪条臂真的依赖顺序。`sorted(os.listdir(...))` 出现 8 次以上，但我没有逐条读这些
   循环体，判断它们是否使用"第一条/最后一条"。
3. 缺时区那一行我只看了 `created_at` 字段，没有通读它的其余字段，也没有比对它是否在别处
   （如 `PERF_TREND.md` 那一行）被重新写过。
4. 24 个小时桶是拿 `created_at` 的第 12–13 个字符数的，时区统一为 `+0800` 时才成立；那 1 行缺时区的
   行我也算进了桶里，若它本意是 UTC，则会错放一小时。
5. "名字序不是时间序"只对跨日成立。同一天内的两轮，名字序与时间序基本一致（除非有 `-r2` 重试：
   `101004-r2` 这种后缀默认排在 `101004` 之后，而它实际可能晚几个小时）。
6. 我没有检查 git 里的提交时间，也没有用 `git log --follow` 反推每行的写入时刻；本节的"时间"全部
   来自文件内的 `created_at` 字段。

### 7.103 897 个门禁目录里只有 1 份分支盘点，它冻结在 12 月 3 日：那时 355 个分支，今天 941 个

`benchmarks/results/gates/` 下现在有 897 个目录，但 `branch_inventory.json` 只存在一份：
`benchmarks/results/gates/090007/branch_inventory.json`，507258 字节，`generated_at` 是
`2026-12-03T09:01:40+0800`，基线 `prerelease` = `fc7a5520...`。它的生成器不是 `scripts/` 里的常驻工具，
而是同目录里那个一次性脚本 `090007/branch_inventory.py`——`grep -rl branch_inventory scripts/` 在
`scripts/` 下命中 **0 个文件**：**没有常驻代码读这份 JSON**，它唯一的读者是 `docs/BRANCH_INVENTORY.md`。

**1）它记下的数与今天差得很远。**

| 项 | 12-03 09:01 的快照 | 今天（12-08） |
| --- | --- | --- |
| 本地分支 | 355（`n_cycle_branches`，`n_heads` 357） | 941 |
| 远端分支 | 无关 | 373 |
| 未落地提交 | 154 | 未统计 |
| 未落地文件（去重） | 397 | 未统计 |
| ahead>0 的分支 | 202 | 未统计 |
| 带代码的分支 | 83（`branches_with_code`） | 未统计 |
| 可回收的 rejected | 48（`recoverable_rejected`） | 未统计 |

5 天里本地分支从 355 涨到 941，涨了 586 个；那份快照里"83 个分支带代码、48 条可回收"的结论，
今天已经不成立了。复跑一次按文档自称约 31 s，但**没有任何调度环节会去跑它**——它是一次性证据，
和它所属的那一轮一起留在 090007 目录里。

**2）快照内部是自洽的。** `ledger_kinds` 是 `no_gate` 236、`gate_comparison` 53、`null` 59，合计 348；
`ledger_decisions` 是 `rejected` 327、`accepted` 11、`inconclusive` 9、`timeout` 1，合计也是 348；
而 `n_cycle_branches` 是 355。三个数不同不矛盾：348 是当时能对上台账的分支数，355 是分支总数，
差额是那些没有台账的探索分支（文档 §3 用 83 + 33 + 239 = 355 拆过这笔账）。
**这组数字的价值恰恰在于它是"某一刻"的：一旦有人以为它是当前状态，就会低报 586 个分支。**

**3）它的形态值得记住：一次性脚本 + 大 JSON + 一篇文档。** 这份盘点把 355 个分支的 tip sha、
ahead/behind、未落地提交与文件全写进 0.5 MB 的 JSON，然后在文档里引用其中 6 个数。它复跑不了
第二次而不覆盖自己（脚本把输出写回同一个目录），也没有版本号；如果今天再跑，结果会落在 090007
这个"12 月 3 日那一轮"的目录里，时间线就彻底乱了。所以它只能停在原地——这也是它为什么停了 5 天。

**这条口径抓不到什么。**

1. 我数的"941 个本地分支"是 `git branch | wc -l` 的行数，包含非 `bench-dev-improved-*` 的探索分支；
   与快照的 `n_cycle_branches`（只数周期分支）口径不完全一致，586 是差值上界而不是精确增量。
2. "0 个常驻读者"只针对 `scripts/`。我没有搜 `benchmarks/`、`tests/` 与 `docs/` 之外的地方，
   也没有排除有人手工 `jq` 它的可能。
3. 154 / 397 / 202 / 83 / 48 这些数我一个都没有复算——它们来自快照本身，复算需要重跑那份脚本并
   重新读 git，本轮没有做。
4. 我没有核对 `docs/BRANCH_INVENTORY.md` 里的 6 个数与 JSON 是否一一相符（只看了文档第 5 节的
   复跑说明与目录列表）。
5. "复跑约 31 s"是文档自称，我没有计时；`branch_inventory.py` 我也没有读，它的只读性（是否只调用
   `git` plumbing）没有独立验证。
6. `gates/090007/` 里还有 `gate_rule_scaling.json` 与 `pytest.txt`，本节没有看；它们可能同样是一次性
   产物，若把它们一起数，"一次性产物"的规模会比本节写的大。

### 7.104 精度门槛是一份 32211 字节的文件，1833 个提交里它一个字节都没变：12 个 case、192 个 token id

`benchmarks/golden/golden.json` 是"精度 12/12"那条硬门槛的全部内容。它 32211 字节，
`created_at` = `2026-11-30T00:26:57+0800`，`git log` 里只有 **1 个提交**（`0594af4a`，
2026-11-30，标题是"add paired ABBA gate, golden accuracy and cycle SOP"）——而仓库从根提交
`9e4a2627` 至今已有 **1833 个提交**。也就是说：这份判据自建立起没被改过，**11 个 accepted 版本、
894 轮 rejected、17 轮 timeout 全部拿同一份文件当门槛**。

**1）门槛的形状比"12/12"这个词小得多。** 12 个 case，每个只带 `prompt`、`prompt_token_ids`、
`expected_token_ids` 三样；prompt 长度 6 到 60 个字符，prompt token 数 4 到 17（12 个 case 合计 96 个），
期望输出**每个都是 16 个 token**（合计 192 个）。`generation` 段写着 `dtype` 是 float32、
`temperature` 是 0.0、`ignore_eos` 是 True、`max_new_tokens` 是 16——**四个字段合起来把"12/12"定义成
"逐位比对 192 个整数"**：没有 BLEU、没有字符串相似度、没有容差，就是 192 个 id 全对或不对。

**2）这 192 个 id 里有一条是循环。** `acc-09`（prompt 是"春眠不觉晓，"）的期望输出是
`103272, 99608, 118139, 100462, 3837, 9909, 7552, 9909, 7552, …`——`9909, 7552` 这对二元组连着重了
**9 次**直到 16 token 用完。这就是 greedy 解码在短中文 prompt 上的典型退化，而它被当作"正确答案"
钉进了门槛。任何改动只要让这 16 个位置里有一个 id 变了，就会从 12/12 掉到 11/12——包括那些
"让采样更健康"的改动。

**3）门槛被摘要钉在产物里，所以它的冻结是可验证的。** 文件 sha256 是 `654aaf2a…`；台账里有
**67 行**记录了这个摘要，门禁产物里有 **211 个文件**含有它。台账的 `accuracy.passed` 字段计数是：
`True` 114 行、`False` 6 行、`None` 812 行——**这条门槛被真正评估过 120 次，其中 6 次没过**。
换句话说，930 轮里绝大多数根本没有跑精度（`None`），"12/12"在归档里是个稀有事件，
不是一个每轮都被复核的不变式。

**4）这份文件同时钉住了模型。** `model` 段有三个摘要：`model_sha256`、`config_sha256`、
`tokenizer_sha256`，都指向 `/data/home/lucasbai/models/Qwen3-0.6B`；`generation.git_commit` 是
`882232ae…`。所以门槛不只是"12 个 prompt"，而是"这 12 个 prompt 在这个模型、这个 tokenizer、
这个 dtype、这个 commit 上的 192 个 id"。**换模型、换 tokenizer、甚至换 torch 的 kernel 都可能
让某个 id 翻掉**，而这些都不在 golden 文件的控制范围里——它只能记录自己是在什么条件下生成的。

**这条口径抓不到什么。**

1. 我只确认了摘要"出现"在 67 行台账与 211 个门禁文件里，**没有逐条比对它们是否都等于
   `654aaf2a…`**（可能有别的摘要混在里面，也可能有些只是引用路径）。
2. `accuracy.passed` 的 114/6/812 是按台账顶层 `accuracy` 字典的 `passed` 键数的；我没有确认
   `False` 的那 6 行是否都在 rejected 轮次里，也没有看它们差在哪个 case。
3. "greedy 会退化"是我从 `acc-09` 的重复二元组推的，我没有实际跑一遍模型去确认它今天仍然
   逐位复现这 192 个 id（复现需要跑 `check_accuracy.py`，本轮没跑）。
4. `temperature` 是 0.0、`ignore_eos` 是 True，我在语义上把它们读成"确定性、不提前停"，
   但没有核对 `check_accuracy.py` 是否真的以这两个字段为准（它可能有自己的默认值）。
5. 1833 是 `git log --oneline` 的行数，包含未合入 main 的提交；`1 个提交`是 `git log -- benchmarks/golden/`
   的行数，两者口径不同，但我没有排除"文件被改名/移动过"的可能。
6. 我没有检查 `golden.json` 是否被测试或检查臂读取（如果没有任何代码读它，那"门槛"只是台账里的
   一个声明）。这一条需要另开一轮去数。

### 7.105 同一个文件定义了两个门槛：精度那半是 12 个 case，性能那半是 3 个负载 128/8/512

`benchmarks/golden/golden.json` 常被当成"精度门槛"，但它有两个数据段：`accuracy_cases`（12 条，
上一节数过）和 `perf_cases`（**3 条**）。后者才是每轮门禁真正驱动的那部分：

| 负载名 | prompt token 数 | 字段 |
| --- | --- | --- |
| `decode_b1` | 128 | `prompt_token_ids` |
| `decode_b8` | 8 | `prompt_token_ids` |
| `prefill_512` | 512 | `prompt_token_ids` |

三条都只存 token id，不存文本——生成器 `benchmarks/make_golden.py:83` 甚至会因为 README 太短而
`SystemExit`（`README is too short to build perf prompts`），说明这三条负载是从 README 里切出来的。
和精度那 12 条一样，它们也冻在同一个提交里：**1833 个提交、11 个 accepted 版本，`decode_b8` 一直是
8 个 token、`prefill_512` 一直是 512 个**。所以"B8 78.76 tok/s"这句话里的 B8，指的就是这 8 个 token
的 prompt——它不是"batch 8"，是"8 token 的 decode 负载"。

**1）两个门槛的读者数量差一个量级。** 生产代码里读 `perf_cases` 的是 `benchmarks/bench_gate.py`（3 处）
与 `scripts/check_evidence.py`（4 处）；读 `accuracy_cases`/`golden` 的是
`benchmarks/check_accuracy.py`（11 处）、`scripts/run_gate.py`（5 处）、`benchmarks/make_golden.py`（4 处）。
测试侧则是 **20 个文件、160 处**提到 golden，其中 9 个文件名字里就带 golden/accuracy
（`test_check_evidence_golden_design.py` 25 处、`test_check_evidence_accuracy_ground_truth.py` 22 处、
`test_check_evidence_gate_golden_pointer.py` 19 处……）。**一个 32 KB 的数据文件被 20 个测试文件围着，
而真正读它的生产代码只有 4 个文件**——这是本仓库里"数据被测试保护得比被代码使用得更密"的典型例子。

**2）旁证：归档里的一次性脚本也在读它。** `grep` 命中了
`benchmarks/results/gates/151003/step_attribution.py`、`gates/135001-r2/step_profile.py`、
`gates/084003/b1_pin_spare.py`——这些是留在门禁目录里的一次性分析脚本，它们同样按
`perf_cases` 的负载名去取 prompt。**门槛的口径不只被生产代码依赖，也被历史实验依赖**：任何
改名（`decode_b8` → 别的）都会让这些旧脚本在复跑时静默取不到负载。

**3）生成器还在，复跑一次就会改写两个门槛。** `make_golden.py` 的 docstring 写着
"Run this only when intentionally re-baselining (TL approval required)"——**"需要 TL 批准"是一句注释，
不是一段代码**：脚本没有任何参数能证明批准发生过，也没有把新文件写到别处（默认 `--out` 就是
`benchmarks/golden/golden.json`）。所以这个仓库的门槛同时具备两个性质：**冻结得很彻底（1833 提交未改），
以及随时可以被一条命令整体重写**。

**这条口径抓不到什么。**

1. `decode_b8` 与 `prefill_512` 的 token id 我一个都没核对内容（比如它们是否真的来自 README 的开头），
   只数了长度。
2. "B8 指 8 token decode 负载"是我从负载名与长度推的；`run_gate.py` 里 B8 的取数路径（`--golden` 传给
   `bench_gate.py` 之后如何选负载）我没有逐行读。
3. 20 个测试文件、160 处提到 golden 是按 `grep -rn "golden"` 的匹配行数算的，其中包含注释、
   变量名与路径字符串，不等于"有 160 个断言"。
4. 我没有验证 `make_golden.py` 复跑会产出逐字节相同的文件；它依赖 tokenizer 与模型，
   理论上会稳定，但本轮没跑（跑它会改写门槛，这正是本节要说明的风险）。
5. `benchmarks/results/gates/*/` 下那些一次性脚本我只看了命中行，没有确认它们今天还能跑通
   （它们可能依赖早已改名的函数）。
6. 本节没有检查 `perf_cases` 是否被任何检查臂校验（例如长度是否必须等于 128/8/512）；
   如果有一条臂在钉这三个数，那么"改名会静默失败"的结论就要打折。

### 7.106 12.7 MB 的门禁产物里只有 77 份带测量数字，而它们的指标名永远是那三个

`benchmarks/results/gates/` 现在是 900 个目录、2671 个 json、合计 12782988 字节。按文件名数一遍：
`pytest.json` 882 份、`no_gate.json` 829 份、`proposals_decision.json` 550 份、`accuracy.json` 122 份、
`comparison.json` 69 份、`raw.json` 65 份、`gate.json` 30 份，其余散在 114 个不同文件名里。
**每轮都会写一份 pytest 记录，但只有一部分轮次留下真正的测量。**

**1）带 `metrics` 字段的产物只有 77 份，分布在 71 个目录里。** 而这 77 份的 `metrics` 键永远只有三个：
`decode_b8`、`decode_b1`、`prefill_512`——正是 `golden.json` 的 `perf_cases` 那三条负载（上一节）。
**指标名是闭集，不会多也不会少**：2671 个文件里没有任何一份的 `metrics` 出现过第四个键。所以"这轮测了什么"
在归档里的答案是唯一的：测了那三条负载，或者没测。

**2）每份 metrics 的结构也是固定的两层。** 每个负载下面有 `baseline` 与 `candidate` 两侧，
两侧各带 `out_tok_s`、`decode_tok_s`、`primary_tok_s` 三个标量，以及一个 `primary_tok_s_values` 数组
——**原始重复测量值全部保留**。数组长度只有两种：**8 个值**出现 444 次，**6 个值**出现 12 次
（444 + 12 正好等于 77 份 × 3 个负载 × 两侧）。所以门禁的每一次判定都留有 6 或 8 个独立读数，
ratio 可以从这些数组重算，不必信任那个汇总过的 `ratio_tok_s`（它在 152 个负载块里出现，
`ratio_ttft_base_over_candidate` 在 76 个里出现）。

**3）于是归档的"证据密度"是可以量化的。** 12.7 MB 里，pytest 存根（882）、no_gate 记录（829）与提案裁决（550）
合计 2261 份，占 2671 份文件的八成以上（每轮都在写）；真正带原始读数的只有 77 份，占文件数的 2.9%，占字节数的比例更小。
**这意味着"门禁跑过"这件事在树里只留下很小的物理痕迹，而"这轮没有变量"留下了 829 份 no_gate 记录。**
一号结论：如果一个读者按文件数估计实验量，他会高估 30 倍；如果他只打开 `no_gate.json`，他会以为
这个仓库从来没测过东西。

**这条口径抓不到什么。**

1. `metrics` 的 77 份我只数了结构与数组长度，没有把任何一份的原始读数重算成 ratio 去与汇总值比对
   （那需要知道每轮的基线口径，属于门禁本身的事）。
2. "八成以上"是按文件名粗分的：`pytest.json` 882 + `no_gate.json` 829 + `proposals_decision.json` 550 = 2261，
   除以 2671；剩下的 410 份里还有别的存根类文件，所以这个比例是下界，不是精确的"存根占比"。
3. 我没有核对这些 json 的字节分布；`metrics` 文件可能因为保留原始数组而单份更大，字节占比需要另测。
4. 900 个目录里有 71 个带 metrics，其余 829 个目录只有存根类产物；我没有检查是否存在"目录里只有
   pytest.json、连 no_gate 都没有"的残缺轮次。
5. 6 个值那 12 次与 8 个值那 444 次的差异，我没有追是哪几轮、为什么是 6（可能是 `--rounds 2` 的
   旧口径或中途中断），也没有比较这两种长度下的结论是否一致。
6. 本节没有读 `comparison.json`（69 份）的内部结构；它可能也带测量数字，若如此，"只有 77 份带测量"
   这个说法就要缩小到"带 `metrics` 字段的产物"。

### 7.107 883 份 `pytest.json` 里有 350 个不同的"passed"数：套件从 992 长到 4490，还有 9 份记着失败

`benchmarks/results/gates/*/pytest.json` 有 883 份。它们的 `suite_size` 字段只有三个取值：
`None` 706 份、`4490` 119 份、`4489` 58 份。**只看这个字段，会以为套件一直就是 4490。**
但 `raw` 字段（原始 pytest 输出行）有 **416 个不同字符串**，其中 350 个能以 `N passed` 解析出数字：
**套件的真实生长史全部藏在这一列里。**

**1）套件的几个台阶。** 出现最多的 `passed` 数是 `4490`（119 次）与 `4489`（80 次），
再往下就是完全不同的量级：`1295`（22 次）、`1291`（9 次）、`1294`（6 次）、`993`（6 次）、
`992`（4 次）、`991`（4 次），以及过渡期的 `3789`（5 次）、`4419`（5 次）、`4363`（3 次）。
**这是一条从 992 到 4490 的四倍增长曲线，被切成了 350 个只出现一两次的快照**——每份存根都忠实地
记下了那一刻的套件大小，而 `suite_size` 字段只在最近 177 轮才被填。

**2）177 份同时有 `suite_size` 与可解析的 `raw`，全部一致。** 我逐份比对了这两个来源：**零冲突**。
这说明问题不在"记错"，而在"记得晚"：早期 706 份的 `suite_size` 是空的，只有 `raw` 一句话，
任何按 `suite_size` 统计套件规模的读者会丢掉 706 份样本。

**3）9 份存根记着失败。** 253 份的 `raw` 不是以 `N passed` 开头的，掰开看是三类：242 份 `raw` 为空字符串、
2 份写着 `no pytest run this cycle: 0 passed, 0 failed`、**9 份是真实的失败输出**
（`13 failed, 1278 passed`、`20 failed, 1275 passed`、`1 failed, 1293 passed` 等，带耗时）。
也就是说：**门禁存根不只记录绿灯，也把红灯原样留在了树里**——那 9 轮最终没有合入，但"套件当时红在哪"
这条信息还在。它们同样是 `suite_size` 为 `None` 的那 706 份的一部分。

**4）于是"4490 passed"这个数字在归档里有两重身份。** 它是当前套件的大小（119 份存根这么写），
也是一条历史结论（350 个不同数字里最大的那个）。**同一个字段既当常量用、又当时间序列用**，
而两者混在一起时没有任何字段区分："这轮的 4490 是测出来的还是抄上一轮的"——`raw` 为空的那 242 份
既没有数字也没有说明，它们和"真的跑了 4490"的 119 份在 `suite_size` 上完全一样。

**这条口径抓不到什么。**

1. 350 个数字是按 `N passed` 正则从 `raw` 里抠的；如果某轮的输出格式不同（例如带 `-q` 前缀、
   或 `passed` 之前有颜色码），会被算进"不可解析"的 253 份里，我没有逐份看那 11 种不可解析形态之外的情况。
2. 9 份失败输出我只看了首行，没有确认它们各自属于哪一轮、失败原因是否相同。
3. `suite_size` 只有三个取值这件事，我只在 883 份存根上确认；台账里可能另有一套套件大小记录，
   两者是否一致没有比。
4. "从 992 到 4490"是按出现次数排的台阶推测的时间顺序，我没有按 `created_at` 逐份排序验证
   单调增长（套件也可能缩过，比如删测试）。
5. 242 份空 `raw` 到底是"没跑 pytest"还是"跑了但没记录输出"，我无法从文件本身区分。
6. 本节没有核对 `pytest.json` 与真正的 `pytest -q` 今天是否仍报 4490——那需要跑完整套件（约数分钟），
   本轮时间盒内没有跑。

### 7.108 一轮实验在树里留下三份记录（69 / 65 / 71 份），而 ABBA 的四个回合永远是"两前两后"

真正跑过门禁的轮次会留下三种不同形态的证据：`comparison.json` **69 份**（合计 1241172 字节，
单份 8710 到 29093 字节）、`raw.json` **65 份**（合计 1493245 字节，单份 22901 到 23044 字节，
大小几乎一样）、以及带 `metrics` 字段的产物 **71 份**。三者不是同一批目录的三种写法：
`raw.json` 的 65 个目录**全部**也有 `comparison.json`，但有 **4 个目录只有 comparison 没有 raw**，
还有 **2 个目录有 metrics 却没有 comparison**。也就是说：**同一轮实验的证据链长短不一，
没有一个"每次都写全"的收口步骤。**

**1）`comparison.json` 是唯一完整的那层。** 它有 18 个顶层键：`schema_version`、`kind`、`run_id`、
`created_at`、`candidate`、`baseline`、`model`、`model_sha256`、`config`、`rounds`、`metrics`、
`perf_index`、`accuracy`、`passed`、`duration_s`、`loadavg`、`provenance`、`failure_reasons`。
**它把一整个门禁轮次写在一个文件里**：谁跟谁比、什么模型、什么配置、四个回合的比值、精度、
耗时、机器负载、以及失败原因。`raw.json` 反而最小：只有 `baseline` 与 `candidate` 两个键，
每个键下是那三条负载——它是这台机器的原始读数，别的什么都没有。

**2）四个回合的排布是固定的，且不是"交替"。** 69 份 comparison 里 `rounds` 的长度**全部是 4**；
每个回合带 `order`（`ABBA` 或 `BAAB`）与 `start_order`（`baseline-first` 或 `candidate-first`）。
四种组合的计数完全对称：`ABBA` 138 次、`BAAB` 138 次、`baseline-first` 138 次、`candidate-first` 138 次
（138 = 69 × 2）。而 69 份文件的 `start_order` 序列**全部**是
`baseline-first, baseline-first, candidate-first, candidate-first`——**先连做两个"基线先跑"的回合，
再连做两个"候选先跑"的回合，没有任何一份是交替的**。这是刻意的温度/顺序控制：同一顺序连做两轮，
两轮之间的差异才是噪声；两种顺序各来一轮，才是抵消机器漂移的那一半。

**3）于是"perf_index"在文件里不是一个数，而是五个数。** 每个回合都有自己的 `perf_index`
与三条负载的比值，文件末尾那个 `perf_index` 是汇总。四轮里没有一轮落在同一个值上
（同一份文件内四轮各不相同），所以**汇总值永远是某种聚合，而不是某一次测量**；
读归档的人如果只拿顶层那个数去比历史，就丢掉了"这一轮里四次测量的离散程度"这个信息——
而它恰好是判断"这个 delta 是不是噪声"唯一可用的东西。

**4）字节账。** comparison 与 raw 两层合计 2734417 字节，占 `gates/` 全部 12782988 字节的
两成以上；而它们只覆盖 69 个目录（不到 900 个目录的一成）。**证据密度极不均匀：绝大多数目录里
只有存根，少数目录里存着一整套可复算的原始读数。**

**这条口径抓不到什么。**

1. 我只核对了三个集合的包含关系与文件数，**没有把那 4 个"有 comparison 无 raw"、2 个"有 metrics
   无 comparison"的目录逐个打开**解释原因（可能是中途中断，也可能是旧口径）。
2. "四轮 perf_index 各不相同"只在样本文件上验证过，没有对 69 份逐份检查是否存在两轮相等的情形。
3. `duration_s`、`loadavg`、`provenance` 这些键我只确认存在，没有读它们的值域，也没有判断
   机器负载是否落进过可疑区间。
4. `raw.json` 单份大小几乎恒定（22901 到 23044 字节）说明它的结构固定，但我没有验证 65 份的
   数组长度是否都相等——若有 6 个读数的旧轮次，大小会略有不同，我把它当噪声放过了。
5. "两前两后"的结论只覆盖 69 份 comparison；更早的轮次（只有 metrics 没有 comparison 的那 2 份，
   或更早的裸 gate.json）用的是不是同一排布，本节没有查。
6. 我没有核对顶层 `perf_index` 到底怎么由四轮聚合（平均？取中位？还是按轮数加权），
   只确认它不是任何单轮的值。

### 7.109 938 行台账铺满 204 小时：中位间隔 624 秒，落进 10 分钟附近的只有三成半，而 `-rN` 后缀隔的是一天到八天

把 `benchmarks/ledger/` 里 938 行按 `created_at` 排好，相邻两行的间隔就是一个"这一轮离开下一轮多久"的实测值（共 937 个）。它不是契约里写的那个 10 分钟：

| 维度 | 实测 |
| --- | --- |
| 行数 | 938（`rejected` 901、`timeout` 17、`accepted` 11、`inconclusive` 9） |
| 时间跨度 | 2026-11-30T00:55:53 到 2026-12-08T13:12:14，204 小时 |
| 平均节奏 | 204 小时 938 行，每小时不到 5 行 |
| 间隔最小值 | 235 秒（`190612` 到 `191007`） |
| 间隔中位数 | 624 秒 |
| 间隔平均值 | 784 秒 |
| 间隔最大值 | 31690 秒（`030253` 到 `115004`，12-04 的 03:04 到 11:52） |

**1）10 分钟是众数，不是规则。** 把 937 个间隔分桶：小于 5 分钟 12 个、5 到 9 分钟 184 个、
9 到 11 分钟 330 个、11 到 15 分钟 210 个、15 到 21 分钟 141 个、超过 21 分钟 60 个。
落在 600 秒上下 1 分钟内的只有 334 个——**三成半**。也就是说，"每 10 分钟一轮"描述的是
**节奏的中心**，不是每一轮的实际行为：有 12 次两轮之间不到 5 分钟，也有 60 次超过 21 分钟。

**2）没有"工作时间"。** 24 个时钟小时每一个都有记录：最少的小时 32 行（9 点），最多 46 行（12 点），
其余都在 33 到 45 之间。按日历天看，9 天里每天 78 到 144 行；12-04 只覆盖到 17 个时钟小时，
就是被那个 31690 秒的空档吃掉的那一段。**这份台账证明的是"机器 7×24 在跑"，
不是"人在某个时段上班"。**

**3）超过半小时的空档有 23 个，超过一小时的只有 2 个。** 一个是 5073 秒（`001511` 到 `010139`），
另一个是上面那个 31690 秒。其余 914 个间隔都在 30 分钟以内——**中断是例外，不是常态**，
而且最长的那一次中断之后紧接着就是 `115004` 这一轮，没有补跑记录。

**4）`-rN` 后缀不是"同一轮的第二次尝试"，而是"这个名字几天前用过"。** 938 行里带后缀的 135 行
（`-r2` 109、`-r3` 22、`-r4` 4）。我把每一行的父名（去掉 `-rN` 的部分）拿去台账里找：
**135 个父名全部存在**，而 **135 个父名里没有一个自己也是带后缀的**（后缀不会叠加）。
再看时间距离：父行到后缀行的间隔最小 86110 秒（`153003` 到 `153003-r2`，约一天）、
中位 258915 秒（约三天）、最大 691026 秒（`101004` 到 `101004-r2`，约八天）。
**所以 `-r2` 记的是"这个 HHMMSS 今天又被抽到了，而几天前那个同名目录还在"**，
不是"刚才那轮失败了再来一次"。135 个后缀行里 132 个是 `rejected`、3 个 `timeout`。

**5）11 个 accepted 全挤在前四天。** 按时间顺序：`20261130-004831`（11-30 00:55）、`011820`（01:41）、
`031005`（03:24）、`040006`（04:12）、`042006`（04:33）、`044012`（04:49）、`081008`（08:20）、
`172002`（17:26）、`082254`（12-02 08:57）、`091641`（12-02 09:58）、`033005`（12-03 03:37）。
**12-03 03:37 之后再没有一轮被接受**，之后 5 天的 500 多行全是 `rejected`/`timeout`/`inconclusive`。
这与"性能车道已全部关闭"是同一件事的两个视角：台账的接受分布本身就画出了车道关闭的时刻。

**这条口径抓不到什么。**

1. `created_at` 是**写完台账那一刻**的时间，不是这一轮开始的时间；间隔里混着轮次耗时与
   排队/等待，我没有把它拆成"跑了多久"和"闲了多久"。
2. 937 个间隔只在台账行之间计算：**没有讨论那些从未写下台账的轮次**（跳过、崩溃、被锁挡住），
   所以"最长中断 31690 秒"是"两次记账之间的最大值"，不是"机器真的空了这么久"。
3. 分桶的边界（5/9/11/15/21 分钟）是我选的，换一组边界会改变各桶计数，但不会改变三成半这个结论。
4. 24 个小时桶的计数只说明行数分布；我只顺手核到这 938 行恰好落在 938 个不同的分钟上，
   并没有检查是否存在跨小时的重复 `HHMM` 前缀。
5. 父行到后缀行的距离只用了 `created_at` 两个时间戳，没有核对父行的分支是否真的被后缀行复用，
   也没有读 `cycle_guard` 当年写后缀的具体判定（只知道它会避开已存在的目录与分支）。
6. `timeout` 17 行的时间分布（12-03 到 12-07，且常成对出现）本节只列了数字，没有逐对解释
   为什么超时之后紧跟一次新的同名轮次。

### 7.110 34 个模块 5983 行：测试直接 import 25 个，传递能走到 30 个，剩下 4 个从来没出现在一条 import 语句里

`mini_vllm/` 下 34 个 `.py`（含 5 个包 `__init__`），合计 5983 行。我用 AST 把每个文件的
`import` / `from ... import` 解析成模块名（含相对导入），再以 `tests/` 里所有 import 语句为起点
做一次闭包，看引擎的哪些部分"能被 pytest 走到"：

| 可达性 | 模块数 | 说明 |
| --- | --- | --- |
| 测试直接 import | 25 | 最大的是 `engine.model_runner`（812 行）与 `server.api_server`（735 行） |
| 只靠传递可达 | 5 | `engine.llm_engine`、`layers.layernorm`、`layers.rotary_embedding`、`layers.activation`、`models.llama` |
| 任何 import 语句都没提到 | 4 | `__main__`（8 行）、`engine/__init__`、`server/__init__`、`server/cli`（139 行） |
| 合计 | 34 | 测试可达 30，占 34 个里的 30 个 |

**1）那 5 个"传递可达"是被模型定义捎进去的。** `layernorm`、`rotary_embedding`、`activation`
三个只在 `mini_vllm/models/qwen3.py` 里被 import，而 `qwen3` 被测试直接 import——所以它们算"可达"，
但**没有任何一个测试文件点名它们**。同理 `llm_engine` 由 `async_engine.py` 与 `mini_vllm/__init__.py`
引出，`llama` 由 `models/__init__.py` 引出。**"可达"的含义是"import 链能到"，不是"有测试盯着它"。**

**2）`server/cli.py` 的 139 行没有任何测试 import 它。** 它在本仓只出现在两处：
`pyproject.toml:29` 的 console script 声明（`mini-vllm = "mini_vllm.server.cli:main"`），
以及 `tests/test_check_evidence_ci_harness_claims.py:26` 里的一行**字符串**（同一个测试的 `:101`
还拿 `mini_vllm.server.gone:main` 当反例）。**也就是说：这道 139 行的命令行入口，
在测试里是一个被断言其形状的字符串，而不是一个被导入、被调用的模块。**

**3）治理脚本对引擎是零 import。** 以 `scripts/` 为起点做同一闭包，命中 `mini_vllm.*` 的模块数是 **0**。
`scripts/` 里出现的 `mini_vllm/...` 全是**路径字符串**（`check_evidence.py:184` 的说明、
`:10734` 的 `A116_ROOTS` 元组、`:10738` 到 `:10740` 的 A117 三个常量），不是 import。
**这条边为零是结构性的：记账与门禁只读产物，不 import 被测代码，所以治理层自己的 bug
永远不会被"引擎的单元测试"抓到，反过来也一样。**

**4）反向包含成立：benchmarks 能 import 到的 27 个模块，全在测试可达的 30 个里。**
我用同样办法从 `benchmarks/` 起算，得到 27 个模块，"只有 benchmarks 摸得到、测试摸不到"的模块
是 **0 个**。所以性能侧脚本没有利用任何测试忽略的私有入口——它和测试看的是同一个面。

**这条口径抓不到什么。**

1. 我把"可达"定义为*静态 import 语句的闭包*，**没有处理 `importlib`、`__import__`、
   `pkgutil` 这类动态导入，也没有处理 `python -m mini_vllm` 这种运行期入口**；
   `__main__` 与 `server/cli` 被判"无 import"只在这个定义下成立。
2. 包 `__init__`（`engine`、`server`）被判"没有 import 语句"是字面结论：它们的 0 行文件
   确实不含 import，但 import 子模块时它们会被**执行**，所以这不是"死代码"。
3. 我没有统计每个模块被多少个测试函数**执行到**，只统计 import 图；"可达"不等于"被断言"。
4. 相对导入的解析依赖 `__init__` 的判定，我按"当前文件是否 `__init__.py`"决定相对基准目录，
   这一条没有对 34 个文件逐个手验。
5. 5983 行是文件行数（含空行与注释），不是逻辑行；`model_runner` 的 812 行同理。
6. 我只做了 `tests/`、`benchmarks/`、`scripts/` 三个起点，**没有把 `mini_vllm` 自己的入口
   （`__init__.py`、`llm.py`、`__main__.py`）当作根**去算全仓可达集，所以"4 个无 import"不代表
   "从引擎自身入口出发也到不了"。

### 7.111 281 个门禁目录里"裁决书"就是 `no_gate.json` 的复印：两串字节一模一样，而手册写着它不是副本

把 `benchmarks/results/` 整个子树（3204 个文件、21630088 字节）按 SHA-256 去重：唯一内容 2677 份，
有 295 组内容是重复的、涉及 822 个文件，重复掉的字节 900763，占全部字节的百分之四。

**重复得最多的不是日志，而是"裁决书"。** 822 个重复文件里有 562 个是同一件事：
**281 个门禁目录里 `no_gate.json` 与 `proposals_decision.json` 是逐字节相同的两份文件。**
随手取一个：`gates/111851/` 的两份都恰好 3096 字节，解析出来是同一份 20 键的 `no_gate` 记录
（`approved_proposal`、`b8_basis`、`b8_tok_s`、`changed_files`、`decision`、…、`timed_path_untouched`），
**里面没有 `approved`、没有 `filed`、也没有 `refuted`**——那不是裁决书的形状，那是门禁记录本身。

这与本手册第 1 节的流程说明直接矛盾：那一节写的是 `docs/CYCLE_RUNBOOK.md:150`
"`proposals_decision.json` **不是 `no_gate.json` 的副本**。它是 TL 裁决记录，校验器拿它跟同目录产物对账"。
实测是：**281 个目录里它就是副本**，一字节不差。文档描述的是设计意图，归档里存的是另一回事。

**其余重复是日志的四方拷贝。** 251 个 `.log` 文件合计只有 63470 字节；其中 4 个文件名
（`baseline_server_p1.log`、`baseline_server_p2.log`、`candidate_server_p1.log`、`candidate_server_p2.log`）
各自在 **54 个不同目录**里内容完全相同——216 个文件、同一段文本。加上前面的 562 个，
822 个重复文件里的 778 个就这两类，剩下 44 个是零散的 `pytest.json` 存根之类。

**为什么重复字节只有百分之四。** 因为重复的几乎都是小文件：`no_gate` 的拷贝 3096 字节上下，
日志几百字节；而真正占体积的是 `comparison.json`（单份上万字节）、`dashboard` 的 html/js 与 `figs`
的 svg，它们每一份都独一无二。**所以"档案有一半是副本"这种说法在这里是错的：
按文件数是四分之一，按字节数只有百分之四。**

**这条口径抓不到什么。**

1. 我按 SHA-256 判"完全相同"，**没有做近似判重**：两个文件差一个时间戳就会被算成两份，
   所以"唯一内容 2677 份"是下界，不是"独立信息量"。
2. 281 这个数只统计了**同一目录内**这两份文件相同；跨目录的 `no_gate.json` 互相同不相同，
   我在这次统计里没有单独分组。
3. 那 281 个目录里 `proposals_decision.json` 是谁写出来的、为什么写成副本，我没有从 git 历史里定位；
   只知道它的形状与 `:150` 的描述不符。
4. 日志的 54 个目录我只核了文件名与内容相同，**没有读日志正文**，所以不知道那 54 轮是不是
   都跑了同一份基线/候选（还是复制错了）。
5. 3204 个文件里含 `.pyc`、`.html`、`.svg` 等派生物；把它们算进"档案字节"是我的选择，
   如果只算 `.json`，重复比例会变。
6. "百分之四"是四舍五入的整句表述，精确值是 900763 除以 21630088，我没有在文里写出小数。

### 7.112 11 个版本快照都是 6 个文件：总量长了近 25 倍，长的几乎全是 `dashboard.html` 那一张页面

`benchmarks/results/versions/` 下 11 个快照目录，**每一个都恰好 6 个文件**，名字也固定：
`dashboard.html`、`ledger.jsonl`、`trend.json`、`manifest.json`、`metrics.csv`、`README.md`。
从 v001 到 v011 的字节账：

| 版本 | 总字节 | `dashboard.html` | 占全目录 |
| --- | --- | --- | --- |
| v001 | 38906 | 30117 | 77% |
| v003 | 80865 | 69827 | 86% |
| v007 | 169825 | 153736 | 90% |
| v009 | 675917 | 624329 | 92% |
| v011 | 961032 | 891611 | 92% |

**1）总量涨了近 25 倍，其中页面涨了近 30 倍。** 38906 到 961032，而 `dashboard.html` 自己
从 30117 涨到 891611。它的占比一路从七成七升到九成二——**所谓"版本快照越来越大"，
本质上就是这一张自包含的 HTML 越来越大**（脚本、样式、每一轮的明细都内嵌在同一份文件里）。

**2）真正"记事实"的那几个文件几乎没长。** `ledger.jsonl` 从 5841 到 10218，峰值也只有 13780（v008）；
它是被截取的账本切片，不是全量台账。`metrics.csv` **11 个版本里都是 263 或 264 字节**——
一成不变。`README.md` 从 1223 到 1380，`manifest.json` 在 1131 到 1267 之间，
**而且 v011 的 1131 比 v001 的 1148 还小**。`trend.json` 是第二个会长的：314 到 56428。

**3）所以"快照"承载的信息与它的体积不成比例。** 如果把这 11 个目录按字节排序，
最"重"的 v011 里九成二是那张页面；把页面去掉，v011 只剩七万字节上下，
和 v003 的全部体量相当。**若要长期保存"每一轮的证据"，需要留的是 ledger 切片与 trend，
不是那张每天重画一遍的看板。**

**这条口径抓不到什么。**

1. 我只统计了**文件字节**，没有解析 `dashboard.html` 内部的结构（多少行 JS、多少条内嵌记录、
   压缩与否），所以"页面在长"是字节层面的结论，不是内容层面的解释。
2. 6 个文件名的固定性只在 11 个目录上验证；更早或以后的版本是否还带第 7 个文件，本节没有查。
3. `ledger.jsonl` 的"被截取"是根据它的大小与全量台账的规模对比推断的，
   我没有读它的首尾行去确认截取规则。
4. `metrics.csv` 恒为 263 或 264 字节，可能是只有表头、也可能只有一行；
   我没有打开确认它到底装了几个数。
5. 版本总量与"累计 perf"没有关系：v009 到 v010 总量只多 12205 字节，但那是两个不同的接受版本，
   本节没有把体积和成绩做关联。
6. "近 25 倍"与"近 30 倍"是整句表述，精确比值我没有在文里写出小数。

### 7.113 1842 个提交里 19 个是 merge：4 个的标题看不出来，主线 1809 个提交里有 33 个藏在 merge 后面

`prerelease` 上 1842 个提交，`git rev-list --merges` 数出 **19 个 merge**（约百分之一）；
`--first-parent` 数出 **1809 个**。两个数一减，**33 个提交是"从分支上带进来"的**——
19 个 merge 加 14 个只挂在第二个父上的普通提交。换句话说：**只看主线提交日志，会漏掉 33 个提交，
而其中 19 个是"这一轮怎么进的主线"的唯一凭证。**

**1）19 个 merge 里有 4 个标题里没有"merge"。** 其余 15 个的标题要么以 `merge` 开头
（`merge(prerelease):`、`merge(bench):`、`merge(154905):`…），要么写成
`cycle 082254: merge accepted call-site rewrite`。剩下 4 个是：
`3015d8a4 fix(loader): resolve the packed projection destination before copying`、
`db738378 fix(sampling): advance the per-row sampler seed with the completion index`、
`3059ac52 perf(gemm): activate 4 column panels for the 622MB LM head (gate 040006, perf_index=1.057)`、
`69223823 perf(linear): pad batch-1 decode to M=2 for the parallel GEMM kernel`。
**它们都是 merge 提交，但标题长得像普通修复或普通性能提交**——按"grep merge"去找合入记录，会少算这 4 个。

**2）19 个里只有 9 个的标题点到了 11 个 accepted 版本中的某一个。** 这 9 个标题各带一个
接受的 run id 与 `perf_index`：`031005`（1.278）、`033005`（1.0995）、`040006`（1.057）、
`042006`（1.046）、`044012`（1.115）、`081008`（1.035）、`091641`（1.1659）、`172002`（1.0436）、
`082254`（1.0480）。另外 10 个 merge 与"过门禁"无关：两个是被拒轮次（`163446`、`161911`）、
三个是校验器/规则的落地（`154905`、`160658`、`153348`，标题里明写 "no perf claim"）、
以及上面那 4 个"看不出是 merge"的修复/性能提交。

**3）还有 2 个 accepted 版本在 merge 标题里根本找不到。** 11 个接受的 run id 是
`20261130-004831`、`011820`、`031005`、`040006`、`042006`、`044012`、`081008`、`172002`、`082254`、
`091641`、`033005`。前两个（v001 与 v002 的来处）在全部提交信息里搜不到任何 merge 提法——
用 `git log --grep` 找这两个 id，命中的全是后来写手册时提到它们的文档提交。
**所以"每个接受版本都有一次 `--no-ff` 合入"这句话在最早两个版本上不成立**：那时还没有这条习惯。

**4）第二个父通常是一个 `wip(...)` 分支头。** 逐个看第二个父的标题：`wip(threads): E1 wide=long-single-sequence`、
`wip(gemm): skip M=1 padding on the decode panel path`、`bench(112435): ledger + dashboard`……
这些是施工分支上的提交，**它们不在主线上，只能顺着 merge 的第二个父摸到**。
这也是为什么"1842 个提交"与"1809 个提交"之间的 33 个差额，全部要从 merge 提交进去找。

**这条口径抓不到什么。**

1. "19 个 merge"是 `--merges` 的字面口径，**我没有处理 squash 合入**：如果某一轮是用 squash
   压成单提交落的主线，它在提交图里根本不长成 merge，这条统计看不见它。
2. 4 个"标题没有 merge"是我按标题字符串判断的，**没有读它们的 `Merge:` 或 commit body**；
   标题之外是否有说明，本节没核。
3. "9 个标题点到 accepted 版本"只比对了 run id 字符串，**没有验证被 merge 的那棵树是否就是
   该 run 的候选树**（树哈希没算）。
4. 前两个 accepted 版本"没有 merge"只说明没有提交信息提到它们，**不能排除当时的合入也是
   `--no-ff`、只是标题没写 id**。
5. 14 个"只挂在第二个父上"的普通提交，我没有逐个列出它们的标题与作用。
6. 1809 与 1842 都取自当前 `prerelease` 的提交图；`main` 上的历史是否同形，本节没有比较。

### 7.114 805 份 `no_gate` 的 `changed_files`：最常被改的是检查器自己（339 份），74 份改的是引擎代码，500 条路径 git 根本不会收

`no_gate.json` 里有一张"这轮动了哪些文件"的清单。把所有 805 份带 `changed_files` 的记录合起来：
**5534 条记录，单份最少 0 条、最多 26 条**。按路径前缀分：

| 前缀 | 条数 | 涉及记录数 |
| --- | --- | --- |
| `benchmarks/` | 3560 | — |
| `tests/` | 527 | 495 |
| `.orchestrator/` | 500 | 432 |
| `scripts/` | 420 | 403 |
| `docs/` | 236 | 206 |
| `README.md` | 201 | 201 |
| `mini_vllm/` | 90 | 74 |
| `benchmarks/golden/` | 0 | 0 |

**1）被"改"得最多的单个文件是检查器自己。** `scripts/check_evidence.py` 出现在 **339 份**记录的清单里；
其次是 `README.md`（201 份）、`docs/CYCLE_RUNBOOK.md`（82 份）、
`benchmarks/results/dashboard/live.html`（61 份）、`benchmarks/results/PERF_TREND.md` 与
`benchmarks/results/dashboard/dashboard.json`（各 60 份）。**这个仓里"每轮都动一点"的东西，
不是引擎，而是"记账与看板"这一层。**

**2）500 条路径是 git 永远收不到的。** 432 份记录（占 805 份的一半多）把自己这轮的提案文件
（`.orchestrator/proposals/<run>/proposals.json`、`agent1.json`）写进了改动清单。
把这些路径交给 `git check-ignore`，全部命中 `.gitignore:10:.orchestrator/`；
4042 条不同的路径里有 500 条属于这一类。**也就是说：这份清单不是"提交清单"，
而是"这一轮碰过的所有东西"，其中相当一部分按设计就不进提交。** 另外，这 500 条里有 **8 条在磁盘上已经不存在**。

**3）`no_gate` 不等于"没改代码"。** 74 份记录的清单里有 `mini_vllm/` 下的文件
（`server/api_server.py`、`layers/sampler.py`、`utils/detokenizer.py`、`engine/block_manager.py` …）。
逐份看这 74 份：`decision` 全是 `rejected`、`kind` 全是 `no_gate`、`perf_index` 全是 `1.0`，
70 多份的 `passed` 是 false，理由写明这是"不在这条计时路径上的正确性落地"或"修一个上一轮引入的回归"。
**所以 `no_gate` 的准确含义是"这一轮没有烧门禁"，而不是"这一轮没碰引擎"。**

**4）`benchmarks/golden/` 一次都没出现过。** 5534 条记录里没有一条指向 `benchmarks/golden/`——
这与"golden 从落盘起一个字节没改过"是同一件事的两个证据面（见 §7.104）。

**这条口径抓不到什么。**

1. `changed_files` 是**自述**：我没有拿它跟每一轮的 `git diff` 逐条对账，
   所以"写了 26 条"不等于"真的改了 26 个文件"，"写了 0 条"也不等于什么都没动。
2. 805 份是"带 `changed_files` 这个键的 `no_gate.json`"，**没有这个键的更早记录不在样本内**，
   所以 5534 条是全量记录的下界。
3. `.orchestrator` 那 500 条只核了 `git check-ignore` 命中与"8 条已不在盘上"，
   **没有解释为什么清单会写进已经删掉的文件**（可能是先写清单后清理）。
4. "74 份改了引擎"只按路径前缀判断，我没有读这 74 个 diff 去确认改动是否真的落在
   `mini_vllm/` 的语义上，也没有确认它们后来是否被别的轮次补上了门禁。
5. `benchmarks/` 的 3560 条里绝大多数是门禁产物路径，**我没有把它再细分成"产物"与"脚本"**，
   所以"检查器出现 339 次"是文件级的，不是目录级的。
6. 前缀统计按第一段路径切分，`README.md` 这类根目录文件被当成一个"前缀"，
   与目录前缀不可直接比较。

### 7.115 用例数量的三层口径：4271 个 `def test_` → 4490 个 node id，276 个来自 57 个 parametrize 函数

§7.72 已经量过「430 个模块收 4490 个用例」，但没拆开**用例是怎么变多的**，也没查过**有没有用例被静默跳过**。
这两件事直接决定「pytest 全绿」这句话的分量，所以单独测一遍。测试目录里只有一层 `.py`：

| 观测项 | 实测 |
| --- | --- |
| `tests/` 下 `.py` 文件 | 433 |
| 收集到用例的模块 | 430 |
| 0 用例的模块 | 3（`conftest.py`、`__init__.py`、`tiny_model.py`） |
| `def test_` 定义行 | 4271 |
| 收集到的 node id | 4490 |
| 其中带 `[参数]` 后缀 | 276 |
| 不带后缀（一函数一用例） | 4214 |
| `pytest.mark.parametrize` 装饰器 | 61 个，分布在 40 个文件 |
| 真正产生多用例的文件 | 39 |
| `pytest.mark.skipif` | 3 个，分布在 2 个文件 |
| `pytest.mark.skip` / `pytest.mark.xfail` | 0 / 0 |

**4271 与 4490 的差额正好来自参数化**：4214 个函数各收 1 条，57 个函数被参数化后共收 276 条
（多出 219 条），4214 + 57 = 4271，4271 + 219 = 4490，两个方向都对得上。第 40 个提到 `parametrize`
的文件是 `tests/test_check_evidence_new_test_names.py`，它在 `tests/test_check_evidence_new_test_names.py:48`
的用例名里带这个词（`test_parametrize_suffix_is_stripped`），本身并没有装饰器，所以 61 个装饰器落在
39 个文件里。

**参数化最重的几个函数**（同一函数展开出的用例数）：

- `tests/test_sampling_params_finite.py` 的 `test_counts_must_be_plain_integers` 收 **12** 条：
  `tests/test_sampling_params_finite.py:71` 和 `:72` 叠了两层装饰器（3 个字段 × 4 个坏值）；
- 另有 4 个函数各收 9 条：`test_non_finite_float_fields_are_refused_by_name`、
  `test_non_finite_counts_are_refused_before_any_comparison`（同在 `test_sampling_params_finite.py`），
  以及 `tests/test_ledger_g4_structural.py` 的 `test_replay_real_comparison_stays_true`、
  `tests/test_ledger_g1_zero_collection.py` 的 `test_real_counts_still_answer_both_ways`、
  `tests/test_ledger_g1_gate.py` 的 `test_tests_passed_is_tri_state`。

**每个模块的用例数**：最少 1（只有 2 个这样的模块：`tests/test_chat_prompt_length_guard.py`、
`tests/test_scheduler_tail_preempt.py`），中位数 9，最多 86（`tests/test_make_report.py`）。
所以「文件数」完全不等于「覆盖密度」，用例集中在大文件上。

**3 个 skipif 在本机全部不成立**，也就是这 3 条今天真的跑了：

- `tests/test_live_dashboard.py:34` 把 `NODE` 定义成 `shutil.which("node")`，`:82` 与 `:244` 两个用例
  在 `NODE is None` 时跳过；本机 `node` 在 PATH 上（v24.22.3），条件为假；
- `tests/test_kv_mirror_budget.py:258` 在 `_gate_config_path() is None` 时跳过，该函数在 `:149-153`
  逐个探测候选路径；本机 `/data/home/lucasbai/models/Qwen3-0.6B/config.json` 存在，条件为假。

实测方式是把这 5 条（3 个 skipif 所在用例 + 同文件另 2 条）挑出来跑一遍：**5 passed，0 skipped**。
收集期的告警只有 1 条（第三方 `fastapi` testclient 的 Starlette 弃用告警），与每轮 `pytest.json`
里写的 `1 warning` 一致。

`pyproject.toml:34-36` 只定了三件事：`testpaths = ["tests"]`、`filterwarnings = ["ignore::DeprecationWarning"]`，
没有任何 `markers` 声明或 `addopts`，所以 skip/xfail 完全是各用例自带的，没有全局开关。

**这条口径抓不到什么**：

1. `--collect-only` 不跑 setup，skipif 的判定发生在真正执行时；本机 5 条实测全跑了，但换到没装 node
   的机器上，`test_live_dashboard.py` 那 2 条会**静默变 skip**，「4490 passed」就只剩 4488 条真跑。
2. `def test_` 只按行首（顶格或 4 空格缩进）统计；类内方法、`async def`、生成式测试会漏计，
   所以 4271 是下界，权威数字只能是收集数 4490。
3. 「带 `[` 后缀」是我的参数化判据：有 4 条 id 的方括号内部还含冒号，计数不受影响，但说明
   node id 文本不能当稳定键用（截断位置一变，计数就变）。
4. 61 个装饰器对 57 个函数：叠两层算一个函数（`test_sampling_params_finite.py:71-72`），
   而「装饰器数」这个分母在别处常被当成参数化用例数，会高估。
5. 430 个模块里有 2 个是单用例模块、中位数 9 —— 「模块数」不能当覆盖面，真正的分母是 4490 条 id。
6. `filterwarnings` 只吞 `DeprecationWarning` 类别，收集期仍会打印第三方告警；这类告警不影响
   exit code，pytest 依然算绿，所以「0 failed」不代表「0 告警」。

### 7.116 954 个本地分支：337 个的提交已全在 prerelease 里，617 个各自挂着 1–5 个互不共享的提交

§7.103 量的是那份 12 月 3 日的分支盘点快照，并明确写着「未落地提交、ahead>0 的分支今天未统计」。
这一节把那些格子补上：对每个本地分支的 tip 跑一次「相对 `prerelease` 还差几个提交」。

**1）分支总数与 tip 去重。**

| 观测项 | 实测 |
| --- | --- |
| 本地分支（`refs/heads`） | 954 |
| 其中 `bench-dev-improved-*` | 950 |
| 非周期分支 | 4（`main`、`prerelease`、`dash-live-cycles`、`attn-kv-015004-backup`） |
| 去重后的 tip sha | 946 |
| 被 2 个以上分支共用的 tip | 7 个 sha（其中 `f4dec17a` 被 3 个分支共用，就是当前 `prerelease` 的 tip） |
| 远端分支（`refs/remotes/origin`） | 386 |

954 个分支只落在 946 个 tip 上，多出来的 8 个是「两个名字指同一个提交」；其中 3 个名字直接指着
`prerelease` 当轮的那个提交，说明「分支」在收尾时未必被删，命名与提交早就脱钩了。

**2）相对 `prerelease` 的 ahead 分布（`git rev-list --count <tip> ^prerelease`）。**

| ahead | 分支数 |
| --- | --- |
| 0 | 337 |
| 1 | 216 |
| 2 | 388 |
| 3 | 12 |
| 5 | 1 |

最大值只有 **5**，ahead>0 的 617 个分支中位数是 2、均值 1.7。也就是说没有任何分支是「攒了几十轮
的大杂烩」：每个分支最多比 `prerelease` 多 5 个提交，一轮一分支的纪律在数据上是成立的，代价是
分支名字越攒越多（954 个名字只为 1033 个未落地提交服务）。

**3）这 1033 个未落地提交，一个都不被两个分支共享。**

`git rev-list --count --branches ^prerelease` 得 **1033**，而逐分支相加也正好是 1033 —— 两个数相等
意味着**并集没有交集**：每个未落地提交只被一个分支触达。「逐分支 1+2+2+… 求和等于并集」是我这次
唯一的交叉校验，它替代不了按内容去重（同内容不同 sha 会重复计），但足以否定「分支之间互为副本、
可以合并清理」这个直觉。

**4）这些提交的日期与主题分布。**

按作者日期看，1033 个提交分布在 8 天里：11-30 有 71 个、12-01 有 43 个、12-02 有 128 个、
12-03 有 170 个、12-04 有 184 个、12-05 有 279 个、12-06 有 148 个、12-07 只剩 10 个。
12-05 是峰值（279 个未落地提交），此后两天陡降 —— 与随后「所有性能车道关闭、每轮只写文档」
的节奏吻合：不施工就没有新提交留在分支上。

主题首词最多的是 `bench` 270 个、`cycle` 179 个、`wip` 114 个、`check_evidence` 103 个、
`evidence` 81 个、`docs` 56 个、`fix` 51 个、`check` 45 个、`publish` 15 个、`perf` 15 个；
其余 80 多个首词各出现 1–13 次（`bookkeeping` 13、`test` 9、`chore` 8、`gate` 5、`feat` 5 …）。
`wip` 与 `bench` 两类合计 384 个，占近四成：这些提交的标题本身就不承诺「可合入」。

**5）11 个 accepted 周期对应的分支几乎全是 ahead=0。**

accepted 周期的分支共 12 条（`042006` 与 `172002` 各多一条 `-r2`），其中 11 条 ahead 恰为 0，
说明它们的提交确实全在 `prerelease` 里。唯一例外是 `bench-dev-improved-172002-r2-agent1`：
ahead=2，即 accepted 的 v008 走的是 `172002`，而它的 `-r2` 兄弟分支还挂着 2 个永远没进主线的提交。
另外两个非周期分支里，`dash-live-cycles` ahead=0，`attn-kv-015004-backup` ahead=1。

**这条口径抓不到什么**：

1. `^prerelease` 比的是**本地** `prerelease`。本轮开工时它指向 `f4dec17a`，与上一轮 push 的 HEAD 一致；
   若别处已经推进而本地没 fetch，ahead 会整体偏大。
2. 「每个提交只被一个分支触达」只走本地 `refs/heads`；同名远端分支、tag、reflog 里的提交不在统计内，
   所以它能否定「本地互为副本」，不能否定「远端已有一份」。
3. ahead=0 只说明「这个 tip 的全部历史都已在 `prerelease` 里」，不说明这条分支做过有用的事：
   337 条里有 3 条就是直接指着 `prerelease` 的 tip。
4. 日期取的是未落地提交的**作者日期**，不是分支创建时间；一条 12-02 建的分支完全可以挂着 12-06 的提交。
5. 主题首词是我按第一个空格切的，`wip(attn):` 这类带括号的算进 `wip`，`A308:` 这类纯 id 开头的
   会散成 80 多个单例，所以「其余各 1–13 次」是长尾而不是分类。
6. 954 这个数含 `main`、`prerelease` 两个引用本身与 2 条探索分支；讲「周期分支」时正确的分母是 950，
   而不是 954。

### 7.117 35 处写盘落在 14 个文件里：检查器一处不写，发布器自己一处不写，能改 golden 的脚本没人调用

「只有 prerelease 才有产物」「golden 不许动」这两条纪律，最终要落在「谁的代码里有写操作」上。
我对 `scripts/` 与 `benchmarks/` 下全部 20 个 `.py` 做了一次 AST 写盘点普查，只认四类：`write_text`、
`write_bytes`、`savefig`、`to_csv`／`to_json`／`savetxt`，以及 `open(..., "w")` 和模块级的
`os.replace`、`shutil.copy*`、`json.dump`。

| 观测项 | 实测 |
| --- | --- |
| 扫描的模块 | 20（`scripts/` 10 个 + `benchmarks/` 10 个） |
| 写盘点 | 35 |
| 有写盘点的模块 | 14 |
| 一处不写的模块 | 6（其中 2 个是 `__init__.py`） |
| 写入方式 | `write_text` 32，`open` 写模式 1，`os.replace` 1，`shutil.copyfile` 1 |
| 写目标是字符串字面量的 | 0 |

写盘最集中的四个文件是 `scripts/version_snapshot.py`（8 处）、`scripts/gate_registry.py`（4 处）、
`benchmarks/make_live_cycles.py`（4 处）、`scripts/run_gate.py`（3 处）；`benchmarks/make_trend.py`
3 处，`scripts/record_ledger.py`、`benchmarks/bench_cpu.py`、`benchmarks/make_dashboard.py`、
`benchmarks/make_report.py` 各 2 处，其余 5 个文件（`scripts/cycle_guard.py`、`benchmarks/bench_gate.py`、
`benchmarks/check_accuracy.py`、`benchmarks/make_golden.py`、`benchmarks/make_live_dashboard.py`）各 1 处。

**1）两个「只读」的名号是对的。** `scripts/check_evidence.py` 有 0 处写盘 —— 这个 1.4 MB 的检查器
只读产物、只打 WARN/ERROR，从不改仓库状态。`scripts/prelease_publish.py` 自己也是 0 处写盘：
它把 `scripts/version_snapshot.py` 当模块 import 进来（`scripts/prelease_publish.py:60`），
版本快照由对方的 8 处写盘完成；`--check` 模式下它把 `benchmarks/make_dashboard.py`、
`benchmarks/make_live_dashboard.py`、`benchmarks/make_live_cycles.py`、`benchmarks/make_trend.py`
一律 shell 到临时目录（`scripts/prelease_publish.py:237`、`:271`、`:320`）再比对，所以「检查」不会
顺手改产物。

**2）35 处写盘点没有一个写目标是字面量。** 全部是变量或 f-string 拼出来的路径（15 处直接是
`(...).write_text(...)` 的链式调用），这意味着**没法用「谁写了 benchmarks/golden」这种字符串搜索
来审计 golden 的安全性**。能写 golden 的只有 `benchmarks/make_golden.py:175` 那一处
`out.write_text(...)`，目标来自 `--out` 参数（默认值在 `benchmarks/make_golden.py:96` 指向
`benchmarks/golden/golden.json`）。

**3）而 make_golden 没有任何调用者。** 在 `scripts/`、`benchmarks/`、`tests/` 里搜 `make_golden`，
只命中它自己的 docstring（`benchmarks/make_golden.py:9` 的用法示例），`.github/` 下 0 命中。
也就是说：能重写 golden 的那一处写盘，既不在门禁路径上，也不在发布路径上，更不在测试里，
唯一入口是人手敲命令。它自己还有一道护栏——目标已存在且没给 `--force` 时直接退出
（`benchmarks/make_golden.py:105-107`），所以「误跑一次就覆盖 golden」这条路被堵住了，
除非显式要求重建基线。

**4）写盘以整体覆盖为主，只有 1 处原子改名。** 32 处 `write_text` 是「先拼好字符串、直接覆盖目标」，
`os.replace` 只有 1 处、`shutil.copyfile` 1 处。写一半被打断会留下半截文件，这是这套工具链的
真实脆弱点；它被接受的代价是这些目标都在 `benchmarks/results/` 下，下一轮重跑会整份重写。

**这条口径抓不到什么**：

1. AST 只认上面列的几种写法。`print(..., file=handle)`、子进程里的 shell 重定向（`>`）、
   `git` 与 `node` 自己写的文件、`fig.savefig` 之外的绘图库调用，全都不在这 35 处里。
2. 「发布器 0 处写盘」只描述它**自己的模块体**：它 import 的 `version_snapshot.py` 照样写 8 处，
   所以「0」是代码位置，不是因果 —— 发布这一动作确实会写盘。
3. 15 处链式 `write_text` 的目标路径静态不可知，所以「没人写 golden」这个结论靠的是
   「没人调用 make_golden」，而不是「没有指向 golden 的写盘代码」；两条论证不等价。
4. `make_golden` 零调用者是 grep 的结论。人手在 shell 里跑它仍然会重写，护栏只是
   「存在即拒绝 + 要求 `--force`」，不校验 `--out` 是否落在 `benchmarks/golden/` 目录内。
5. 分母 20 里含 `scripts/__init__.py`、`benchmarks/__init__.py` 两个空文件；按「有逻辑的模块」算，
   分母是 18，写盘覆盖是 14/18 而不是 14/20。
6. 35 这个数只说明「代码里有几处写调用」，不说明一次发布实际写了几份文件：
   `version_snapshot` 的 8 处写盘在 accepted 轮里一次会产出 6 份快照文件，数量对不上是正常的。

### 7.118 17 个模块共 76 个命令行开关，其中 33 个在 docs 里一次都没出现：连 `no-figs`、`push` 这种能改行为的也在内

每天的指令都是「跑这条命令」，但没人清点过这些命令的开关表面。我对 20 个模块的 `add_argument`
调用做了一次 AST 普查，再把 76 个开关逐个丢进 `docs/` 全文里搜。

| 观测项 | 实测 |
| --- | --- |
| 扫描的模块 | 20 |
| 带 `add_argument` 的模块 | 17 |
| 去重后的开关 | 76 |
| 开关出现次数（含别名重复） | 111 |
| 带 `default=` 的参数 | 82 |
| 带 `action=` 的参数 | 22 |
| 带 `type=` 的参数 | 25 |
| `required=True` 的参数 | 8 |
| 带 `choices=` 的参数 | 1 |
| `docs/` 里从未出现的开关 | 33 |
| `docs/` 里出现、但没有解析器认领的 token | 22 |

**1）开关集中在少数几个模块。** 每个模块定义的开关数：`scripts/run_gate.py` 20 个、
`benchmarks/bench_cpu.py` 15 个、`benchmarks/bench_gate.py` 11 个、`scripts/record_ledger.py` 11 个、
`scripts/prelease_publish.py` 9 个、`benchmarks/check_accuracy.py` 8 个、
`benchmarks/make_dashboard.py` 6 个、`scripts/version_snapshot.py` 6 个；剩下 9 个模块各 1–5 个。
被多个模块共用的开关里，`--run-id` 被 6 个模块认领，`--out-dir`、`--model`、`--out`、`--threads`
各被 5 个认领 —— 同一个名字在不同模块里含义相近但实现各写一遍。

**2）33 个开关在 `docs/` 全文里搜不到。** 按用途分三堆：

- **13 个能改发布/门禁行为的**：`--commit`、`--push`、`--latest`、`--dry-run`、`--backfill`、
  `--refresh-dashboards`、`--no-figs`、`--no-trend`、`--no-registry`、`--no-dashboard`、
  `--keep-servers`、`--cooldown`、`--message`。这几个不是内部细节：`--no-registry` 会跳过注册表更新，
  `--keep-servers` 会留下没关的进程，`--push` 直接对外推。
- **9 个引擎旋钮**，全部属于 `benchmarks/bench_cpu.py`：设备与精度、端口、`--max-model-len`、
  `--max-num-seqs`、`--max-num-batched-tokens`、KV 块尺寸与块数、静默。改这些等于改压测口径，
  而手册里对它们的唯一约束是「不许降精度」，没有一处写它们存在。
- **11 个目录与文本参数**：输出目录、`--out-json`、`--out-md`、gate/ledger/versions 三个目录根、
  `--root`、`--tag`、`--model-sha`、`--title`、`--subtitle`。

**3）反方向也有 22 个 token 没有解析器认领。** `docs/` 里一共出现 65 个去重的 `--xxx` token，
其中 22 个在任何 `add_argument` 里都不存在：16 个是 git 自己的开关（`--no-ff`、`--ff-only`、
`--first-parent`、`--merges`、`--porcelain` 之类），3 个是 pytest 的（`--collect-only`、`--durations`、
`--grep`），剩下 3 个是手册正文里的记号 —— 引用检查器的占位符 `--flag`、描述「不加某选项」语义的
`--no-gate`、以及一次钉核实验的名字 `--pin`。**所以「docs 提到 43 个真开关」这个说法不能反过来说成
「docs 有 65 个开关」**：多出来的两成是别的工具的语法。

**4）`required=True` 只有 8 个**，111 个参数里有 82 个带默认值：工具链默认能无参跑起来（或者以
环境变量兜底），所以「漏传参数」不会立刻报错，而是悄悄用默认值 —— 这比缺文档更危险。

**这条口径抓不到什么**：

1. `add_argument` 只数显式调用。用 `argparse.ArgumentParser(add_help=False)` 再手工 `parse_known_args`
   拼出来的、或从配置文件读的键，全都不在 76 里。
2. 「docs 里没出现」是在 `docs/` 目录内搜字面 token；同名开关写在脚本的 `--help` 里、
   写在仓库根目录的 `README.md` 里、或写在脚本的帮助文本里，都不算。
3. 我把 `-x` 与 `--long` 两个 token 都记进 111，所以「76 个开关」是按 token 去重的，
   一个 `-o`／`--out` 双写会算 2 次。
4. 22 个未认领 token 里 16 个是 git、3 个是 pytest，这个分类是我按已知 git/pytest 语法手工判的，
   不是从任何清单里查的；真正的第三方 token 只能人工核对。
5. 「`required=True` 只有 8 个」不说明其余 103 个都有合理默认值：有的默认值是 `None`，
   后面靠 `or die()` 兜底，静态计数看不出来。
6. 这次普查只覆盖 `scripts/` 与 `benchmarks/` 下 20 个 `.py`；`tests/` 里的开关、
   `pyproject.toml` 的 console script 入口参数都没算。

### 7.119 16 处 git 调用背后是 9 份手写包装：3 处没有超时，失败语义分三种，超时值从 5 秒到 300 秒

工具链对外部世界的全部依赖只有少数几条命令，但它们不是收在一个地方，而是每个模块自己包一遍。
对 20 个模块做 AST 普查，`subprocess.run`／`Popen` 一共 **22 处**，落在 10 个模块里：

| 模块 | 调用点 |
| --- | --- |
| `scripts/check_evidence.py` | 9 |
| `scripts/run_gate.py` | 4 |
| `benchmarks/bench_cpu.py` | 2 |
| `scripts/check_release_state.py`、`scripts/cycle_guard.py`、`scripts/prelease_publish.py` | 各 1 |
| `benchmarks/bench_gate.py`、`benchmarks/check_accuracy.py`、`benchmarks/make_dashboard.py`、`benchmarks/make_golden.py` | 各 1 |

按调用对象分：**16 处跑 git**，1 处跑 `sha256sum`（`scripts/run_gate.py:588`），1 处跑一次 pytest
收集（`scripts/check_evidence.py:27129`），4 处是运行时才拼出来的命令（起推理服务的长驻进程、
调子脚本、以及发布器的通用 `run()`）。

**1）16 处 git 调用不是 16 份实现，而是 9 份包装、三种签名、三种失败语义。**

| 包装 | 签名 | 失败时 | 超时 |
| --- | --- | --- | --- |
| `scripts/cycle_guard.py:43` | `git(*args)` 绑死仓库根 | 抛 `RuntimeError` | 无 |
| `scripts/run_gate.py:139` | `git(repo, *args)` | 抛 `RuntimeError` | 15 秒 |
| `scripts/prelease_publish.py:134` | `git(*args, check=True)` | 由 `check` 决定 | 无（其 `run()` 在 `:123`） |
| `scripts/check_release_state.py:64` | 返回 `(returncode, stdout)` | 不抛，交调用方判断 | 无 |
| `benchmarks/bench_gate.py:114` | `git(*args)` | 吞掉异常返回空串 | 5 秒 |
| `benchmarks/check_accuracy.py:62` | `git(*args)` | 吞掉异常返回空串 | 5 秒 |
| `benchmarks/make_dashboard.py:331` | 内嵌 `run()` | 吞掉异常 | 5 秒 |
| `benchmarks/make_golden.py:58` | `git_commit(repo)` | 返回字符串 `unknown` | 5 秒 |
| `benchmarks/bench_cpu.py:187` | `_git_commit()` | 返回空串 | 5 秒 |

同一份 `git -C …` 被抄了九遍，后果不是风格问题：**同一台机器上 git 卡住时，门禁路径 15 秒就抛错，
而收尾路径（`cycle_guard`、`prelease_publish`、`check_release_state`）会无限期等下去**。
这三种语义还决定了「git 不可用」时的行为完全不同：门禁是硬失败，报告生成器会静默写空串，
状态检查器把 rc 当数据交回去 —— 谁在什么情况下该停，没有统一答案。

**2）22 处里 19 处带超时，7 处不带，但不带的并不都该被骂。** 不带超时的 7 处是：上面三份 git 包装、
`sha256sum`、一次跑子脚本的调用、以及两处启动推理服务的 `Popen`（服务是长驻的，给它设超时反而错）。
真正可疑的只有那三份 git 包装。超时值本身也没有统一口径：5 秒、15 秒、60 秒、120 秒、300 秒五种，
最紧的 5 秒出现在报告生成器里，最松的 300 秒出现在检查器跑 pytest 收集时。

**3）`sha256sum` 是唯一一个非 git、非 python 的外部依赖。** `scripts/run_gate.py:588` 直接
`subprocess.run(["sha256sum", ...])` 取模型权重摘要，没有 `hashlib` 兜底：在没有 coreutils 的机器上
（或任何 `sha256sum` 不在 PATH 的环境）门禁会在算指纹这一步直接抛 `FileNotFoundError`，
而这与「模型是否被换过」这个要审计的问题毫无关系。

**这条口径抓不到什么**：

1. AST 只数 `subprocess.*`。`os.system`、`os.exec*`、`asyncio.create_subprocess_exec`、
   以及 `git` 由 shell 直接跑的路径都不在 22 里。
2. 「16 处跑 git」按调用点算，不按进程数算：`check_evidence.py` 里一次扫描可能连开好几个 git 进程，
   22 是静态调用点，不是运行时进程数。
3. 超时值的口径只对 `subprocess.run` 有效；`Popen` 那两处根本没有 timeout 参数可设，
   我把它们归到「不该设」是人工判断，不是统计结论。
4. 失败语义的三种分法是我按源码读出的人工分类；`prelease_publish` 的 `check=True` 只在调用方
   显式传入时才抛，所以「由 check 决定」这一格并不能静态判定实际会不会抛。
5. `sha256sum` 之外是否还有别的隐式外部依赖（比如 `taskset`、`node`）不在这里：它们在
   `tests/` 与 shell 脚本里，不在被测的 20 个模块中。
6. 22 这个数会随重构变化，且没有任何检查器在读它 —— 它是本轮的一次性普查，不是常驻断言。

### 7.120 环境变量 10 读 8 写：同一条「8 线程」口径有三种写法，门禁报表里的 omp/mkl 是它自己刚写进去的值

开关之外，工具链还有一层隐式输入：环境变量。对 20 个模块做 AST 普查，结果是 **10 处读、8 处写、
6 个不同的键**。

**1）读：10 处全是 `os.environ.get`，没有一个直接下标取值。**

| 键 | 读点 | 模块 |
| --- | --- | --- |
| `MINI_VLLM_BENCH_MODEL` | 5 | run_gate、bench_cpu、bench_gate、check_accuracy、make_golden 各 1 |
| `OMP_NUM_THREADS` | 2 | bench_cpu 1 处、bench_gate 1 处（门禁报表读回） |
| `MKL_NUM_THREADS` | 2 | 同上 |
| `MINI_VLLM_GATES` | 1 | check_evidence |

10 处读只覆盖 4 个键：`OPENBLAS_NUM_THREADS` 与 `NUMEXPR_NUM_THREADS` 只被写、从来没被读过
（写它们的是同一个文件的 `:57-58`）。`MINI_VLLM_BENCH_MODEL` 的 5 个读点都配了「取不到就 `SystemExit`」的硬门槛（例如
`scripts/run_gate.py:108` 之后紧跟着一条 `--model … required` 的退出），所以模型路径是这套工具链里
唯一一个**缺失即停**的环境输入；其余 5 个键取不到时都能继续跑。

**2）写：8 处，分三种写法，而它们互相不一致。**

| 写法 | 位置 | 效果 |
| --- | --- | --- |
| 无条件赋值 4 个线程变量 | `benchmarks/bench_gate.py:54-58` | 覆盖宿主机设置，全部钉到 `--threads` |
| 无条件赋值 2 个 | `benchmarks/check_accuracy.py:42-43` | 只钉 OMP 与 MKL，OPENBLAS 与 NUMEXPR 留给宿主机 |
| `setdefault` 2 个 | `benchmarks/make_golden.py:108-109` | 用户设了就不动，没设才填 |

同一句「本机 8 线程」，在门禁、精度检查、golden 生成三个入口上有三种落法：**门禁钉 4 个、
精度检查钉 2 个、造基线只补 2 个**。这意味着同一次发布里，门禁量与精度校验量可能跑在不同的 BLAS
线程数下 —— 只要宿主机的 `OPENBLAS_NUM_THREADS` 不是 8。

**3）门禁报表里的 `omp`／`mkl` 是自证。** `benchmarks/bench_gate.py:352-353` 把
`os.environ.get("OMP_NUM_THREADS")` 与 `MKL_NUM_THREADS` 写进 `config` 字段，而这两个值正是
同一个文件在 `:55-56` 刚写进去的。所以 `config.omp` 必然等于 `--threads`，「报表说用了 8 线程」
这件事只能证明脚本执行了自己的赋值，不能证明宿主机的真实线程设置 —— 真正的宿主机快照在另一个
字段里（`env_payload`），这一轮没有验证它。

**4）文档侧反而是齐的。** 6 个键在 `docs/` 里的字面出现次数是 `OMP_NUM_THREADS` 5 次、
`MINI_VLLM_BENCH_MODEL` 3 次、`MKL_NUM_THREADS` 2 次、`MINI_VLLM_GATES` 2 次、
`OPENBLAS_NUM_THREADS` 1 次、`NUMEXPR_NUM_THREADS` 1 次 —— **没有一个是零提及**，这与
§7.118 里 33 个开关从未被写进文档形成对照：命令行表面缺文档，环境变量表面不缺。

**这条口径抓不到什么**：

1. 只覆盖 `scripts/` 与 `benchmarks/` 下 20 个模块。`tests/` 里为子进程搭的环境、shell 脚本里
   `export` 的、以及 `pyproject.toml` 里配置的，都不在这 18 处。
2. 我第一遍扫描把 `os.environ["X"] = …` 的**赋值目标**也当成了读，得到「16 读」；排掉赋值目标后
   是 10 读 8 写。凡是用静态计数讲「读了多少环境变量」的结论，都要先减掉赋值目标。
3. 「有 fallback」不等于「有安全默认」：`get(key)` 不带第二参数时的默认是 `None`，
   对线程变量来说等价于「不设」，行为由 BLAS 库自己决定。
4. `docs/` 里提到某个键不等于语义正确：`OMP_NUM_THREADS` 那 5 次里可能包含「不要设它」这类反向
   说明，我没有逐句判语义，只数了字面。
5. 「self-证」这一条只针对 `config.omp`／`config.mkl` 两个字段；同一份报表里的 `interop`、
   `block_size`、`num_kvcache_blocks` 等字段来源没有逐一追。
6. 环境变量真正生效的时机取决于 import 顺序（BLAS 在 numpy/torch 导入时读环境），
   我只能从文本顺序确认赋值语句排在 `sys.path.insert` 与后续 import 之前，不能证明运行时一定先读后导。

### 7.121 临时目录与临时工作树：4 个 tempfile 点、13 个 worktree 注册与 81M 残留

一句话结论：门禁为了让 baseline 与 candidate 同时存在而临时创建的东西，绝大多数由解释器
回收，但有一条手工回收路径把两种失败都吞掉，残留因此在本机 `/tmp` 里累积到 8 个目录、
7613 个文件。这一节数的是目录、注册项与磁盘字节，不是代码里 `try`/`finally` 的形状。

**四个 tempfile 点。** `scripts/` 与 `benchmarks/` 下合计 4 处调用，全部在发布侧与门禁侧：

| 位置 | 形式 | 前缀 | 回收责任 |
| --- | --- | --- | --- |
| `scripts/prelease_publish.py:236` | `TemporaryDirectory` | `prelease-check-` | `with` 块 |
| `scripts/prelease_publish.py:269` | `TemporaryDirectory` | `prelease-live-` | `with` 块 |
| `scripts/prelease_publish.py:319` | `TemporaryDirectory` | `prelease-trend-` | `with` 块 |
| `scripts/run_gate.py:593` | `mkdtemp` | `mini-vllm-baseline-` | 手工，`finally` 里两段 |

三处 `with` 是发布侧的渲染目录：把 dashboard、live cycles 与 trend 渲染进临时目录再比对，
从不写回仓库。第四处是唯一需要在 `finally` 里自己收拾的：`:593` 建父目录，`:594` 把
`.../repo` 当作工作树路径，`:653` 在 candidate 仓库里执行 `worktree add --detach` 把基线的
sha 检出到那里。也就是说这个临时目录不只是一个目录，它同时是一条**注册项**，写在
candidate 仓库的 `.git/worktrees` 下。

**回收只有两段，且都不报错。** `finally` 从 `:790` 开始，`:798-801` 试图删工作树并吞掉
一切异常，`:802-805` 再试图删空目录并吞掉 `OSError`。失败路径没有日志、没有返回值、也没有
写进 `comparison.json`。于是"这次门禁有没有留下东西"读不出退出码，只能去数别处的目录：

| 结局 | `:799` 删工作树 | `:803` 删父目录 | 今天能对上的实物 |
| --- | --- | --- | --- |
| 正常 | 成功 | 成功，或目录已不存在（`FileNotFoundError` 同样是 `OSError`） | 69 个归档门禁，记录的路径 0 个还在 |
| 工作树仍被注册 | 抛异常被吞 | 目录非空，抛 `OSError` 被吞 | `syz9i75h`，其 `repo/.git` 指向本仓库的 `.git/worktrees/repo` |
| 注册项已不在本仓库、目录还在 | 抛出被吞，或已成功 | 抛 `OSError` 被吞 | 其余 7 个目录，其 `repo/.git` 指向别人的 checkout |

**实测快照。**

| 观测对象 | 数量 | 体积 | 备注 |
| --- | --- | --- | --- |
| `/tmp/mini-vllm-baseline-*` | 8 | 81M / 7613 文件 | 最早 11-30，最晚 12-03 |
| 其中仍注册在本仓库 | 1 | 18M / 1563 文件 | `syz9i75h` |
| 其中注册项指向别的 checkout | 7 | 63M | 父仓库各不相同 |
| 本仓库工作树列表行数 | 14 | — | 1 个主检出 + 12 个手建 + 1 个基线 |
| 手建在 `/tmp` 的工作树 | 12 | 142M | 时间戳全是 12-01 与 12-02 |
| `.git` 目录 | — | 166M | 含 13 个 `.git/worktrees` 子目录 |
| `/tmp/prelease-*` | 0 | 0 | 三个 `with` 点没有残留 |
| 归档门禁记录的基线路径仍存在 | 0 / 69 | — | 分子是"今天还在" |

7 个残留的父 checkout 分别是 `/tmp/sched-001511/cand`（2 个）、`/tmp/aa/repo_a`、
`/tmp/rs-063237/gate-repo`、`dsh_output/cycle-224801/pfs/repo`（2 个）、
`/tmp/akv-010139/repoAB`。这解释了为什么本仓库自己的工作树列表只看到 1 个基线残留：注册项
写在 candidate 仓库里，candidate 越临时，残留越不可见——删掉 candidate 之后，"谁是父仓库"
这条线索只剩残留目录自己 `repo/.git` 里的那一行。

**三个可以直接引用的判定。**

- 69 个 `benchmarks/results/gates/*/comparison.json` 每个都把 `baseline.worktree` 的绝对
  路径写进记录，这 69 个路径今天一个都不存在：归档路径的回收是 69/69，不是"大概干净"。
- 8 个残留没有一个是归档门禁留下的：69 条记录里没有任何一条指向这 8 个目录。它们全部来自
  绕过归档的临时跑，这也是为什么它们连 `comparison.json` 都没有。
- `git worktree prune` 在 `scripts/`、`benchmarks/`、`docs/` 三棵树里出现 0 次，本仓库从未
  清理过那 12 个手建工作树；`.git/worktrees` 有 13 项、工作树列表有 14 行，两边对得上
  （多出来的 1 行是主检出）。

**跟 §7.54 的区别。** 那一节数的是**账本行**里 `baseline.worktree` 字段的形状（883 行快照
里 88 行真实路径、7 行 `null`、7 行缺键），问的是"字段值齐不齐"；本节数的是**今天磁盘上
还在的目录**与**现存的 69 个门禁记录**，问的是"东西有没有被删掉"。前者是历史文本，后者是
可执行的清单，两者不能互相替代。

**这条口径抓不到什么。**

1. 只在当前主机、当前 `/tmp` 与当前 `.git/worktrees` 上数；别的机器、别的用户跑同一套脚本
   留下的目录不在内。
2. 8 个残留是一次快照而不是累计泄漏量：被人手删掉的、随重启消失的都不在计数里，所以 8 是
   下界。
3. 无法把某个残留归因到某次运行：目录名只有 8 位随机后缀，`finally` 两条失败路径都不写
   日志，`/tmp` 里也没有与之配对的 `comparison.json`。
4. 81M 是 `du` 的块计数，不是文件字节和；7613 个文件包含 `.git` 指针与被检出的全部文件。
5. 那 12 个手建工作树"是谁、为什么建的"读不出来：`.git/worktrees` 只存路径、sha 与时间，
   只能看出它们指向 12-01 与 12-02 的检出。
6. 0 个 `/tmp/prelease-*` 只说明此刻没有：进程被 `SIGKILL` 时 `with` 同样不执行清理，只是
   没有观察到这样的残留。

### 7.122 4490 个用例里只有 7 种判定写法：9980 条 assert、57 个零断言测试、20 个连 raises 都没有

一句话结论：测试数量（§7.115 的 4490 个 node id）不等于检查数量。对整个 `tests/` 做一次
AST 普查，`assert` 语句 9980 条、`pytest.raises` 152 处，但确有 57 个 `test_*` 函数体内一条
`assert` 都没有，其中 20 个连 `pytest.raises` 也没用——它们靠另外五种写法判定。

**七种判定写法与出现次数。** 这里只数"能让用例失败"的构造，不含注释与文档字符串：

| 写法 | 出现次数 | 备注 |
| --- | --- | --- |
| `assert` 语句 | 9980 | 全部落在 `tests/` 的 430 个含测试函数的模块里 |
| `pytest.raises` | 152 | 上下文管理器，通常与 `assert` 同函数共存 |
| `raise AssertionError` | 26 | 手工构造，`except` 分支里用得多 |
| `torch.testing.assert_close` | 8 | 张量比对，不被 `assert` 计数覆盖 |
| `pytest.fail` | 6 | 其中 3 处是 `monkeypatch` 哨兵，正常路径永远不执行 |
| `pytest.warns` | 1 | `tests/test_benchmarks.py:229` |
| unittest 风格（`assertEqual` 等） | 0 | 整个 `tests/` 没有用到 |

**每个测试函数的断言条数分布。** 4271 个 `test_*` 函数（4490 个 node id 去掉 219 个参数化
展开），均值每条函数 2.34 条、每个 id 2.22 条：

| 断言条数 | 0 | 1 | 2 | 3 | 4 | 5 | 6 及以上 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 函数个数 | 57 | 643 | 2439 | 622 | 266 | 134 | 110 |

中位数是 2，众数也是 2；单函数最多的是 `tests/test_scheduler_tail_preempt.py:39` 的
`test_kv_exhaustion_evicts_the_running_tail_not_the_requesting_head`，22 条。按模块看，
断言最多的是 `tests/test_check_evidence_ledger.py`（50 个函数 / 186 条），单函数密度最高的
也是它（3.72 条）；密度最低的是 `tests/test_platform_cgroup.py`（16 个函数 / 15 条，0.94 条），
而它恰恰是断言助手最密集的模块：`_assert_available`（`:28`）被调用 7 次、体内自带 3 条断言。

**20 个既无 `assert` 又无 `pytest.raises` 的函数，判定是怎么发生的。** 这一栏必须读函数体
才能填，不能靠 AST 计数：

| 判定方式 | 个数 | 例子 |
| --- | --- | --- |
| 调用具名断言助手 | 8 | `assert_refused`（`:76`，体内 6 条）、`_assert_available`（4 个用例）、`_assert_reported`（`:61`，3 个用例） |
| 调用自带断言的场景函数 | 4 | `tests/test_async_engine.py` 的 4 个用例交给 `close_after_admission` 等，体内分别 7/4/4/5 条 |
| `raise AssertionError` 手工判定 | 4 | `tests/test_gate_pass_split.py:112`、`tests/test_loader_packed_orphan.py:82`、`tests/test_sampler_seed.py:83` 与 `:98` |
| `torch.testing.assert_close` | 1 | `tests/test_attention_ragged_decode.py:168` |
| `pytest.warns` | 1 | `tests/test_benchmarks.py:229` |
| `pytest.fail` | 1 | `tests/test_gate_registry.py:284` |
| 只要求"不抛异常" | 1 | `tests/test_loader_packed_orphan.py:110`，注释写着 `must not raise` |

也就是说：4490 个 id 里有 1 个没有正向检查，它的失败条件只是"抛了异常"；另有 37 个函数
用 `pytest.raises` 取代断言（57 减 20），检查的是"必须抛"而不是"值等于什么"。

**三个可以直接引用的判定。**

- `assert` 密度低不等于检查少：`tests/test_platform_cgroup.py` 的 0.94 条是全库最低，但 4 个
  零断言用例全部把判定交给同一个助手，助手里有 3 条断言。
- 三种"零断言"文件不是漏测，而是非测试模块：`tests/__init__.py`、`tests/conftest.py`、
  `tests/tiny_model.py`，与 §7.115 数出的 3 个零用例文件是同一份名单。
- `pytest.fail` 的 6 处里有 3 处是 `monkeypatch` 哨兵（例如
  `tests/test_cycle_guard_start_exit.py:77` 的 `lambda *a: pytest.fail("cut a branch")`），
  它们的用途是"这段代码不该被调用"，不计入实际判定次数。

**这条口径抓不到什么。**

1. 只数语句与调用构造，不判断断言是否**有意义**：`assert x is not None` 与
   `assert x == expected` 都算 1 条，强度差别读不出来。
2. `assert` 是 Python 语句，`python -O` 会整段删除；本节不做"解释器是否带 `-O`"的判断，只
   记录源码里的静态数量。
3. 参数化把 node id 放大但不会放大断言：219 个额外 id 与它们所属的函数共用同一份断言，
   所以"每个 id 2.22 条"是按 id 摊薄后的下界。
4. 助手体内的断言只算在助手定义处（46 个非测试函数里合计 127 条，其中一部分是测试函数内部
   定义的嵌套助手，已被父函数计入），因此模块级"断言总数"不能与"用例数"直接相除当密度。
5. 20 个函数的分类依赖读函数体：一个用例若通过 `pytest.warns` 之外的间接封装判定（例如把
   回调交给第三方库），AST 与人工都可能归到"只要求不抛异常"那一栏。
6. 本节只覆盖 `tests/` 目录，`docs/` 里引用的测试名、以及 `benchmarks/` 下的基准脚本不在内。

### 7.123 80 处 raise、0 个自定义异常类：52 条 ValueError 靠消息文本区分，63 条消息只有 28 条被测试钉住

一句话结论：`mini_vllm/` 的 34 个模块里没有定义过一个异常类，错误口径全部落在 Python
内建类型上；`ValueError` 一条就占 52 处，比其余类型加起来还多。调用方要区分"参数非法"
与"模型不兼容"只能读消息文本，而这些文本只有不到一半被测试用正则钉住。

**抛出侧：80 条 raise 语句的类型分布。**

| 异常表达式 | 条数 | 说明 |
| --- | --- | --- |
| `ValueError` | 52 | 参数校验的主力，19 条在 `mini_vllm/sampling_params.py` |
| `RuntimeError` | 10 | 运行期状态错误 |
| `HTTPException` | 10 | 全部在 `mini_vllm/server/api_server.py`，且都不带消息 |
| `NotImplementedError` | 3 | 抽象分支 |
| `FileNotFoundError` | 1 | 缺文件 |
| 变量重抛 | 1 | `mini_vllm/engine/async_engine.py:238` 的 `raise item` |
| 工厂调用 | 1 | `mini_vllm/engine/async_engine.py:110` 的 `raise self._fatal_runtime_error()` |
| bare raise | 2 | `mini_vllm/engine/llm_engine.py:200` 与 `:254` |
| 自定义异常类 | 0 | 整个包没有一处 `class XxxError` |

**写法侧：消息是怎么给的。**

| 写法 | 条数 |
| --- | --- |
| f-string 消息 | 43 |
| 常量字符串消息 | 20 |
| 带类型但不给消息的调用 | 11 |
| 只给类型不给调用 | 3 |
| bare raise | 2 |
| 表达式（变量或工厂） | 1 |

合计 80 条，其中带消息的 63 条（43 加 20）。那 10 条 `HTTPException` 连消息都没有：服务端
只给状态码，客户端从 detail 里拿不到任何文本，这在一份以"可审计"为目标的实现里是显眼的
空白。

**抛出最密集的 14 个模块与捕获侧的 8 个模块。**

| 模块 | raise 条数 | 模块 | except 子句 |
| --- | --- | --- | --- |
| `mini_vllm/sampling_params.py` | 19 | `mini_vllm/engine/async_engine.py` | 11 |
| `mini_vllm/server/api_server.py` | 13 | `mini_vllm/platform.py` | 9 |
| `mini_vllm/utils/loader.py` | 11 | `mini_vllm/server/api_server.py` | 7 |
| `mini_vllm/config.py` | 10 | `mini_vllm/engine/llm_engine.py` | 4 |
| `mini_vllm/engine/async_engine.py` | 6 | `mini_vllm/utils/loader.py` | 3 |
| `mini_vllm/engine/model_runner.py` | 5 | `mini_vllm/engine/scheduler.py` | 2 |
| `mini_vllm/engine/llm_engine.py` | 3 | `mini_vllm/layers/attention.py` | 2 |
| `mini_vllm/engine/scheduler.py` | 2 | `mini_vllm/config.py` | 1 |

另有 `sequence.py`、`linear.py`、`platform.py` 各 2 条，`attention.py`、`embed_head.py`、
`models/__init__.py` 各 1 条；34 个模块里 20 个一条都不抛。捕获侧合计 42 个 `except`
子句，落在 8 个模块里。

**最有信息的一条不对称：`ValueError` 抛 52、包内只捕 6。** 这 6 处分别在
`mini_vllm/engine/scheduler.py:43` 与 `:211`、`mini_vllm/platform.py:108`、`:151`、`:188`、
`mini_vllm/sampling_params.py:55`。`mini_vllm/server/api_server.py` 一处也没有——服务端不
捕获内核的 `ValueError`，它自己在边界上抛 10 个 `HTTPException`、2 个 `ValueError`、1 个
`RuntimeError`，另在 `:728` 挂了 `RequestValidationError` 处理器。也就是说"内核拒绝"与
"HTTP 400"之间没有类型桥，只有两套各写各的口径。

**消息与测试的对应关系。** `tests/` 里有 152 处 `pytest.raises`，其中 74 个带字面量
`match=` 模式。拿这 74 个正则逐个去撞 63 条引擎消息：

| 方向 | 结果 |
| --- | --- |
| 63 条消息里被至少一个模式撞到 | 28 |
| 63 条消息里一个模式都撞不到 | 35 |
| 74 个模式里能撞到引擎消息 | 38 |
| 74 个模式里撞不到任何引擎消息 | 36 |

撞不到的 35 条包括 `mini_vllm/config.py` 的四条尺寸校验（模型目录、KV 块大小、并行度、
最大长度）。这四条恰好是门禁 `config` 块里那些字段的入口校验，却没有任何测试把它们的
文本钉住。

**三个可以直接引用的判定。**

- 类型层面没有分层：0 个自定义异常类，`ValueError` 一条通道承载了 65% 的抛出
  （52 除以 80）。
- 消息层面的覆盖是 28/63，且两侧都有落空：35 条消息无人钉，36 个测试模式打不到引擎。
- 捕获侧宽口径占多数：42 个 `except` 子句里 11 个捕 `Exception`、8 个捕 `BaseException`，
  剩下的才按具体类型捕。

**这条口径抓不到什么。**

1. 只数 `raise` 与 `except` 语句：用 `assert`、`sys.exit`、返回错误对象表达的失败不在内。
2. 两处无法静态定类型：`raise item`（`mini_vllm/engine/async_engine.py:238`）的类型要到
   运行期才知道，`raise self._fatal_runtime_error()`（`:110`）返回 `RuntimeError` 是从
   函数签名读出来的，不是 AST 读出来的。
3. 消息是 f-string 模板，含占位符；测试的模式是正则。本节用"正则能否命中模板文本"判覆盖，
   命中不等于语义等价，撞不到也不等于没测——测试也可能用 `pytest.raises(ValueError)`
   只判类型。
4. 覆盖统计只对 `tests/` 里 74 个字面量 `match=` 成立；拼接出来的模式、常量引用、以及
   `pytest.raises(Exception)` 这类宽口径都不计入。
5. 42 个 `except` 子句里 19 个是 `Exception` 或 `BaseException`，它们不区分类型，因此不能把
   "有 42 个捕获点"读成"每种异常都有专门处理"。
6. 本节不判断某个 `raise` 是否可达、是否在门禁跑过的那条路径上；可达性只能靠执行证明，
   而不是靠 AST 普查。

### 7.124 `mini_vllm` 包内 import 图：34 个模块 / 64 条边 / 零环 / 最深 13 层

`mini_vllm/` 下共 34 个 `.py` 文件（含 9 个包的 `__init__.py`）。把每个文件当一个节点，
只保留两端都落在集合里的 import 语句，得到 64 条有向边、0 个环。这张图此前没有被单独
盘点过：`docs/` 里只说"分层"，没说层有多深、谁是瓶颈、哪些模块根本没人 import。

口径（缺一行数字就不可复现）：

- 节点 = 对 `mini_vllm/**/*.py` 做一次递归 `glob`，路径去 `.py`、`/` 换 `.`、末尾
  `.__init__` 去掉；`mini_vllm/__init__.py` 记为 `mini_vllm`。
- 边 = `ast.walk` 扫到的每一条 `ast.Import`（取名字前缀）与 `ast.ImportFrom`
  （`level==0` 用 `node.module`；`level>0` 把 `level-1` 层包名与 `node.module` 拼回绝对名）。
  只保留目标在节点集合内的边；子模块 import 不会隐含地补一条到父包的边。
- 只统计"源码里写了 import"，不判可达性、不判运行时是否真的执行、不判
  `try/except ImportError` 里的分支走不走。

| 指标 | 数值 |
| --- | --- |
| 模块节点 | 34 |
| 包内边 | 64 |
| 环 | 0 |
| 无任何包内 import（根） | 11 |
| 没有任何模块 import 它 | 5 |
| 只被 1 个模块 import | 15 |
| 最长链 | 13 个模块（12 条边） |
| 外部顶层依赖名 | 37 |
| `import torch` 的模块 | 32 |

最长链是一条真实的调用纵深，从进程入口一直穿到并行层：

`mini_vllm.__main__` → `mini_vllm.server.cli` → `mini_vllm.server.api_server` → `mini_vllm`
→ `mini_vllm.engine.async_engine` → `mini_vllm.engine.llm_engine` → `mini_vllm.engine.model_runner`
→ `mini_vllm.models` → `mini_vllm.models.llama` → `mini_vllm.models.qwen3`
→ `mini_vllm.layers.embed_head` → `mini_vllm.layers.linear` → `mini_vllm.utils.parallel`

改 `mini_vllm/utils/parallel.py` 的 import 时，链条顶端那 12 个模块都在依赖路上；但反方向
不成立——`engine`、`layers`、`server`、`utils` 的 `__init__.py` 一个包内名字都不 import，
所以这 13 层不是"包初始化顺序"，是逐层显式引用堆出来的。
`mini_vllm/__init__.py` 自己只 import 5 个名字（`mini_vllm/__init__.py:3` 到 `:7`：
`config`、`engine.async_engine`、`engine.llm_engine`、`llm`、`sampling_params`），是唯一
一个入度到 5 的门面节点；入口 `mini_vllm/__main__.py:3` 与 `:5` 只有 `sys` 和 `server.cli`
两行。

被 import 最多的模块与 import 别人最多的模块几乎不重叠：

| 模块 | 入度 | 模块 | 出度 |
| --- | --- | --- | --- |
| `mini_vllm.platform` | 8 | `engine.model_runner` | 9 |
| `mini_vllm.config` | 5 | `engine.llm_engine` | 8 |
| `mini_vllm.sampling_params` | 5 | `models.qwen3` | 7 |
| `engine.sequence` | 5 | `mini_vllm`（门面） | 5 |
| `utils.parallel` | 4 | `server.api_server` | 5 |

入度端是底座：`platform`（设备与能力探测）、`config`、`sampling_params`、`sequence`、
`utils.parallel`。出度端是编排：`model_runner` 与 `llm_engine` 各自往下抓 8~9 个模块。
中间那层 `models/*` 每股只连 7 条。零环 + 零自环意味着这个包不需要靠 lazy import 来绕
循环依赖——64 条边里没有一条是"为了断环"而存在的。

外部依赖侧，37 个顶层名字里 `torch` 出现在 32 个模块（只有 2 个不 import torch），
其余是标准库与少量框架：`dataclasses` 7、`typing` 6、`os` 4、`logging` 4、
`transformers` 3、`triton` 3、`fastapi` 3。`triton` 的三处都是函数级 lazy import：
`mini_vllm/platform.py:38` 的 `triton_available()` 里 `mini_vllm/platform.py:42` 在
`try` 块内 import，`mini_vllm/layers/attention.py:31` 在 `_get_store_kvcache_kernel()`
体内 import——CPU-only 环境不装 triton 也能跑起来，靠的就是这两处的位置。

这条口径抓不到什么：

1. `try/except ImportError` 里的 import 也计成边（`platform.py:42`、`attention.py:31`），
   所以"有边"不等于"这台机器上真会执行到"。
2. 子模块 import 不补父包的边，因此 `engine`、`layers`、`server`、`utils`、`__main__`
   这 5 个"入度 0"是口径产物，不是死代码。
3. 函数体内 lazy import 与模块顶层 import 混在同一张图，13 层深度不代表 13 次启动开销。
4. `if TYPE_CHECKING:` 块里的 import 也被 `ast.walk` 算成边（共 2 条：`mini_vllm/engine/outputs.py:7`
   与 `mini_vllm/engine/sequence.py:10`），它们在运行时并不执行，所以运行期唯一边是 62 条；
   `importlib.import_module` 这类动态导入则确实没统计。
5. `from mini_vllm import __version__`（`mini_vllm/server/cli.py:11`）被记成到门面的边，
   实际只取一个版本号；按"导入的符号"算会比按"模块"算多出这类轻边。
6. 9 个 `__init__.py` 也计为节点，其中多数是空壳或 re-export；按"可 import 的名字"算
   节点数会更多，按"被测试覆盖"算则完全是另一张图。

### 7.125 类型注解与 docstring 覆盖：274 个函数、467 个真实参数里 355 个带注解、78 个函数有 docstring

`mini_vllm/` 的 34 个模块里没有一个类型检查器配置文件，也就是说注解与 docstring 全靠
人自觉。这一节把"自觉"量化成几个可以复算的比例。

口径：

- 函数 = `FunctionDef` + `AsyncFunctionDef`，方法、`@property`、嵌套函数一并算；类 = `ClassDef`。
- "带注解"只看 `arg.annotation` / `node.returns` 是不是 `None`，不判注解得对不对，也不判
  是不是 `Any`（`dtype: Any` 算已注解）。
- "有 docstring" = `ast.get_docstring(node)` 非空，不区分单行多行、不判质量。
- 注释行 = 行首为 `#` 的行（行尾注释不计）；代码行 = 其余非空行。

| 项 | 数值 |
| --- | --- |
| 文件 | 34 |
| 函数（含 24 个 `async`） | 274 |
| 类 | 45 |
| 代码行 / 注释行 | 4649 / 643（注释占非空行 12.2%） |
| 模块级 docstring | 29 / 34 |
| 函数 docstring | 78 / 274 |
| 类 docstring | 11 / 45 |
| 参数总数 / 其中 `self`/`cls` | 637 / 170 |
| 真实参数 / 带注解 | 467 / 355（76%） |
| 返回注解 | 193 / 274（70%） |
| 返回与全部参数都有注解 | 168 / 274（61%） |

注解是"整块标或不标"，不是渐进式补齐：168 个函数把返回值和每一个真实参数都标了
（61%），而真实参数注解率 76%、返回注解率 70%——三个比例挨得这么近，说明没有"只标一半
参数"的中间态，要么这个函数被认真标过，要么一行注解都没有。`self`/`cls` 那 170 个位置
本来就不需要注解，把它们算进分母会把 76% 稀释成 56%，这是最容易犯的统计错误。

风格统一在 PEP 604 一套写法上：`| None` 出现 104 处，而 `Optional[`、`Union[`、
`Dict[`、`List[`、`Tuple[` 各 0 处，`from __future__ import annotations` 也是 0 处。
`pyproject.toml` 的 `requires-python = ">=3.10"` 让 `X | None` 在所有支持的版本上都合法，
所以"零个 Optional"是选择而不是遗漏。整个包只从 `typing` 导入了 6 个名字：`Any` 3 次
（`config.py:5`、`server/protocol.py:3`、`server/api_server.py:19`）、`TYPE_CHECKING` 2 次、
`Callable` 1 次。`Any` 的 11 处出现里 8 处是真实注解，且全部收在 `dict[str, Any]` 形状里
（`server/protocol.py:28`、`:35`、`:72`、`:74`、`server/api_server.py:141`），另外两处是
`config.py:43` 的 `dtype: Any` 与 `config.py:50` 的 `hf_config: Any`——没有裸 `Any` 形参。

类型检查器没配：`pyproject.toml` 只有 `build-system`、`project`、
`optional-dependencies`、`project.scripts`、`setuptools`、`pytest` 六节，0 处 mypy、pyright
或 ruff 配置。注解是给读代码的人看的，没有被任何 CI 步骤校验，所以 `dtype: Any` 这种
"标了等于没标"的写法不会有人拦。

docstring 的覆盖率是"模块高、类低、函数更低"的倒挂：

| 层级 | 有 docstring | 总数 |
| --- | --- | --- |
| 模块 | 29 | 34 |
| 类 | 11 | 45 |
| 函数 | 78 | 274 |

密度两端差得很远。文档写得最厚的是 `engine/async_engine.py` 14/28、`engine/model_runner.py`
12/29、`platform.py` 10/16、`layers/attention.py` 7/14、`utils/loader.py` 7/9；另一端是
`utils/parallel.py` 0/3、`utils/context.py` 0/3、`layers/rotary_embedding.py` 0/4、
`layers/embed_head.py` 0/5、`layers/activation.py` 0/1——并行与逐层算子这两块基本靠读代码。
45 个类里 34 个没有 docstring，包括对外可 import 的 `ModelRunner`（`engine/model_runner.py:57`）、
`Scheduler`（`engine/scheduler.py:17`）、`Block`（`engine/block_manager.py:30`）、
`RequestOutput`（`engine/outputs.py:39`）。

122 个公开函数或方法没有 docstring，其中 18 个是 `@property`、28 个带装饰器
（`maybe_compile` 7、`classmethod` 2、`lru_cache` 2、`inference_mode` 2、`jit` 1 等）——
多数是"名字即契约"的薄封装，如 `config.py:155` 的 `vocab_size`、`engine/async_engine.py:69`
的 `engine`、`:83` 的 `stats`。文档风格全仓一致：0 处 `>>>` doctest、0 处 `:param`/`:return`
字段，docstring 一律是散文，所以注解与 docstring 都不参与任何自动校验。

长度分布也压在少数几个函数上：最长的 5 个是 `server/api_server.py:226` 的 `create_app`
509 行、`utils/loader.py:230` 的 `load_model` 159 行、`engine/llm_engine.py:149` 的
`generate` 107 行、`sampling_params.py:106` 的 `__post_init__` 105 行、
`layers/sampler.py:109` 的 `forward` 98 行。最长的那个函数所在的模块恰恰是 docstring
比例最低的大模块（`server/api_server.py` 6/35）。

与 §7.124 的图对得上：那 64 条边里有 2 条只在 `if TYPE_CHECKING:` 块内成立
（`engine/outputs.py:7` 到 `engine/sequence.py:10`），运行期不存在；另有 5 条 import 语句
写在函数体内（`server/cli.py:84`、`:85`、`:107` 的命令体，`engine/sequence.py:46`、
`engine/model_runner.py:386`）。这些延迟加载没有任何静态校验撑着——没有类型检查器读
`TYPE_CHECKING` 分支，也没有 doctest 会因为漏 import 而失败。一个可测的后果是门面本身很重：
`import mini_vllm` 要 3.90 秒并且会把 `torch` 一起拉起来，因为
`mini_vllm/__init__.py:3-7` 直接 re-export 了 `engine.async_engine` 与 `engine.llm_engine`。

这条口径抓不到什么：

1. 参数总数 637 含 170 个 `self`/`cls`，正文用的是扣除后的 467；任何引用本节的数字都要
   说清用的是哪个分母，否则 76% 会变成 56%。
2. "有 docstring" 不判质量与时效：`"""TODO"""`、一句话敷衍、与代码不符的说明都算有。
3. 注释行只按行首 `#` 统计，行尾注释、docstring 里的解释、以及被注释掉的代码都不在 643 里。
4. 不判注解正确性：`dtype: Any`、`hf_config: Any` 按已注解计入 355，实际没有约束力。
5. 没统计 `tests/`、`benchmarks/`、`scripts/` 的注解与 docstring，那是另外三张图；
   本节只描述 `mini_vllm/` 这一个包。
6. 3.90 秒是这台机器上单次冷启动的实测，换磁盘/换 torch 版本会变；它只说明"门面很重"，
   不是基准值。

### 7.126 "以后再说"的记号债：`mini_vllm/` 里 0 个 TODO/FIXME，能力缺口全部写成硬失败

大多数仓库的债是写在注释里的 `# TODO`。这个仓库一个都没有，所以得换一种问法：那些还没
做的事，在哪个文件里留下了痕迹？

口径：

- 硬记号 = 大小写不敏感地匹配 `TODO`、`FIXME`、`XXX`、`HACK`、`WORKAROUND`、`OPTIMIZE`、
  `BUG` 七个词，逐行扫 `mini_vllm/`、`tests/`、`scripts/`、`benchmarks/` 下的 `.py`。
- 能力缺口 = 抛 `NotImplementedError`、`raise ValueError`/`RuntimeError` 里带
  `unsupported`/`not supported` 字样、以及 `assert` 的第二参数提到 `not supported` 的语句。
- 跳过面 = `pytest.mark.skipif`/`skip` 装饰器与 `xfail` 标记。

| 记号 | 命中 |
| --- | --- |
| `TODO` / `FIXME` / `XXX` / `HACK` / `WORKAROUND` / `OPTIMIZE` 在源码里 | 0 |
| 同名七词在 `docs/` 散文里 | 5（全是 `xxx.py` 这种占位写法，不是记号） |
| `NOTE` 在源码里 | 7（6 处是测试里名为 `NOTE` 的字符串常量，1 处是归档探针的断言消息） |
| `BUG` 在源码里 | 0（唯一一处 `BUG:` 是归档产物 `benchmarks/results/gates/190244/repro_floor_overshoot.py:34` 的断言消息） |
| `NotImplementedError` | 3 |
| 带 `unsupported`/`not supported` 的硬失败 | 6 |
| `mini_vllm/` 里的 `assert` | 15（11 个模块） |
| `skipif` 装饰器 | 3（2 个文件） |
| `xfail` | 0 |

那 7 个词在 34 个内核模块、4490 个测试、`scripts/` 与 `benchmarks/` 的全部 Python 里一次
都没出现。`XXX` 的 5 处命中全在 `docs/` 的散文里，指的是"`xxx.py:NN` 这种写法"这类占位符，
不是待办。`NOTE` 的 7 处里 6 处是两个测试把常量命名成 `NOTE`
（`tests/test_check_evidence_suite_note_arithmetic.py:10`、
`tests/test_check_evidence_artifact_row_claim.py:10`），剩下 1 处是归档探针里的一句断言消息。
换句话说：**"以后再说"在这份代码里没有专用标记。**

没标记不等于没缺口，这个仓库把缺口写成运行期就会炸的硬失败：

- 并行：`mini_vllm/engine/model_runner.py:83` 在 `tensor_parallel_size > 1` 且没有 CUDA 时
  抛 `NotImplementedError("tensor parallelism requires a CUDA device")`。
- 抽象层：`mini_vllm/layers/linear.py:135` 与 `:138` 是基类方法的裸 `raise NotImplementedError`
  （没有消息），靠子类实现。
- 配置与形状：`mini_vllm/config.py:133` 的 `unsupported dtype`、`:138` 的
  `mini-vllm can only run` 说明支持范围；`mini_vllm/layers/embed_head.py:61` 的
  `assert not bias` 与 `mini_vllm/layers/rotary_embedding.py:31` 的 `assert rotary_dim == head_size`
  直接拒绝不支持的模型形状；`mini_vllm/models/__init__.py:24` 列出全部支持的架构，
  `mini_vllm/models/qwen3.py:92` 只接受 `silu`。

这 15 个 `assert` 分布在 11 个模块（`engine/block_manager.py` 3、`models/qwen3.py` 3、
`engine/model_runner.py` 2、`layers/embed_head.py` 2、`layers/linear.py` 2、
`engine/async_engine.py` 1，其余各 1）。它们和 80 条 `raise`（见 §7.123）合起来构成
"能力边界即失败边界"的风格：不支持的东西不会悄悄降级，而是当场报错。

跳过面同样干净：3 个 `skipif`、0 个 `xfail`，而且两个理由都是环境缺失而不是"已知坏"——
`tests/test_kv_mirror_budget.py:258` 要 Qwen3-0.6B 的 `config.json` 在本机，
`tests/test_live_dashboard.py:82` 与 `:244` 要 `node` 在 PATH 里。没有一个测试被标记成
"等着修"。

那债记在哪？记在文档里，不记在代码里：

- `docs/CLOSED_DOORS.md` 是 258 行、16 行的"关过的门"台账，每行写清尝试过什么变量、
  为什么没到 1.03、以及指向哪几份台账行；`docs/CYCLE_RUNBOOK.md` 自己承接剩下的调研。
- `.orchestrator/deferred/` 下有 7 份待办，但它被 gitignore，不进版本库，也就不可引用——
  这意味着**唯一能长期留存的"未做"记录是 `docs/` 里那两份散文**。

时间尺度也值得记一笔：仓库第一个提交是 2026-11-29 的 `9e4a2627`，到本轮共 1855 个提交，
那 3 处 `NotImplementedError`（含 `model_runner.py:83`）仍然原样停在初始提交的那几行上，
一次都没被改写过。零 TODO 不是靠清理维持的，是靠"根本不写 TODO"维持的。

这条口径抓不到什么：

1. 只搜了 7 个英文大写词（大小写不敏感），中文的"待""临时""后续"、以及 `later`/`for now`
   这类软表述不算；软表述在源码里有 24 处，多数是"后面的请求"这种正常语义，不是债。
2. 被注释掉的整段代码不算记号，本节没统计，所以"零记号"不等于"零死代码"。
3. 0 个 TODO 不等于没有未做的事：真正的待办在 gitignored 的 `.orchestrator/deferred/`
   和 `docs/CLOSED_DOORS.md` 里，前者不可引用。
4. `assert` 在 `python -O` 下会被剥掉，所以 15 处"硬失败"在优化模式下不存在；`raise` 那 80 条不受影响。
5. 跳过面只统计了装饰器形式（3 个 `skipif`），没有统计测试函数体内运行时调用的 `pytest.skip()`，
   也没有统计条件性 `return`（静默跳过）的写法。
6. 归档门禁产物里的 `BUG:` 断言消息属于不可变归档，不是源码记号；把它算进来会把 0 写成 1。

### 7.127 同一台机器的三份环境指纹：`provenance` 进归档、`loadavg` 只留结尾、`bench_gate.env` 从不进归档

一次门禁会写三套环境信息，但它们的存活率差得很远。`RELEASE_STANDARD.md` 要求"开始/结束
loadavg"成对留档，这条要求只兑现了一部分。

口径：

- 归档 = `benchmarks/results/gates/*/comparison.json`（69 份）与它旁边的 `raw.json`
  （65 份）；台账 = `benchmarks/ledger/*.json`（956 行）。
- "有某个字段"= 该字段在 JSON 顶层或 `provenance` 子字典里出现，不判值是否为空。
- `gate.json`/`no_gate.json` 是另一套 schema，不参与本节统计。

| 环境字段 | 写入方 | 69 份 comparison.json | 956 行台账 |
| --- | --- | --- | --- |
| `loadavg`（只有结尾一次采样） | `scripts/run_gate.py:721` | 69 | — |
| `provenance.argv` / `gate_script_sha256` / `python_version` / `torch_version` / `platform` / `cpu_count` | `scripts/run_gate.py:726-736` | 60（每项都是 60） | — |
| `provenance.env_start` / `env_end` | 同上 | 12 | 17 |
| `bench_gate.env_payload` 全部 7 个键 | `benchmarks/bench_gate.py:261` | 0 | 0 |
| `config.omp` / `config.mkl` / `config.interop` | `benchmarks/bench_gate.py:352-357` | 0 | 0 |
| `config.threads` | `scripts/run_gate.py:615` | 69 | — |

第一份（`provenance`）是可靠的：60 份 gate 记录里有 6 个字段 100% 齐全，包含 `argv`
（可反查命令行）、`gate_script_sha256`（能证明用的是哪一版门槛脚本）、python/torch 版本、
平台串与 CPU 数。9 份老记录没有 `provenance`，它们是 schema 升级前写的，事后不可补。

第二份（`provenance.env_start`/`env_end`）只覆盖 60 份里的 12 份。这两个字段是后加的，
`scripts/run_gate.py:598` 在 `time.perf_counter()` 之前采一次、`:721` 在全部轮次跑完之后
再采一次，注释（`:594-597`）说得很清楚：只有结尾那一次采样没法区分"机器本来就忙"和
"测量中途变忙"。但 `comparison["loadavg"]`（顶层那个）永远只有一个值，也就是结尾值，
所以**读顶层 `loadavg` 的人拿不到开始值**，必须去 `provenance` 里找，而 4/5 的记录里没有。

第三份（`benchmarks/bench_gate.py:261` 的 `env_payload`）是死的。它写 7 个键：python、
torch、transformers、`cpus_logical`、`affinity`、`loadavg_start`、`loadavg_end`，
挂在子进程输出的 `"env"` 上（`:361`）。但 0/69 份 `comparison.json` 和 0/65 份 `raw.json`
里有它——`run_gate.py` 只回读它需要的字段，这个块就留在子进程的临时输出里随进程结束。
同样的命运还有 `config.omp`/`mkl`/`interop`（`:352-357`）：`mini_vllm/` 里
`OPENBLAS_NUM_THREADS` 等四个变量是写出去给子进程自证的，归档里 0 处。

还有一处更细的问题：`benchmarks/bench_gate.py:268-269` 把两个字段写在同一个 dict 字面量里

- `"loadavg_start": loadavg()` 与 `"loadavg_end": loadavg()` 相邻，中间只隔一次函数调用，
  两次读 `/proc/loadavg` 的间隔是微秒级。即便这个块进了归档，"开始/结束"也会几乎恒等，
  它证不了窗口期的负载变化。真正有意义的成对采样只存在于 `run_gate` 那一份。

所以三份指纹的分工是：`argv` + `gate_script_sha256` 回答"谁用什么跑的门禁"（60/69 全有），
`env_start`/`env_end` 回答"窗口两端机器忙不忙"（12/69），`bench_gate.env` 回答
"子进程看到的是哪个 python/affinity"（0/69，从来没人读）。`RELEASE_STANDARD.md` 的
"开始/结束 loadavg"要求，落在这三份里的第二份上，而它只兑现了不到五分之一。

这条口径抓不到什么：

1. 只统计 `comparison.json`（gate 记录）；`gate.json`/`no_gate.json` 是 v1 schema，
   它们不写 `provenance`，所以"环境指纹覆盖率"只在 gate 记录口径内成立。
2. 12/60 不是抽查漏写，是"字段存在之后才开始写"的时间边界；那 48 份更早的记录无法补齐。
3. `/proc/loadavg` 的三个数是 1/5/15 分钟平均，而测量窗口只有几十秒，所以它反映的是
   窗口**之前**的负载；即使成对齐全，也只能证明"两端看起来差不多"。
4. 本节只验证"写进去了"，没有验证"有谁读"：`provenance.env_start` 在 `scripts/`、
   `tests/` 里 0 个读取方，归档字段目前是给人看的。
5. 0/65 `raw.json` 里没有 bench 的 `env`，是因为 `raw.json` 由 `run_gate` 自己汇总写入，
   不是子进程输出文件的拷贝；子进程那份临时文件在收尾时被删掉了。
6. `cpus_logical` 与 `affinity` 的差值只有在容器里才有意义，这台机器上两者相等，
   而归档里 0 个值，所以这条差异没有任何历史数据可对。

### 7.128 提案文本的存活率：572 份裁决书里只有 33 份还带着被裁决的提案，8 条一组、6 键一条

每轮都要 8 个只读 worker 交 JSON 提案、TL 只批 1 个。这些提案文本本身有没有进版本库，
从没查过。

口径：

- 裁决书 = `benchmarks/results/gates/*/proposals_decision.json`（572 份）；
  提案清单 = 同目录下的 `proposals.json`（33 份）。
- 只数归档副本；`.orchestrator/proposals/` 下还有一份，但被 gitignore，不在版本库里。
- "键数"= 每条 proposal 字典的键个数；"id 重复"= 同一个 id 出现在两个不同 cycle 的清单里。

| 项 | 数值 |
| --- | --- |
| 裁决书 | 572 |
| 其中旁边有提案清单 | 33（33/572） |
| 有裁决书但没有提案清单 | 539 |
| 提案总条数 | 264（33 份 × 8 条） |
| 每份条数 | 全部是 8 |
| 每条键数 | 全部是 6 |
| id 结尾 `-w2`..`-w8` 各出现 | 各 33 次（`w1` 也用 33 次，共 8 组） |
| 不同 verdict 字符串 | 2 种 |
| `approved` 条数 | 每份恰好 1，33/33 |
| 跨 cycle 重复使用的 id | 0 |
| id 里包含本轮 cycle 号的 | 0 |

**提案文本的存活率是 33/572。** 也就是说，读归档的人能看到"这一轮批了哪个 slug"，但其中
不到百分之六的轮次还能看到"另外七条被压掉的提案长什么样"。那 539 份裁决书的 `filed`
字段仍然列着 8 个 id，但 id 只是名字，方案正文不在版本库里。

留下来的 33 份形态极其规整：每份正好 8 条，每条正好 6 个键
（`agent`/`claim`/`measured`/`variable`/`verdict`/`id`），`-w2` 到 `-w8` 各 33 次，
`verdict` 只有两种字符串——`approved` 33 条，`refuted: folded into the approved w1 lane`
231 条（= 33 × 7）。所以"8 个 worker 只批 1 个"这条规则在**能看到的样本里 100% 成立**，
而且被否的 7 条一律写成同一句"并入 w1 车道"，不做逐条否决理由。

id 侧的纪律更严：264 条提案里 264 个不同 id，跨 cycle 零重复，且没有一个 id 里带本轮
cycle 号。也就是说 slug 描述的是"这一轮想干什么"，不是"哪一轮干的"——同一件事如果换个
cycle 重提，名字会一模一样，而这一次库里 0 例重复，说明这 33 轮确实每轮都换了话题。

文本长度的中位数是 claim 33 个字符、measured 90 个字符（最长 154 与 402）。claim 短到
一句话（"这个仓库的'以后再说'写在哪个文件里"），把篇幅全压在 measured 里。264 条里
57 条在 `variable` 或 `measured` 里直接写 `§7.x`，把提案与 runbook 的落点提前绑好。

裁决书自身还有两个形态差异：313 份的 `approved` 是 `null`（早期 schema 不写这个字段），
259 份是对象；259 份对象里有 9 份的 `approved.id` 不在同一文件的 `filed` 列表里，例如
`benchmarks/results/gates/095002/proposals_decision.json` 批了 `dashboard-payload-split`，
而 `filed` 列的是另一批名字。归档不可变，这 9 处只报不改。

这条口径抓不到什么：

1. 只有 33 份提案清单，全部落在 `110001-r2` 之后；更早的 cycle 用什么格式写提案没有样本，
   所以"8 条一组"不能当作全历史规律。
2. `.orchestrator/proposals/` 下还有一份同名文件且被 gitignore，它可能补上那 539 份的空缺，
   但按定义不可引用，本节不能拿它当反证。
3. `verdict` 只有两种字符串是模板造成的：231 条 `refuted: folded into...` 是同一句话，
   无法从文本区分"真的被比较后否掉"与"顺手写一句"。
4. claim/measured 的长度是字符数（含中文），中英混排下长度不等于信息量，33 与 90 只说明
   "claim 一句话、measured 一段话"。
5. `approved` 为 `null` 的 313 份是 schema 差异，不代表"没批准"；本节没有回填它们的裁决对象。
6. 那 9 处 id 不在 `filed` 里，本节只计数，没有判断是归档笔误、还是早期裁决书对"filed"
   的含义与本轮不同。

### 7.129 门禁记全了"跑法"却没记"跑的是什么引擎"：7 个引擎参数 0/69 进归档，三处默认值互不相同

归档的 `comparison.json` 有 `config` 块，里面是 threads、reps、rounds、order、prefix_cache、
cases、floors、阈值——全是"怎么跑"。决定结果的另一组参数（KV 块大小、块数、并发上限、
批大小、是否 eager、dtype）一个都没有。

口径：

- 只数 `benchmarks/results/gates/*/comparison.json`（69 份）里的 JSON 键名，`provenance`
  子字典也算；不数 `note`/`one_variable` 这类散文里"提没提到某个数"。
- 引擎参数的三处来源：`mini_vllm/config.py` 的 dataclass 默认值、
  `benchmarks/bench_gate.py:219-227` 的 `build_engine()`、`benchmarks/bench_cpu.py:576-580`
  的 dataclass 默认值。
- `bench_cpu.py` 那五个数可被 CLI 覆盖，本节只说默认值，不说哪次跑用了哪个。

| 参数 | `config.py` 默认 | `benchmarks/bench_gate.py` | `benchmarks/bench_cpu.py` | 69 份归档 |
| --- | --- | --- | --- | --- |
| `max_model_len` | `None`（由 hf config 推） | 2048 | 2304 | 0 |
| `kvcache_block_size` | 256 | 32 | 32 | 0 |
| `num_kvcache_blocks` | -1（按可用内存算） | 256 | 128 | 0 |
| `max_num_seqs` | 512 | 16 | 32 | 0 |
| `max_num_batched_tokens` | 16384 | 2048 | 4096 | 0 |
| `enforce_eager` | `False` | `True` | `True` | 0 |
| `dtype` | `auto` | `float32` | `self.dtype` | 0 |

七个键在 69 份归档里全部缺席。也就是说：**从归档复跑一次门禁，会拿到与当初不同几何的引擎。**
`kvcache_block_size` 256 对 32 是 8 倍差，`max_num_seqs` 512 对 16 是 32 倍差，
`max_num_batched_tokens` 16384 对 2048 是 8 倍差，`num_kvcache_blocks` 默认 -1 会被
`mini_vllm/engine/model_runner.py:233` 之后的逻辑按可用内存算出来，而门禁侧写死 256。

两个 harness 自己也不一致：`bench_gate.py:219-227` 用 2048/32/256/16/2048/eager，
`bench_cpu.py:576-580` 用 2304/32/128/32/4096/eager。同一个目录下的两个跑分器，
`max_model_len` 差 256、`num_kvcache_blocks` 差一倍、`max_num_seqs` 差一倍、
`max_num_batched_tokens` 差一倍。它们服务不同的 case 集，所以不一定是笔误，但**这两个
数字都没有随结果一起归档**，读归档的人无从判断一次门禁用的是什么。

`bench_gate.py` 其实记了其中两个：`:355` 的 `"block_size": 32` 与 `:356` 的
`"num_kvcache_blocks": 256`，同块还有 `omp`/`mkl`/`interop`。但按 §7.127 的统计，这个
`config` 块和旁边的 `env` 一样从不进归档（0/69、0/65），所以那两个数字目前只存在于源码里。

这也解释了为什么 §7.120 那类"环境变量自我证明"很难被查：引擎几何与线程环境写在同一份
子进程输出里，而子进程输出在收尾时被删掉。

这条口径抓不到什么：

1. 只数 JSON 键名。若某份记录的 `note` 散文里写了"block size 32"，本节仍记为 0——那是
   人读得到、机器读不到的写法。
2. `config.py` 的 16384/512/256 是 dataclass 默认值，`Config(...)` 调用方随时可以覆盖；
   本节没说哪个默认值在真实请求里生效。
3. `max_model_len=None` 与 2048/2304 不是同一个量纲：None 表示到 `hf_config` 里推，
   推出来的值取决于模型，本节没有把它折算成一个可比数字。
4. `dtype=auto` 在 CPU 上解析成什么，本节没有追到解析代码行，所以不能断言"bench_gate 写死
   float32 与 auto 等价"。
5. 归档里"0"是"键不存在"，不是"值不同"；早期 schema 1 的记录本来就不写引擎参数，
   所以这个缺口有一部分是 schema 演进留下的。
6. 没有判断两个 harness 的数字差异是故意设计还是漂移——它们对应不同 case 集与不同输入
   长度，2304 与 2048 各自可能是为各自负载挑的。

### 7.130 `benchmarks/golden/golden.json` 的语料构成：12 个 ≤17 token 的短提示钉 192 个 token 位

发布门槛写的是"精度 12/12"。这个 12 是案例数，不是 token 数，两个数量级差得很远——

口径：

- 只读 `benchmarks/golden/golden.json` 本身（32211 字节、`schema_version` 1、
  `created_at` 2026-11-30T00:26:57+0800、生成它的 `git_commit` 是 `882232ae`）。
- 长度按 `prompt_token_ids` 与 `expected_token_ids` 的列表长度数，不按字符数。
- "一致性"用本机 `transformers` 的 Qwen3-0.6B tokenizer 把 `prompt` 重新编码，与
  `prompt_token_ids` 逐项比对。

| 项 | 值 |
| --- | --- |
| `accuracy_cases` | 12（`acc-01`..`acc-12`） |
| 每个案例的键 | 4 个：`id`/`prompt`/`prompt_token_ids`/`expected_token_ids`（12/12 齐全） |
| prompt token 数 | 4、5、5、5、6、7、7、7、7、9、17、17（合计 96，中位 7） |
| prompt 字符数 | 6 到 60 |
| `expected_token_ids` 长度 | 每个都是 16（合计 192） |
| `perf_cases` | 3：`decode_b1` 128 token、`decode_b8` 8 token、`prefill_512` 512 token |
| 生成参数 | `float32`、`temperature` 0.0、`ignore_eos` true、`max_new_tokens` 16 |
| prompt 重新编码不符 | 0/12 |

所以"精度 12/12"的实际覆盖面是：**96 个输入 token + 192 个被钉住的输出 token 位置**，
`greedy`、`ignore_eos`、固定跑 16 步。它钉的是"这 12 个短提示的前 16 步贪心解码与金标一致"，
不是模型质量，也不是长上下文能力。

语料的构成很偏口语化：12 条里 5 条英文常识单句（`The capital of France is`、`2 + 2 =`、
`The opposite of hot is`、`The quick brown fox jumps over the`、`1, 1, 2, 3, 5, 8,`）、
1 条 Python 代码开头（`def fibonacci(n):`）、1 条 SQL（`SELECT name FROM users WHERE age >`）、
1 条 haiku 指令、1 条 paged attention 解释指令、4 条中文（`机器学习的核心是`、`春眠不觉晓，`、
`用一句话解释什么是 KV cache：` 等）。语言是中英混排，任务类型是补全而不是问答。

精度侧与性能侧没有任何公共案例，长度也差一个量级：精度门最长的一条是 17 个 token，
性能门的 `prefill_512` 是 512 个 token，`decode_b1` 是 128 个。唯一落在精度区间里的是
`decode_b8` 的 8 个 token——所以"精度过了、性能也可能过"这件事，只在最短的 decode 路径上
有共同证据，prefill 路径的精度完全由性能门自己的 12/12 之外的机制兜着。

消费端只有一处：`benchmarks/check_accuracy.py:124` 把 `prompt_token_ids` 喂给引擎、
`:127` 用 `len(expected_token_ids)` 当 `max_tokens`、`:133` 逐 token 比对；exact 模式
（`:161`）要求 `exact == total` 且 `agreement` 为 1.0 且 `invalid` 为 0，`approx` 模式才用
`--min-exact` 的默认 10（`:35`）。门禁跑的是 exact，所以 12/12 是硬要求，没有"10 个也行"的余地。

`model` 块把权重、config、tokenizer 三个 sha256 都钉住了（`model_sha256` 以 `f47f7117` 开头），
`generation.git_commit` 记的是生成金标那次的提交。这意味着金标可追溯到"哪个权重 + 哪次提交"，
但**不可追溯到"用哪版引擎跑出来的"**——`generation` 块里没有引擎侧任何信息（对照 §7.129）。

这条口径抓不到什么：

1. "12"是案例数；192 个 token 位置里 0 个来自长上下文，不要把 12/12 读成"覆盖了 512 token 的 prefill"。
2. prompt 重新编码一致只证明 `prompt` 与 `prompt_token_ids` 没漂移，不证明 `expected_token_ids`
   在当前权重上仍然正确——后者正是门禁每次在验的东西（12/12 通过说明目前一致）。
3. 只统计了 `golden.json`；性能侧的 `max_tokens`、reps 在 `benchmarks/bench_gate.py` 里，
   不在这个文件里。
4. `--allow-approx` 是一条更松的路径，本节没统计它在历史门禁里被用过几次。
5. 没有量化 12 条 prompt 的语言/任务分布权重，只说"5 英文常识 + 1 代码 + 1 SQL + 1 haiku +
   1 指令 + 4 中文"这种逐条读出来的构成，任何"覆盖面"结论都该按条看而不是按比例读。
6. `created_at` 是金标文件的生成时间，不是权重或引擎的时间；后续若权重不变而引擎变，
   这个时间戳不会跟着动。

### 7.131 CI 两条流水线与本地门禁不是同一条路径：10 个脚本里只有 1 个会被 CI 跑

`.github/` 下只有两个 workflow，一共 198 行（`ci.yml` 136 行、`perf-gate.yml` 62 行）。
它们看起来像"门禁的自动化版本"，但实际覆盖面比本地循环窄得多——

口径：只读这两个 YAML，按 `run:` 块里的命令行与 `uses:` 步骤数；"脚本有没有被 CI 跑到"
按 `scripts/` 下的文件名是否出现在任一 YAML 里判断（字符串匹配，不看语义）。

| 项 | `ci.yml` | `perf-gate.yml` |
| --- | --- | --- |
| 触发 | push 到 `main`/`prerelease`/`bench-dev-*`；PR 到 `main`/`prerelease`；手工 | 只有 `workflow_dispatch` |
| 跑在哪 | `ubuntu-latest` | `[self-hosted, mini-vllm-perf]` |
| 超时 | 每个 job 25 分钟 | 45 分钟 |
| job 数 | 2（`test`、`harness`，后者 `needs: test`） | 1 |
| 步骤数 | 7 + 10 | 5 |
| Python | 矩阵 3.10 / 3.11 / 3.12 | 用 runner 自带的，不指定 |
| 单测 | `pytest -v --durations=10`（`ci.yml:65`） | `pytest -q`（`perf-gate.yml:44`） |
| 真权重 | 不加载，用 `tests/tiny_model.py` 造极小模型 | 要求 `/data/home/lucasbai/models/Qwen3-0.6B/model.safetensors` 存在 |
| 门禁 | 不跑 | 跑 `scripts/run_gate.py`（`perf-gate.yml:48`） |

`scripts/` 下 10 个 `.py` 里，出现在 workflow 文本中的只有 `run_gate.py` 一个。
剩下 9 个——证据检查、ledger 写入、发布、锁、发布态校验、registry、ledger 完整性、
版本快照、包初始化——**都不会被 CI 执行**，只在本地循环里跑。也就是说 CI 绿了
不代表 `check_evidence.py` 的 395 条告警基线被检查过，更不代表 ledger 行写对了。

反过来，`ci.yml` 的 `harness` job 端到端跑的是另一套几何：极小模型 + `--max-model-len 256`
+ `--kvcache-block-size 16` + `--num-kvcache-blocks 32` + `--max-tokens 8`（`ci.yml:96-101`），
再用 `benchmarks/bench_cpu.py` 的 `--scenario smoke` 跑 S0-S3（`ci.yml:104`）、
`benchmarks/make_report.py` 渲染报告（`ci.yml:108`）、最后 `ci.yml:111` 起断言产物非空且
`out_tok_s` 为正。这条链路的数值与 `benchmarks/bench_gate.py:219-227` 的
2048/32/256 完全不同（对照 §7.129），它验的是"入口没坏"，不是"性能没退化"。

`perf-gate.yml` 的默认参数只有三个：`rounds` 默认 `"2"`（`:11`）、`min_perf_index` 默认
`"1.03"`（`:15`）、`--reps 1`（`:52`）。本地发布循环用的是 `--reps 1 --rounds 4`，
而 `scripts/run_gate.py` 自己的 `--rounds` 默认是 4——三方里 perf-gate 的默认 2 是唯一的例外，
这正是证据检查 `workflow-gate-settings` 那一条已基线化的漂移告警所抓的东西
（9 个设置里 8 个与发布标准一致、1 个不一致）。

对 workflow 本身的机器校验也只覆盖到两个点：`ci-harness-claims` 读了 `ci.yml` 里 25 条断言、
25 条全部成立、0 漂移；`workflow-gate-settings` 读 9 个设置、1 个漂移。除此之外，
`ci.yml` 的触发条件、矩阵版本、超时、`permissions`、`concurrency` 都没有断言兜着。

这条口径抓不到什么：

1. "只被 1/10 个脚本引用"是字符串匹配；脚本可能通过被 import 间接进入 CI，本节没查 import 链。
2. 没有统计 CI 在真实 GitHub 上的历史通过率——只读 YAML，不读 Actions 记录。
3. `perf-gate.yml` 需要自托管 runner，没有该 runner 时 job 会一直排队；本节没说它最近跑过。
4. `rounds` 默认 2 与本地 4 的差异是"设置不同"，不是"CI 会算错"——两者的数值不可直接比较。
5. `ci.yml` 的矩阵覆盖 3.10-3.12，但本机是 3.11；CI 从没在 3.10/3.12 上验过真实门禁。
6. 25 条 `ci-harness-claims` 断言的是命令、脚本、flag 的存在性与报告关键词（`结论摘要`/
   `硬件探针`/`瓶颈定位`），不保证 smoke 数字有统计意义。

### 7.132 每轮被重写的派生产物面：7.5 MB 跟踪文件，`index.html` 一份 2.39 MB

发布流程每轮都会重渲染一批派生产物，它们全部在版本库里。这些文件不是源码，但占了
仓库里相当大的一块，而且每一次 cycle 都会让它们整份变动——

口径：只数 `benchmarks/results/` 下的派生产物，字节数按 `du -sb`、行数按 `wc -l`、
改动次数按 `git log --oneline -- <path>` 的提交条数（含合并提交，所以是"这条路径被写过的
提交数"，不是"轮数"）。

| 产物 | 行数 | 字节 | 改动提交数 |
| --- | --- | --- | --- |
| `benchmarks/results/dashboard/index.html` | 266 | 2388367 | 1253 |
| `benchmarks/results/dashboard/live-cycles-data.js` | — | 802355 | — |
| `benchmarks/results/dashboard/dashboard.json` | — | 247213 | — |
| `benchmarks/results/dashboard/live.html` | 631 | 49976 | 1197 |
| `benchmarks/results/dashboard/live-cycles.html` | — | 42886 | — |
| `benchmarks/results/dashboard/ledger-index.json` | — | 12077 | — |
| `benchmarks/results/PERF_TREND.md` | 994 | 527351 | 964 |
| `benchmarks/results/GATE_REGISTRY.md` | 1015 | 70669 | 909 |
| `benchmarks/results/figs/`（5 个 svg） | — | 91002 | — |
| `benchmarks/results/versions/`（`index.json` + 11 个 `vNNN`） | — | 3267343 | 6 |
| `benchmarks/results/RESULTS.md` | 168 | 9919 | 3 |
| `benchmarks/results/summary.csv` | 21 | 3077 | 1 |

合计约 **7.5 MB** 的跟踪字节：看板目录 3542874 B、版本快照 3267343 B、趋势两件
598020 B、图 91002 B。其中 `index.html` 266 行却有 2.39 MB——数据内联在页面里，
一次 cycle 就是整份 2.39 MB 的 blob 变动；`live-cycles-data.js` 802355 B 同理。
真正"有语义"的两份是 `PERF_TREND.md`（994 行）和 `GATE_REGISTRY.md`（1015 行）。

图里有两种生命周期：`perf_abs.svg`（24466 B）与 `perf_trend.svg`（59953 B）随每轮重渲染
（mtime 跟着 cycle 走）；`s1_threads.svg`/`s2_batch.svg`/`s3_prompt.svg`（2259/2527/1797 B）
是 `ci.yml` smoke 那一套的产物，停在 12 月 1 日 09:02，不随轮次动。

版本快照是第三层：`versions/index.json` 7588 B 加 11 个 `vNNN` 目录，每个目录 6 个文件
（`dashboard.html`/`ledger.jsonl`/`manifest.json`/`metrics.csv`/`README.md`/`trend.json`），
`v011` 单目录 961032 B。版本快照只在 accepted 时新增，所以它的改动提交数是 6 而不是近千。

`scripts/prelease_publish.py:656` 把可提交范围写成三个根加一个文件：`benchmarks/results/`、
`benchmarks/ledger/`、`benchmarks/figs/`，以及 `DERIVED_FILES` 里的 `benchmarks/PERF_TREND.md`。
最后这个路径**在仓库里不存在**——真实的趋势文件在 `benchmarks/results/PERF_TREND.md`，
由第一个根覆盖，所以这个单文件条目是死条目（对照 §7.118 的 CLI 开关口径：文档/配置里
仍写着但实际不生效的项）。

这条口径抓不到什么：

1. 字节数是当前工作树的大小，不是 git 对象库的增量；同样的 2.39 MB 在压缩后可能只有几十 KB。
2. "改动提交数"包含合并提交与 rebase 痕迹，不等于"渲染了这么多次"。
3. 只数了 `benchmarks/results/`；`benchmarks/ledger/` 下近千个 JSON 与 `gates/` 下的产物未计入 7.5 MB。
4. 没有判断这些产物该不该进版本库——本节只量体量与变动频率，不做取舍建议。
5. `index.html` 的内联数据格式未解析；"2.39 MB"是文件字节，不是有效载荷的字节。
6. `DERIVED_FILES` 里那条死路径是读代码时发现的，没有对应测试断言它必须存在。

### 7.133 文档面的一半是这本 runbook：39 份 11061 行，只有 8 份被证据检查读到

`docs/` 下有 39 份 Markdown、合计 11061 行。它们的体量分布极不均匀，而"被机器检查"的比例
比"被引用"低得多——

口径：行数按 `wc -l`；"引用"是其他 `docs/*.md`、`scripts/*.py`、`tests/*.py`、
`benchmarks/*.py`、`README.md` 里出现该文件名的次数（字符串计数，本文件自身不计）；
"被证据检查读到"是该文件名是否出现在 `scripts/check_evidence.py` 的源码里。

| 家族（按文件名前缀） | 份数 | 行数 |
| --- | --- | --- |
| `CYCLE_` | 1 | 5829 |
| `ANALYSIS_` | 23 | 2203 |
| `PROPOSAL_` | 5 | 810 |
| `RELEASE_` | 1 | 518 |
| `FINDING_` | 1 | 305 |
| `BRANCH_` | 2 | 279 |
| `CLOSED_` | 1 | 258 |
| `TEAM_` | 1 | 243 |
| `SCHEDULED_` | 1 | 199 |
| `DECISION_` | 1 | 175 |
| `OPTIMIZATION_` | 1 | 142 |
| `BALLOT_` | 1 | 100 |

`CYCLE_RUNBOOK.md` 一份就占 5829 行 = **52.7%** 的文档面。23 份 `ANALYSIS_*` 加起来 2203 行，
只相当于 runbook 的 38%；平均每份不到 96 行。第二厚的是 `RELEASE_STANDARD.md` 518 行。

引用分布：39 份合计被引用 348 次，中位数 3 次，**15 份只被引用 1 次**（基本是 `ANALYSIS_*`
里那些一次性分析）。引用最多的是 `RELEASE_STANDARD.md`（94 次），其次是 runbook 自己（34 次）、
`TEAM_PROTOCOL.md`（31 次）、`SCHEDULED_CYCLE_PROMPT.md`（25 次）、
`PROPOSAL_GATE_CALIBRATION.md`（23 次）、`CLOSED_DOORS.md`（18 次）。没有一份是 0 引用。

被证据检查读到的只有 8 份：`BALLOT_GATE.md`、`CLOSED_DOORS.md`、`CYCLE_RUNBOOK.md`、
`DECISION_PACKET_GATE.md`、`FINDING_THREAD_REACHABILITY.md`、`RELEASE_STANDARD.md`、
`SCHEDULED_CYCLE_PROMPT.md`、`TEAM_PROTOCOL.md`。剩下 31 份（其中 23 份是 `ANALYSIS_*`）
里的数字、表格与结论，没有任何机器校验兜着——它们可以随时与代码漂开而不触发告警。

所以文档面的结构是：**一半的字节是当轮累积的 runbook，四分之一的份数是一次性分析，
被检查的只有 8 份流程文档**。"文档写了"与"文档被验过"之间没有对应关系。

这条口径抓不到什么：

1. "引用"是文件名子串计数，路径写错但同名出现也会计入，反向漏计（写成相对路径的片段）同样存在。
2. 没有判断 15 份只被引用 1 次的分析是否仍然准确——本节只量引用次数，不读内容对不对。
3. 被证据检查"读到"不等于被断言：出现在源码里可能只是路径常量的一部分。
4. 行数含空行与表格分隔行，不区分正文密度。
5. 只数了 `docs/*.md`，`docs/` 下的非 Markdown 文件（图、json）没有计入。
6. 没有统计这些文档的最近修改时间，因此"是否还在维护"不在本节结论里。

### 7.134 `benchmarks/` 的 6823 行里，72.5% 是产物生成器，门禁本体只占 8.3%

`benchmarks/` 下只有 10 个 Python 模块，但它们的职责分成三类，体量差一个数量级——

口径：行数按 `wc -l`；"引用"是其他 `scripts/*.py`、`tests/*.py`、`.github/workflows/*.yml`、
`README.md` 与除本 runbook 以外的 `docs/*.md` 里出现该文件名的次数（排除 runbook，避免本节的
自引用抬高计数）；调用关系按源码里的路径常量与 subprocess/imprt 语句判定。

| 模块 | 行数 | 引用 | 职责 |
| --- | --- | --- | --- |
| `make_dashboard.py` | 1471 | 14 | 渲染 `dashboard/index.html` |
| `bench_cpu.py` | 1310 | 30 | 压测 harness（S0-S3） |
| `make_live_cycles.py` | 1155 | 12 | 逐轮看板的 shell + data |
| `make_report.py` | 1121 | 23 | 渲染 `RESULTS.md` 与图 |
| `make_live_dashboard.py` | 781 | 10 | 运行时看板 `live.html` |
| `bench_gate.py` | 371 | 22 | 门禁测量本体 |
| `make_trend.py` | 238 | 21 | `PERF_TREND.md` + `figs/*.svg` |
| `check_accuracy.py` | 195 | 16 | 12 案例金标比对 |
| `make_golden.py` | 180 | 0 | 生成 `golden/golden.json` |
| `__init__.py` | 1 | 0 | 包标记 |

分组合计（共 6823 行）：**产物生成器 4946 行（72.5%）**——`make_dashboard` + `make_live_cycles` +
`make_report` + `make_live_dashboard` + `make_trend` + `make_golden`；**压测 harness 1310 行（19.2%）**；
**门禁与精度 566 行（8.3%）**——`bench_gate` 371 + `check_accuracy` 195。生成器代码是门禁本体的
**8.7 倍**。

调用关系也是两极：门禁路径上 `scripts/run_gate.py:38` 把 `bench_gate.py` 记成路径常量、
`:761` 用 `sys.executable` 起 `check_accuracy.py` 子进程；发布路径上
`scripts/prelease_publish.py:58-59` 直接 `import` 生成器里的函数（`make_live_dashboard`、
`make_dashboard.load_cycles`/`load_versions`），而不是起子进程。

`make_golden.py` 是唯一**零引用**的模块：金标已经生成好了，之后没有人再调它；门禁只读
`golden/golden.json`（§7.130）。所以"精度门的语料从哪来"这个问题在代码里没有活路径，
只有一份被冻结的产物。

这条口径抓不到什么：

1. 行数不等于复杂度：`bench_gate.py` 371 行里包含几何、负载与采样三段逻辑，而生成器多是模板拼接。
2. "引用"是文件名计数，注释与文档里的提及也算，因此不代表真实调用。
3. 只数了 `benchmarks/*.py` 顶层模块，`golden/`、`results/`、`ledger/` 下的数据文件没有计入。
4. 分组是按文件名前缀判断的（`make_*` 即生成器），没有读每个模块的实际副作用。
5. 没有统计这些模块的测试覆盖；`make_golden.py` 零引用不等于零测试。
6. `prelease_publish.py` 同时用 import 与子进程两种方式驱动生成器，本节没有逐一核对每个生成器属于哪种。

### 7.135 测试套件的重心不在引擎：430 份用例里 301 份、63.3% 的行都在测证据检查器

`tests/` 下 430 个 `test_*.py`、62603 行。按文件名的第一目标分组，"测试什么"的分布极不均衡——

口径：按文件名前缀归组（`test_check_evidence*` 归"证据检查器"，`test_run_gate*`/`test_prelease_publish*`/
`test_cycle_guard*`/`test_ledger*`/`test_version_snapshot*` 等归"脚本/发布链"，引擎按模块名归组）；
行数按 `wc -l`；"用了什么"按文件文本里是否出现相应 token 计数。

| 目标 | 文件数 | 行数 | 行占比 |
| --- | --- | --- | --- |
| 证据检查器 | 301 | 39604 | 63.3% |
| 引擎模块 | 42 | 6967 | 11.1% |
| 其他 | 39 | 6867 | 11.0% |
| 脚本/发布链 | 31 | 6382 | 10.2% |
| server/CLI | 6 | 1464 | 2.3% |
| 采样参数 | 11 | 1319 | 2.1% |

单文件体量：中位 127 行，最短 53 行（`test_generate_sampling_params_length.py`），最长 1196 行
（`test_check_evidence_ledger.py`），其后是 819 行的 `test_make_report.py`、702 行的
`test_async_engine.py`、682 行的 `test_run_gate_in_flight.py`、673 行的 `test_check_evidence.py`。

运行形态也说明这套测试几乎不碰真计算：430 份里只有 38 份（8.8%）`import torch`、29 份（6.7%）
用 `tiny_model`、17 份（4.0%）提到真权重或 `Qwen3-0.6B`、2 份（0.5%）用 `skipif`；反过来
357 份（83.0%）用 `tmp_path`、27 份（6.3%）起子进程、48 份（11.2%）用 `monkeypatch`。
也就是说"pytest 全绿"这句话的主语，大半是**检查器的 301 份用例**，引擎本身只占 11.1% 的行。

这条口径抓不到什么：

1. 分组按文件名判断，一个文件可能同时测引擎与检查器；`test_check_evidence_*` 之外的"其他"里也有
   间接测检查器行为的用例。
2. 行数不等于断言数或运行时间；301 份检查器用例很可能大量是改一个 JSON 再断言一条告警。
3. "使用 tmp_path/子进程"是文本匹配，不代表该文件真的执行了外部命令。
4. 没有按执行耗时分层（39604 行的检查器用例与 6967 行的引擎用例谁跑得久，本节没说）。
5. 63.3% 只说测试代码的体量分布，不说明这些用例对发布安全的价值——检查器本身的正确性同样重要。
6. 本节是只读盘点，没有改动任何用例。

### 7.136 `gates/` 归档 930 轮 13.5 MB，但 86.7% 的目录里没有一条测量数据

`benchmarks/results/gates/` 是每轮的证据目录。它看起来"每轮都有归档"，但归档的绝大多数
只是记账 JSON，不是测量原始数据——

口径：只数 `gates/` 下的一级目录（930 个），以及每个目录里的**直接**文件（不含 8 个子目录）；
字节数按文件大小求和；"有没有测量数据"看该目录里有没有 `comparison.json`、`raw.json`
或 `accuracy.json` 三者之一。

| 项 | 值 |
| --- | --- |
| 一级目录 | 930 |
| 直接文件 | 3157 |
| 合计字节 | 13.51 MB（`du` 报 25 MB，差额是子目录与块对齐） |
| 每目录文件数 | 中位 3，最多 15（`121012`），4 个目录只有 1 个文件，无空目录 |
| 每目录字节 | 中位 7413 |
| 文件名出现次数 | `pytest.json` 912、`no_gate.json` 859、`proposals_decision.json` 580、`accuracy.json` 122、`comparison.json` 69、`raw.json` 65 |

三条覆盖率直接读得出来：

- **没有 `no_gate.json` 的目录 71 个**（`001005`、`002004`、`003246` …），这些是早期 schema 或
  半途失败留下的目录；
- 有 `comparison.json` 的只有 69 个，其中 4 个没有配套的 `raw.json`；有 `raw.json` 的 65 个；
- **既没有 `comparison.json` 也没有 `raw.json` 与 `accuracy.json` 的目录 806 个**，
  占 930 的 86.7%——这些轮次的归档只有 `pytest.json`/`no_gate.json`/`proposals_decision.json`
  这一套记账文件，没有任何可复算的测量向量。

最大的几个目录是特例：`121012` 15 个文件 0.15 MB、`063015` 13 个文件、`114408` 12 个文件 0.11 MB，
都是带探针脚本的轮次；单目录字节最多的是 `090007` 的 0.55 MB（只 7 个文件，含大 payload）。

这条口径抓不到什么：

1. "没有测量数据"不等于"这轮没测"——早期轮次可能把对比结果写进了 `ledger/`，本节只看 `gates/`。
2. 只数了一级目录的直接文件；8 个子目录（如 `raw/`）里的内容没有展开。
3. `du` 的 25 MB 与本节的 13.51 MB 不是同一口径（前者含子目录与块对齐），不要混用。
4. 71 个缺 `no_gate.json` 的目录是历史 schema 差异还是写入失败，本节没有逐一判定。
5. 文件数、字节数都不代表证据强度：一份 7413 字节的 `no_gate.json` 可能比 0.55 MB 的 payload 更可复算。
6. 没有统计这些目录的 mtime 分布，因此"归档是否仍在增长"不在本节结论内。

### 7.137 ledger 的 966 行有 37 个键，只有 20 个是每行都有的；最早 59 行连 `kind` 都没有

`benchmarks/ledger/` 下 966 个 JSON、合计 2.58 MB，是全部轮次的记账。把它当一张表看，
会发现"表结构"其实在演化，而且演化只往前、不回填——

口径：逐文件 `json.load` 后统计键名出现次数（966 行全部可解析）；`created_at` 取行内时间戳。

| 键出现次数 | 键 |
| --- | --- |
| 966（全量） | `schema_version`、`run_id`、`created_at`、`branch`、`proposal_id`、`agent`、`tl_approval`、`tl_signoff`、`decision`、`reason`、`notes`、`perf_index`、`candidate`、`baseline`、`metrics`、`accuracy`、`failure_reasons`、`gates`、`main_touched`、`gate_duration_s` |
| 907 | `kind`、`config`、`rounds`、`model`、`gate_artifact` |
| 900 | `provenance` |
| 10 | `changed_files` |
| 5 | `tl_approved`、`tl_proposal_id` |
| 4 | `test_suite` |
| 3 | `timed_path_untouched`、`candidate_changed_files` |
| 2 | `aa_sample`、`changed_files_note`、`loadavg`、`errata` |
| 1 | `cycle` |

缺 `kind` 的 59 行全部落在 **2026-11-30 00:55 到 14:35** 这不到 14 小时里——也就是记账的第一天，
之后 `kind`/`config`/`rounds`/`model`/`gate_artifact` 这 5 个键就成为固定结构（907 行），
`provenance` 晚一步（900 行，缺 66 行）。此后有人零星加的键都没有回填：
`changed_files` 10 行、`tl_approved` 5 行、`test_suite` 4 行、`timed_path_untouched` 3 行，
`aa_sample`/`changed_files_note`/`loadavg`/`errata`/`cycle` 各只有 1–2 行。

值域也值得记一笔：`decision` 是 rejected 929、timeout 17、accepted 11、inconclusive 9；
`kind` 是 `no_gate` 847、`gate_comparison` 60；`rounds` 有 805 行是 `null`、60 行是列表
（门禁的逐轮向量）、42 行是整数 0。所以"这轮跑了几轮"这个字段在 83% 的行里根本没有值。

这条口径抓不到什么：

1. 键计数不等于校验：有键不代表值非空，`rounds` 805 行 `null` 就是例子。
2. 缺 `kind` 的 59 行究竟是 schema 早期还是写入路径不同，本节只按时间戳归因，没读写入代码。
3. `decision` 的 4 个取值是这 966 行的实际分布，不代表 `record_ledger.py` 允许的取值集合。
4. `accepted` 11 行与版本号 v001–v011 一一对应这件事本轮没有逐行核对。
5. 2.58 MB 是文件大小求和，未去重、未计 git 压缩。
6. 那些出现 1–10 次的键是临时注记还是新 schema 的前身，本节无法判定。

### 7.138 `scripts/` 34996 行里 88% 是同一个文件：证据检查器 30805 行、450 个函数

`scripts/` 下有 10 个 Python 模块，合计 34996 行。其中一个文件占掉了接近九成——

口径：行数按 `wc -l`、字节按文件大小；"函数"是行首 `def` 的计数；"A 规则常量"是行首
`A` 加三位数字加下划线的模块级常量；"import"分行首与函数内两种。

| 模块 | 行数 | 字节 |
| --- | --- | --- |
| `check_evidence.py` | 30805 | 1472989 |
| `prelease_publish.py` | 979 | 44608 |
| `run_gate.py` | 809 | 37643 |
| `version_snapshot.py` | 745 | — |
| `cycle_guard.py` | 496 | — |
| `record_ledger.py` | 431 | — |
| `gate_registry.py` | 411 | — |
| `check_release_state.py` | 253 | — |
| `ledger_integrity.py` | 67 | — |
| `__init__.py` | 0 | — |

`check_evidence.py` 占 **30805/34996 = 88.0%** 的行数，其余 9 个模块合计 4191 行（12.0%）。
它的字节数 1472989 对 30805 行，平均每行约 47.8 字节——长行、密集的正则与内联数据。

结构上它是个"巨型单文件"：**450 个行首 `def`、0 个 `class`、121 个 `A\d{3}_` 模块级规则常量**
（第一个是 `:9918` 的 `A100_DOC`，指向本 runbook 自己）。整份文件只有**一行**顶层 import
（`:46`，一行里塞了 20 个模块：`argparse`、`ast`、`bisect`、`builtins`、`codecs`、`csv`、
`datetime`、`glob`、`hashlib`、`html`、`json`、`math`、`os`、`platform`、`random`、`re`、
`statistics`、`subprocess`、`sys`、`time`），另外 6 处在函数内部惰性 import
（例如 `:9161` 的 `importlib.util` 与 `:9162` 的 `pathlib`，用来在不触发 torch 的情况下加载模块）。

也就是说：发布门禁的"证据审查"这一整层，是一个 3 万行、450 函数、121 条规则常量、
零类的单文件；与之对照，真正跑性能的门禁本体 `run_gate.py` 只有 809 行。

这条口径抓不到什么：

1. 行数与函数数不代表检查强度：121 条常量不等于 121 条生效规则，有常量可能只被一条分支引用。
2. 0 个 `class` 是行首匹配的结果；文件里可能有内部类写在函数里，本节没有逐层解析 AST。
3. 只数了 `scripts/*.py`，`scripts/__pycache__` 与其它非 Python 文件没有计入。
4. "88%" 是行数占比，按字节算是 88.8%（1472989 对 1658432），两个口径不要混用。
5. 没有统计这个文件的历史增长曲线，因此"它为什么这么大"不在本节结论里。
6. 单行 import 20 个模块这件事只是格式事实，不构成对可读性的判断。

### 7.139 G4 登记表：968 条里只有 111 条被判过，59 个绿点可引用；23 条历史误记就是豁免集本身，两条规则从不互相翻案

`benchmarks/results/GATE_REGISTRY.md`（71160 字节）与 `benchmarks/results/gate_registry.json`（280385 字节）是 G4 复现性的唯一派生物，输入只有 `benchmarks/ledger/*.json` 和归档目录的存在性。它的价值不在"有多少绿点"，而在**同一个事实被两套规则各判一次**：`recorded_g4` 是不可变 ledger 里当时写下的值，`structural_g4` 是用今天的规则 `scripts.record_ledger.reproducibility` 对同一份存档证据重判的值。本节量这两套值在 968 条上的全部分歧面。

实测快照（`git ls-files` 之下的当前树；`gate_registry.json` 的 `entries` 逐条读）：

| 口径 | 计数 | 说明 |
| --- | ---: | --- |
| ledger 条目 / 登记表条目 | 968 / 968 | 一一对应，无遗漏也无多出 |
| `metrics` 字段 = `measured` | 88 | 归档证据里能解析出非空对象 |
| `metrics` 字段 = `null` | 869 | 字段不存在或为 null |
| `metrics` 字段 = `empty` | 11 | 写成 `{}`：能解析，但不携带任何东西 |
| 状态 `measured_clean` | 59 | **唯一可以当"G4 已评估且干净"引用的状态** |
| 状态 `measured_unstable` | 29 | 有 metrics，但结构规则判 false |
| 状态 `recorded_true_unmeasured` | 23 | 记录 true，今天重判是 None（历史误记，作废编号 G4-E1） |
| 状态 `not_assessed` | 857 | `—`：未测，不是通过也不是失败 |
| 被判过的条目 | 111 | 占 968 的 11.5% |
| `recorded_g4` = true / false / null | 82 / 29 / 857 | 三方合计 968 |
| `structural_g4` = true / false / None | 59 / 29 / 880 | 重判后 true 少了 23 条 |
| `recorded_g4` 与 `structural_g4` 不一致 | 23 | 全部是 `True → None` |
| `True → False` | 0 | 重判从不把绿点打成失败 |
| `False → True` | 0 | 重判也从不把失败救成绿点 |
| 不变量 `violations` | 0 条 | 边界之后没有一条 true + 空 metrics |

结构规则只有一问：**`metrics` 是不是一个非空对象**。`scripts/gate_registry.py:89` 的注释把这条写明——`measured_clean` 是唯一可引用的状态；`:112` 的三态判定先看 `recorded == structural and metrics == measured`，否则在 `structural is None` 且未测时按 `recorded` 分成"记录 true·未测"/"记录 false·未测"，剩下的才是 `contradiction`（该表 968 条里 0 条落入）。

23 条历史误记的构成（这 23 条不是抽样，是全量）：

- run id：`052008`、`060012`、`061009`、`065006`、`070004`、`071008`、`072008`、`073004`、`083006`、`084008`、`090005`、`091006`、`093004`、`100041`、`101004`、`102001`、`103009`、`110009`、`113036`、`114011`、`115006`、`125347`、`130009`。
- 时间跨度：`2026-11-30T05:25:08+0800` 到 `2026-11-30T13:17:01+0800`，全部早于边界 `131730`（该行自己是 `2026-11-30T13:33:44+0800`），即边界取严格大于。
- `metrics` 形态：`null` 13 条 / `empty` 10 条——"误记"不全是"根本没烧 gate"，有 13 条连 `metrics` 字段都没有。
- `evidence` 字段：`—` 17 条 / `no_gate.json` 6 条——6 条点名了归档文件，但那份 `no_gate.json` 里没有测量内容。

这 23 个 id 与 `gate_registry.json` 的 `invariant.exempt_run_ids` **是同一个集合**（集合相等，23 = 23）。也就是说"历史误记"和"豁免集"不是两份名单：豁免集是 `scripts/gate_registry.py:61` 里写死的 `frozenset`，`:60` 的注释声明新增误记会让 `tests/test_gate_registry.py` 失败，而不是被静默豁免。因此 `violations: []` 的分量来自"当前记账器不再产出 true + 空 metrics"，不来自"这 23 条被修好了"——它们是 append-only 的历史，删不掉，只能在派生物里作废。

`empty` 这一态还漏出一条：11 条 `{}` 里 10 条落在上面 23 条内，第 11 条是 `094009`，它的 `recorded_g4` 是 null，于是被判 `not_assessed` 而不是"误记"。可见 `{}` 与 `null` 在状态机上不是同一件事，差别在于当时有没有写 true。

`evidence` 字段的取值分布（968 条）：`no_gate.json` 862、`comparison.json` 67、`comparison.json+comparison_precommit_dirty.json` 2、`comparison_attempt1.json+comparison_attempt2.json` 1、`—` 36。那 36 条里有 18 条 `metrics` 是 `measured`（15 个绿点 + 3 个不稳定），即**G4 判定可以只凭 ledger 里的 `metrics` 字段成立，而不存在任何可打开的归档 JSON**：被判过的 111 条里有 35 条（31.5%）点不出归档文件。

按 decision 拆开看，绿点全部落在 accepted 与 rejected 两侧：accepted 11 条全部 `measured_clean`（0 条未测），inconclusive 9 条里 1 干净 / 5 不稳定 / 3 未测，rejected 931 条里 47 干净 / 24 不稳定 / 23 误记 / 837 未测，timeout 17 条全部未测。**没有任何一条 accepted 是未测的**——这条性质比"59 个绿点"更能说明门禁链路：合入的轮次一定带 metrics。

对一轮 release-safety 记录的意义：`GATE_REGISTRY.md` 的"968 条"不能读成"968 次可复现性评估"，能引用的只有 59 条，能复核判定过程的只有 76 条（111 减 35），其余 857 条是 `—`。而"59 个绿点"里也没有任何一条被统计意义上的 CV/rounds 检查过——`structural_g4` 只问 `metrics` 空不空。

**这条口径抓不到什么**：(1) `structural_g4` 是**今天**的规则对旧证据的重判，不是当时的实测；它不读 CV、不读 rounds、不读 `perf_index`，所以 `measured_clean` 只等于"当时留下了一份非空 metrics"，不等于"这一轮统计上干净"，那 29 条 `measured_unstable` 恰恰是"有 metrics 但规则判 false"，与本表 §7.137 的 rounds 空值率是同一件事的两面。(2) 36 条 `evidence` 为 `—` 的判定无法复核：登记表自己也不保证被判定的那一轮有可打开的归档 JSON，18 条绿点属于这一类。(3) 豁免集是硬编码 frozenset，本表既无法证明"其余 945 条都不是误记"，也无法证明将来不会有新误记——它只证明边界之后 `violations` 为空。(4) 本表只覆盖 ledger 里存在的轮次；§7.136 量到 71 个归档目录没有 `no_gate.json`，那些轮次若连 ledger 行都没有，就完全不在 968 里。(5) 857 条 `not_assessed` 不能读成"G4 失败"，`—` 是未测；把它们计入分母会让"绿点率"从 53.2%（59/111）掉到 6.1%，两个数都不是"G4 通过率"。(6) `empty` 与 `null` 的区别是记账器写法的化石，不是证据质量的分级——10 条 `{}` 和 13 条 null 在"没测量"这一点上等价，本表把它们分开只是为了让误记的成因可查。

### 7.140 dataclass 字段面：8 个类 65 个字段，80.0% 有默认值；Config 的 16 个字段里 5 个从没被任何调用方按名字设过，唯一的构造点是个静默过滤的 kwargs 透传

`mini_vllm/` 的 34 个模块里只有 **8 个 dataclass**，但它们承载了引擎的全部外部参数（`Config`）、采样契约（`SamplingParams`）、逐步上下文（`Context`）和对外返回结构（`outputs.py` 的 4 个类）。本节量三件事：字段有多少带默认值、这些默认值**有没有被调用方覆盖过**、以及库内唯一的 `Config` 构造点是怎么把 kwargs 变成字段的。

实测快照（AST 解析 `mini_vllm/**/*.py` 的 `ClassDef` + `AnnAssign`；调用点扫描 `mini_vllm/`、`tests/`、`benchmarks/`、`scripts/` 共 578 个 `.py`）：

| 类 | 模块 | 字段 | 必填 | 说明 |
| --- | --- | ---: | ---: | --- |
| `Config` | `mini_vllm/config.py:28` | 16 | 1 | `@dataclass(slots=True)`；唯一必填是 `model` |
| `SamplingParams` | `mini_vllm/sampling_params.py:86` | 11 | 0 | `slots=True`；全字段有默认值 |
| `Context` | `mini_vllm/utils/context.py:14` | 11 | 0 | `slots=True`；全字段有默认值 |
| `_ActiveRequest` | `mini_vllm/engine/async_engine.py:27` | 9 | 3 | 私有类；`request_id`/`prompt`/`params` 必填 |
| `RequestOutput` | `mini_vllm/engine/outputs.py:39` | 6 | 5 | 只有 `usage` 有默认值 |
| `CompletionOutput` | `mini_vllm/engine/outputs.py:21` | 5 | 0 | `token_ids` 用 `field(default_factory=list)` |
| `StepOutput` | `mini_vllm/engine/outputs.py:11` | 4 | 4 | 全必填，调度器全按位置构造 |
| `UsageInfo` | `mini_vllm/engine/outputs.py:32` | 3 | 0 | 三个计数都是 0 |

合计 **65 个字段**：`52` 个有默认值（80.0%），`13` 个必填（20.0%），其中 `2` 个是 `default_factory`（`CompletionOutput.token_ids` 在 `mini_vllm/engine/outputs.py:25`、`SamplingParams.stop_token_ids` 在 `mini_vllm/sampling_params.py:103`），`0` 个 `field(init=False)`，`0` 个 `ClassVar`。8 个类里 3 个开了 `slots=True`（`Config`、`SamplingParams`、`Context`），5 个没开。

必填的 13 个字段是：`Config.model`；`_ActiveRequest.request_id/prompt/params`；`StepOutput.seq/token_id/finished/finish_reason`；`RequestOutput.request_id/prompt/prompt_token_ids/outputs/finished`。注意 `RequestOutput.prompt` 的注解是 `str | list[int] | None` 却**没有**默认值——它是必填的，只是类型允许 None。

构造点分布（把 `Config`/`LLM`/`LLMEngine` 三类调用合并算 config 字段的设定面）：`SamplingParams` 180 处、`Config` 11 处、`Context` 9 处、`_ActiveRequest` 4 处、`RequestOutput` 3 处、`CompletionOutput` 3 处、`StepOutput` 3 处、`UsageInfo` 2 处，合计 215 处；合并 `LLM`/`LLMEngine` 后 config 侧共 64 个调用点。

`Config` 的 16 个字段被调用方**按名字**设过的只有 11 个（`model`、`max_num_batched_tokens`、`max_num_seqs`、`max_model_len`、`gpu_memory_utilization`、`device`、`dtype`、`enforce_eager`、`kvcache_block_size`、`num_kvcache_blocks`、`enable_prefix_caching`）。剩下 5 个**从来没有任何调用点按名字传过**：`tensor_parallel_size`、`eos`、`seed`、`served_model_name`、`hf_config`。但它们都不是死字段——`.name` 形式的属性读取计数分别是 `tensor_parallel_size` 5、`eos` 5、`seed` 25、`served_model_name` 4、`hf_config` 19（16 个字段全量读取合计 364 次，最多的是 `dtype` 77、`model` 62、`device` 36、`max_model_len` 29）。所以这 5 个字段的值**只可能来自 dataclass 默认值或库内改写**：`eos` 的默认 `-1` 在 `mini_vllm/engine/llm_engine.py:44` 被 `config.eos = self.tokenizer.eos_token_id` 无条件覆盖，即它的默认值永远读不到。

库内唯一的 `Config` 构造点是 `mini_vllm/engine/llm_engine.py:37`：

- `:36` 先算 `config_fields = {field.name for field in fields(Config)}`；
- `:37` 再 `Config(model, **{k: v for k, v in kwargs.items() if k in config_fields})`——**不在 16 个字段名里的 kwarg 被静默丢弃**，不报错、不告警；
- `:35` 的签名是 `__init__(self, model, trace=None, **kwargs)`，所以 `trace` 是显式参数，不受这个过滤器影响。

静态扫描 `LLM`/`LLMEngine` 共 53 个调用点，按名字出现的 kwarg 只有 10 种：9 种是 `Config` 字段（`enforce_eager` 41 次、`device` 35、`dtype` 35、`kvcache_block_size` 34、`max_model_len` 34、`num_kvcache_blocks` 34、`max_num_batched_tokens` 33、`max_num_seqs` 29、`enable_prefix_caching` 20），第 10 种是 `trace`（17 次，对应 `mini_vllm/engine/llm_engine.py:29` 起的类文档串）。也就是说**今天这个过滤器一个按名字的 kwarg 都没丢掉**；53 个调用点里有 33 个是 `**kwargs` 展开，静态看不到内容。

还有一类"默认值写了但没人按关键字传"的字段是 `_ActiveRequest` 与 `Context` 里的可变槽位：`queue`、`cancelled`、`seq`、`detokenizer`、`decode_memo` 都不是构造参数。其中 4 个靠构造后的属性赋值生效——`cancelled` 在 `mini_vllm/engine/async_engine.py:246`、`seq` 在 `:347`、`detokenizer` 在 `:356`、`decode_memo` 在 `mini_vllm/layers/attention.py:249`；只有 `queue`（`mini_vllm/engine/async_engine.py:32`）**从创建到销毁没有任何赋值点**，只在 `:191`、`:194`、`:234` 被读，读到的永远是默认的 `None`，而 `:191` 的判空分支正是"有 loop 但没有 queue"时的静默丢弃路径。

`StepOutput` 是另一个极端：4 个字段全必填、3 个构造点全按位置写（`mini_vllm/engine/scheduler.py:197`、`:203`、`:213`），一次关键字调用都没有。必填在这里表达的是"位置参数必须给满"，不是运行时校验——dataclass 不生成任何校验，`StepOutput(seq, None, False, None)` 里两个 None 都是合法值。

对一轮 release-safety 记录的意义：引擎的"可调参数面"不等于 `Config` 的 16 个字段。真正被门禁/基准碰过的只有 11 个按名字传过的字段，其余 5 个是 dataclass 默认值 + 库内改写的复合结果，读 `config.py:35-50` 的默认值并不能推出运行时值。这条与 §7.129 的引擎几何缺口是同一件事的两个方向：那边量归档里没记参数，这边量参数从哪里来。

**这条口径抓不到什么**：(1) `.name` 属性读取是正则计数，同名属性会被算在一起（`.seed` 在 578 个文件里可能指向别的对象），所以 364 是上界不是精确的字段读取数。(2) 33 个 `**kwargs` 展开的调用点静态不可知，任何"某字段从没被覆盖"的结论都只对**按名字**的写法成立——一个 `LLM(**cfg)` 里的字典键完全绕过本节。(3) 本节只认 `@dataclass` 装饰的类；`LLM`/`LLMEngine`/`Sequence` 这些普通类上的参数面（如 `Sequence.set_block_size`）不在 65 个字段里。(4) 扫描面包含 `benchmarks/results/gates/` 下 400+ 个历史探针脚本，它们是快照而非当前代码，删掉旧 gate 目录会让 215/64/53 这些计数单向变小。(5) 属性赋值写法的字段（`cancelled`/`seq` 等）在类型上仍是 `bool`/`object`，但"构造时给默认值、之后再改"这个模式让默认值退化成占位符——本节只能指出哪些字段是这种模式，不能判断某次运行的最终值。(6) `field(init=False)` 与 `ClassVar` 都是 0，说明这 8 个类没有刻意把字段藏在构造之外；但 `_ActiveRequest` 的私有性与 4 处外部属性赋值等价地绕过了构造契约，本节不算这种绕过的次数之外的语义。

### 7.141 `PERF_TREND.md` 的 970 行：perf_index 列 919 个数字里 832 个是默认的 1.000，三格案例数只有 88 行有；但那 88 行的算术全部自洽

`benchmarks/results/PERF_TREND.md` 的"轮次明细"表是这套系统对外最容易被引用的产物：970 行，每行 10 列。本节量的不是它的摘要（§7.6 已量"最新"取的是最后一次 accepted），而是**逐行四组数字的可解析性与自洽性**：`perf_index` 列、三格 `base→cand` 案例列、精度列，以及这三格能不能反推出第四格。

解析口径：按未转义的 `|` 切列（`benchmarks/make_trend.py:198` 会把行内 `|` 转义成 `\|`，直接 split 会切出 11–14 列的假行），970 行全部恰好 10 列；`→` 两侧以 `—` 为缺省标记。

| 口径 | 计数 | 说明 |
| --- | ---: | --- |
| 明细行 | 970 | 与 ledger 968 条不等，因为表按 entries 过滤后生成 |
| `perf_index` 列有数字 | 919 | 另 51 行是 `—` |
| 其中恰好写 `1.000` | **832** | 832 里 831 行的三格案例列全是 `—` |
| 其中非 `1.000` | 87 | 真实读数集中在这里 |
| 三格案例列全有数字 | **88** | 占 970 的 9.1% |
| 三格案例列全 `—` | 882 | 占 90.9% |
| 精度列 `12/12` | 116 | 其中 30 行没有吞吐数字 |
| 精度列 `None/None` | 851 | 该轮没有 accuracy 对象 |
| 精度列 `None/12` | 3 | `exact` 为 null 而不是 0 |
| 案例数字里 `perf_index` 范围 | 0.900 – 1.278 | 88 行的区间 |

于是第一件事实：**这张表的 `1.000` 大多不是读数**。919 个数字里 832 个是字面 `1.000`，而其中 831 行的三格全是 `—`——那是 release-safety/未烧门禁轮次的默认值。真正测到 1.000 的只有 1 行（`112001`，rejected，精度 12/12）。把 `1.000` 读成"与基线持平"会凭空造出 831 次测量。剩下的 87 个非 1.000 数字才是门禁读数，它们全部落在有案例数字的 88 行里（88 = 87 + 那 1 行真测的 1.000）——**两个集合的交叉是完整的**：没有一行有案例数字却缺 `perf_index`，也没有一行有非 1.000 的 `perf_index` 却缺案例数字。

第二件事实：那 88 行**算术自洽**。按 `perf_index = (b1比值 × b8比值 × (prefill基线/prefill候选))^(1/3)` 用表里显示的数字重算，88 行全部落在 1% 以内（0 行超出）；把显示精度也算进去（tok/s 保留 2 位小数、prefill 毫秒保留 0 位小数），可能的 `perf_index` 包络最宽 0.0021、中位 0.0011。也就是说这张表在 1.03 这条线上是**可判的**：没有任何一行的舍入包络跨越 1.03——一行写着 1.024 就是没过，写着 1.031 就是过了，不存在"四舍五入导致看不出来"的行。

第三件事实：88 行里 `perf_index ≥ 1.03` 的有 28 行，其中 11 行 accepted、2 行 inconclusive、15 行 rejected。所以"过 1.03 但没合入"在这张表里是常态（15 行），原因写在最后一列（CV 超限、rounds 不一致、单项回退等），不是表算错了。

精度列的 `None` 是**字面插值**：`benchmarks/make_trend.py:197` 用 f-string 直接拼 `acc.get('exact')`，缺失时打印 `None`。3 行 `None/12` 的 ledger 行里 `accuracy` 对象是 `{"passed": false, "exact": null, "total": 12, ...}`——accuracy 跑了、总数 12 在、exact 没写进去，所以显示成 `None/12`，既不是 0/12 也不是 12/12。851 行 `None/None` 则是连 `accuracy` 键都没有。

对一轮 release-safety 记录的意义：`PERF_TREND.md` 可以被当成"哪轮过线"的索引，但不能被当成"测量了多少轮"的证据。970 行里只有 88 行（9.1%）带三格案例数字，只有 119 行（12.3%）带精度结论；`1.000` 是这张表里最模糊的一个值，它同时代表"未烧门禁"和"测到持平"，而后者只有 1 行。

**这条口径抓不到什么**：(1) `1.000` 的歧义无法从表内消解——要区分默认值和实测值必须回去读 ledger 的 `metrics` 字段，本节只能指出 831/832 的分布。(2) 三格案例列的口径会**逐行切换**：`benchmarks/make_trend.py:190-193` 的取值是 `decode_tok_s` 或 `out_tok_s` 的 `or` 链，早期的行只有 `out_tok_s`（端到端，含 prefill），后期的行是 `decode_tok_s`；同一列在 970 行里不是同一个量，本节只验证了"表内算术自洽"，没有验证"跨行可比"。(3) prefill 一格是 `ttft_p50_ms`（`benchmarks/make_trend.py:194`），只有这一个百分位，`ttft_mean`/p99 不在表里。(4) 算术自洽只对 88 行成立，882 行没有数字可检验，本节的"全部一致"不能外推到那 882 行。(5) 显示精度虽然够判 1.03，但不足以分辨 1.02 与 1.03 之间的细微差别，也不保留原始 CV/rounds，所以"为什么没过"仍必须读最后一列散文或 ledger。(6) 本表由 `benchmarks/make_trend.py` 每次发布重生成，行数随 accepted/rejected 增长而增长，上面的 970/919/832/88 是**当前快照**，不是常量。

### 7.142 976 个周期分支：100% 叫 agent1，词序有两种，813 个 run id 全部对得上 ledger；只有 2 个 ledger 基名找不到同名分支

分支名是这套流程里唯一"人可读的 run 索引"：`cycle_guard.py start` 按 `<HHMMSS>-agentN` 造名字，ledger 按同一个 run id 落文件。本节量的就是这两套命名**对不对得上**——不是 `git cherry` 的落地判据（§7.116 已量 ahead 分布），而是"从名字能不能找回记录、从记录能不能找回名字"。

实测快照（`git for-each-ref refs/heads` + `benchmarks/ledger/*.json`；当前树，含本轮在飞分支）：

| 口径 | 计数 | 说明 |
| --- | ---: | --- |
| 本地分支总数 | 980 | 其中 `bench-dev-improved-*` 976 |
| 非周期分支 | 4 | `main`、`prerelease`、`dash-live-cycles`、`attn-kv-015004-backup` |
| `<id>[-rN]-agentN` 词序 | 968 | 本轮 `cycle_guard.py` 的默认形状 |
| `<id>-agentN-rN` 词序 | **8** | 重试后缀写到 agent 后面：`010008`、`042006`、`052008`、`063006`、`065006`、`084008`、`091006`、`143001` |
| agent 编号 = 1 | **976** | agent2–agent8 一次都没出现过 |
| 重试后缀 r1 / r2 / r3 / r4 | 812 / 129 / 29 / 6 | 812 + 129 + 29 + 6 = 976 |
| 分支名里的不同 run id | 813 | 976 个名字只落在 813 个 id 上 |
| ledger 行数 / 去重基名 | 971 / 815 | 基名 = 去掉 `-rN` 后的 id |
| 有同名分支的 ledger 基名 | 813 | 2 个没有 |

第一件事实：**8 个 worker 的分工在分支名上一个都没留下**。976 个周期分支全部是 `agent1`，`agent2`–`agent8` 的出现次数是 0。也就是说无论一轮里几个 worker 提过案，收尾时只存在一条以 agent1 命名的分支，TL 批准的施工全部落在这条分支上——"8 个只读 worker + 1 个 TL"是账本里的结构（§7.128 量过 572 个 decision 文件），不是 git 里的结构。

第二件事实：**重试后缀有两种词序**。`cycle_guard.py` 造的默认形状是 `bench-dev-improved-<id>-rN-agent1`（968 条），但有 8 条写成 `bench-dev-improved-<id>-agent1-rN`，全部是 `-r2`。两种词序都能被人读懂，但任何按 `-rN` 位置写死的正则只会认出其中一种：本节第一版用 `^bench-dev-improved-(\d{6})(-r(\d+))?-(agent(\d+))$` 解析，968 条命中、8 条落空，落空的正是上面那 8 个 id。

第三件事实：**名字与记录几乎完全对齐**。813 个分支 id 全部能在 `benchmarks/ledger/` 找到行（0 条孤儿分支）；反过来 815 个 ledger 基名里有 813 个能找到同名分支，缺的 2 个是 `011820` 与 `20261130-004831`——**没有任何同名分支**的 run id：`20261130-004831` 是第 1 轮 accepted（`PERF_TREND.md` 第一行），`011820` 是第 3 轮 accepted；两条都记在 ledger 与趋势表里，但它们的施工分支已经不在 `refs/heads` 下。

第四件事实：**重试是成对出现的**。685 个 id 只有 1 条分支；128 个 id 有 ≥2 条（最多 4 条：`135001`、`170002`、`171001`、`180002`、`181001`、`191001`）。r2 分支 129 条、r3 29 条、r4 6 条，说明"跳过 r2 直接 r3"的 id 不存在——每个多分支 id 都先有 r2。ledger 侧是 121 个基名有 >1 行、最多 4 行；两边差 7 个 id，其中 6 个正是第二种词序那批（`042006`、`052008`、`063006`、`065006`、`084008`、`091006`），第 7 个是本轮 `185003`——分支已建、ledger 行在写作时还没落盘。

对一轮 release-safety 记录的意义：分支名与 ledger 的 join 是 100% 单侧的（每个分支都有 ledger 行），但反方向不是（2 个 ledger 基名找不到同名分支）。所以"某轮找不到分支"不能读成"那轮没施工"——accepted 的两轮恰恰没有分支。而"976 个分支"也不能读成"976 次尝试"：813 个 id 里 685 个只有一条分支。

**这条口径抓不到什么**：(1) 本节只比名字，不比内容；一个分支名对得上 ledger 行，不代表它的提交与那一轮的 `changed_files` 一致。(2) 3 个"缺分支"的结论依赖 `refs/heads` 的当前状态——分支可能被删过，而删除在 git 里不留痕迹，本节无法区分"从没建过"和"建过又删了"。(3) `20261130-004831` 这种自带日期前缀的 run id 与 `<HHMMSS>` 六位格式不同，任何按 6 位数字写死的解析都会把它漏掉，本节是人工列出的。(4) 词序二的那 8 条是否来自同一个生成路径，本节没有查 `cycle_guard.py` 的命名代码差异，只报告了词形。(5) 计数随每轮变化：本轮自己的分支已计入 976，但 `185003` 的 ledger 行在写作时还没有落盘，所以"813 vs 815"与"128 vs 121"这两个差在收尾后会各自变一位。(6) 本节不判断这些分支该不该留；按合同失败也保留分支，删除与否是人的决定。

### 7.143 KV 块池的 4 条不变量在 6300 多次分配里全绿，但索引里常驻的"僵尸条目"能占满池子的三成七；每回收一块还要线性扫一遍块表

`mini_vllm/engine/block_manager.py` 221 行、`scheduler.py` 214 行，是整棵树里唯一"有状态、会泄漏、会算错"的一段：块被谁引用、前缀哈希表指向哪、自由表还剩几块。本节不加载模型，直接用抛脚本驱动 `BlockManager`（只依赖 numpy 与 `Sequence`），量四件事：不变量成不成立、索引条目与实际占用差多少、回收一块的扫描代价、以及门禁那 128 块池子到底装得下几条满长序列。

**四条不变量**（每一步操作后都查一遍）：`used_block_ids` 恰等于 `ref_count > 0` 的块集合（`block_manager.py:58` 与 `:117`/`:124` 的断言口径）；自由表与占用集不相交；两者之和恒等于块总数；`ref_count` 不为负。36 组随机工作负载（6 个种子 × 300 步 × 池 8/16/64/256/1024/4096 六档）外加 55 组大池、`block_size=16`、关前缀缓存的工作负载，共 6300 多次分配、7000 多次解码步、5000 多次回收：**违反 0 次**。

| 池大小 | 分配 | 复用块 | 有复用的分配 | 拒绝 | 回收 | 僵尸条目峰值 | 索引条目 | 最后自由块 | 每次 handoff 扫描块数 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 | 473 | 164 | 120 | 263 | 418 | 4 | 6 | 2 | 4.5 |
| 16 | 484 | 231 | 173 | 226 | 420 | 4 | 11 | 6 | 8.5 |
| 64 | 467 | 232 | 160 | 0 | 423 | 38 | 46 | 48 | 30.4 |
| 256 | 467 | 232 | 160 | 0 | 423 | 97 | 123 | 240 | 72.6 |
| 1024 | 467 | 232 | 160 | 0 | 423 | 97 | 123 | 1008 | 290.5 |
| 4096 | 467 | 232 | 160 | 0 | 423 | 97 | 123 | 4080 | 1162.0 |

第一件事实：**`hash_to_block_id` 里有大量指向自由块的条目，这是设计而不是 bug**。`_deallocate_block`（`:123-138`）刻意不删哈希表项——被回收的块 KV 还在，下次同前缀的请求可以整块复用（`_allocate_block` 真回收时才 `_retract_hash`，`:118`）。代价是索引条目的"僵尸"部分可以很大：池 256 时峰值 97 条（37.9% 的池），池 1024/4096 时也是 97 条（工作负载本身只有 97 个不同前缀指纹，与池大小无关）。所以"索引表有多大"不能读成"缓存里有多少活前缀"。

第二件事实：**门禁那 128 块池子只装得下 14 条满长序列，而 `max_num_seqs` 写的是 32**。`benchmarks/bench_cpu.py:576`/`:578`/`:579` 把 `max_model_len` 定成 2304、`num_kvcache_blocks` 定成 128、`max_num_seqs` 定成 32。每块的字节数由 `model_runner.py` 的 `_kv_block_bytes` 给出：2 × 28 层 × 256 槽 × 8 个 KV 头 × 128 维 × 4 字节 = 58,720,256 B（56.0 MiB），128 块合 7.0 GiB、32768 个 token 槽。一条 2304 token 的请求要 ceil(2304/256) = 9 块，128 // 9 = 14 条，只占 `max_num_seqs` 的 43.8%。CPU 上那套自动定容路径（`model_runner.py:233-252`：`worst_case` 是 160 × 512 = 81920 块，再被可用内存的一半除）在门禁里一次都不跑——`bench_cpu.py` 显式传了 `num_kvcache_blocks`，`config.num_kvcache_blocks <= 0` 那个分支进不去。

第三件事实：**每回收一块都要扫一遍块表**。`_handoff_hash`（`:92-98`）在"这个块正持有索引项"时 `for other in self.blocks` 线性找活着的孪生块。实测每次 handoff 平均扫 0.28 × 池大小的块（池 4096 时 1162 块/次）；8 条双块序列的回收耗时从池 64 的 0.31 µs 长到池 4096 的 1.00 µs。门禁池 128，量级是 0.32 µs/次、扫约 60 块/次——单看可以忽略，但它与池大小同阶，任何"把池调大"的提案都要连带这笔。

第四件事实：**池子越小，拒绝越多，而注释里写的"白收一个块"的假拒绝一次没出现**。池 6/8/12/16/32 各跑 8 个种子 400 步，`can_allocate` 被调 1465/1428/1241/781/692 次，返回 -1 的分别是 741/687/480/80/0 次；其中"命中前缀但命中块全在自由表上、因而没被折扣"（`:157-158` 只给 `used_block_ids` 里的块折扣）的情形 **0 次**——即注释 `:84-86` 描述的那种假拒绝，在本节的 5607 次尝试里没被触发。这不能说它不存在，只能说这批工作负载没构造出来。

对一轮 release-safety 记录的意义：`Scheduler.stats()`（`scheduler.py:50-58`）报 6 个数——`waiting`、`running`、`num_kvcache_blocks`、`num_free_kvcache_blocks`、`kv_cache_usage`、`preemptions`；其中 `kv_cache_usage`（`block_manager.py:74-75`）只按自由表算，**把索引里那批可复用的僵尸块全算成"空闲"**。归档侧：门禁产物里 0 条真测量（66 份提到 `kv_cache_usage` 的 gates 文件全是散文与注释），只有 `benchmarks/results/raw/` 的 34 份 jsonl 记了 `kv_usage_peak` 与 `preemptions` 两个改名后的字段（`benchmarks/bench_cpu.py:75-76`）。

**口径**：(1) 块管理器的驱动是手写工作负载，不是 `Scheduler` 真调度：预填一步到底、解码一 token 一步、回收/抢占按概率触发，`num_scheduled_tokens` 的推进顺序照 `postprocess`（`scheduler.py:187-193`）写。(2) "僵尸条目"= `hash_to_block_id` 里指向 `used_block_ids` 之外的值；一个块 id 最多出现一次，所以它天然 ≤ 池大小。(3) 扫描块数是**最坏上界计数**：只要 `_handoff_hash` 进了循环就记 `len(self.blocks)`，与实际提前返回的迭代次数不同。(4) 块字节数按 fp32 算（2 字节的 dtype 会让每块减半，池容量翻倍）。(5) 拒绝率表里的"假拒绝"判据是"命中块全部不在占用集，且自由块数 + 命中块数 ≥ 需求块数"。(6) 耗时是单进程一次 `time.perf_counter` 循环 500 次取均值，没有剔除调度噪声。

**这条口径抓不到什么**：(1) 本节直接 import `BlockManager`，绕过了 `Scheduler` 与 `ModelRunner`，所以"调度器在真实负载下会不会抢占"（`preempt`，`scheduler.py:166-171`）只在池 8/16 两档里以 263/226 次拒绝间接体现，没有门禁负载的抢占计数。(2) 不变量只覆盖块表算术，不覆盖 KV 内容正确性：块被复用后 KV 是否真的等于那份前缀，要靠 golden 用例，不在这里。(3) `hash_to_block_id` 的键是 64 位 xxhash，碰撞概率被当成 0；`can_allocate` 里那道 `token_ids` 相等复核（`:154`）正是为碰撞写的，本节没构造碰撞。(4) 128 块池与 2304 上下文的代数只算了容量，没算 `max_num_batched_tokens` 对单步的约束，也没算分块预填把长 prompt 摊到多步的情形。(5) `_handoff_hash` 的扫描是"每块一次"，但一节里没有量多序列同时回收时的总开销，只有单块均值。(6) 池 8/16 的拒绝率不能外推到门禁：门禁负载是 3 个固定 case、8 条并发，与本节随机长度分布不同。

### 7.144 采样参数 schema 的 11 个字段里有 9 个带校验、21 处 raise：46 个畸形输入全部落在 ValueError，只有 4 个被放过，其中 2 个是故意的归一化

`mini_vllm/sampling_params.py` 219 行是引擎里唯一"对外接口的形状定义"：`/v1/completions` 与 `/v1/chat/completions` 的 body 直接映射到 `SamplingParams` 的 11 个字段（`:96-107`），校验全在 `__post_init__`（`:109-206`）里。本节把畸形输入逐个喂进去，量的是"契约到底守不守得住"——注释里反复强调的一件事是：**这些校验必须抛 `ValueError`**，因为只有 `ValueError` 被映射成 400，其他异常会穿到 `_engine_loop` 里把 worker 线程钉死。

| 口径 | 数量 |
| --- | ---: |
| 文件行数 | 219 |
| dataclass 字段 | 11 |
| 带校验的字段 | **9** |
| 无校验的字段 | 2（`ignore_eos`、`skip_special_tokens`） |
| `raise` 站点 | 21 |
| 模块级上限常量 | 4（`_MAX_SEED`、`_MAX_TOP_K`、`_MAX_STOP_SEQUENCES`、`_MAX_STOP_TOKEN_IDS`） |
| 专门测这批校验的用例文件 | 5 |
| 这些文件里的 `def test_` | 32 |
| 这些文件里的 `pytest.raises` | 21 |
| 本节喂进去的畸形输入 | 46 |
| 抛 `ValueError` | **42** |
| 抛其他异常（TypeError / OverflowError） | **0** |
| 被接受 | 4 |

第一件事实：**"只抛 ValueError"这条契约，在 46 个输入上一个反例都没有**。注释里点名过的三个历史坑——`[None]` 与 `[{"a": 1}]` 的 `TypeError`、`[float("inf")]` 的 `OverflowError`——在 `stop_token_ids` 那批（`:176-190`）之后已经全部改判成 `ValueError`；本节把 `None`、`"7"`、`True`、`1.5`、`[-1]`、长度 129 的列表逐个喂进去，得到的都是 `ValueError` 与点名字段的消息。

第二件事实：**被放过的 4 个里，只有 2 个是文档写明的归一化**。`top_k=0` 在 `:127-128` 被改写为 -1（注释说 vLLM 也这么干），`stop=""` 与 `stop=[...]` 在 `:145-146`/`:169` 被统一成列表并丢掉空串——这两个都是"接受并改写"。另外两个没有任何注释背书：`temperature=True` 被接受（`math.isfinite(True)` 为真，布尔值当 1.0 用），`stop_token_ids=[-1]` 被接受（`:186-190` 只查 `numbers.Integral`，不查范围，而采样出的 token id 永远是非负的，所以这条永远不命中）。

第三件事实：**布尔值在两类字段上的待遇相反**。`top_k`/`max_tokens`/`min_tokens` 走 `_require_int`（`:76-84`），`True` 被显式拒绝；`seed` 在 `:136-137` 也显式拒绝 `bool`。但 `temperature`/`top_p`/`repetition_penalty` 走 `_require_finite`（`:44-62`），`True` 通过——`math.isfinite(True)` 是 `True`，于是 `temperature=True` 等价于 1.0，`repetition_penalty=True` 等价于 1.0。同一个 body 里 `top_k=True` 是 400、`temperature=True` 是 200，形状不一致，但都不改结果语义。

第四件事实：**边界值与文档一致**。`greedy` 判据是 `temperature <= 1e-5`（`:213-215`），实测 0、1e-6、1e-5 全为 greedy，1.00001e-5 起不是；`check_seed_overflow`（`:87-98`）在 `seed=2^63-2, n=3` 与 `seed=2^63-1, n=2` 上各抛一次、在 `n=1` 上不抛。

第五件事实：**归档侧看不到这套 schema 被用过**。门禁那 3 个 case 全部走 `benchmarks/bench_cpu.py:612` 的 `SamplingParams(temperature=0.0, max_tokens=max_tokens, ignore_eos=True)`，HTTP 压测那处（`:1086`）也是 `temperature: 0`——9 个带校验的字段里，门禁实际设了 3 个、且都是常量。`benchmarks/results/gates/<id>/no_gate.json` 的 `config` 键是 `null`，34 份 raw jsonl 也不记 `temperature`。所以"采样参数校验"这件事在归档里 0 条痕迹：没有一条门禁记录能证明它的 body 走的是哪条校验路径。

对一轮 release-safety 记录的意义：这份 schema 是本轮唯一"对外契约 + 硬校验"同时存在的地方，它的守门方式是**把错误挡在 `Sequence` 与 KV 块之前**（`:145-152` 的注释写明 detokenizer 的构造发生在 admission 的 `try` 之外）。本节量到 42/46 的畸形输入落在 `ValueError`、0 个漏成 `TypeError`，说明这条边界当前是完整的；但它同时也是"归档无法复核"的那一类——门禁固定用 `temperature=0.0`，任何校验回归都不会让 `perf_index` 或精度掉一格。

**口径**：(1) 46 个输入是手工枚举的"每字段 3–6 个坏值"，不是模糊测试，覆盖的是类型错、越界、NaN/inf、容器形状四类。(2) "带校验的字段"按 `__post_init__` 里是否出现该字段名判定，`stop` 的实际校验比字段名多两条（类型与长度上限）。(3) `raise` 站点用 `grep -c "raise "` 数，包含 `_require_finite`/`_require_int` 里那 3 处。(4) "被接受"不等于"合法"：4 个里 `temperature=True` 与 `stop_token_ids=[-1]` 是本节判定的未校验，不是文档承诺的归一化。(5) 用例计数只算 5 个 `test_sampling_params_*` 文件，`test_sampler_seed.py`（11 个用例）测的是 RNG 而不是 schema，未计入。(6) 消息文本的覆盖用"测试文件里是否出现该消息前缀"判定，不区分 `match=` 与普通断言。

**这条口径抓不到什么**：(1) 本节直接构造 `SamplingParams`，没有走 HTTP 层，所以"哪个异常真的会变成 400"是读代码得出的（`ValueError` 映射），没有起服务实测。(2) 只验"抛不抛/抛哪类"，没验消息文本是否点名字段——21 处消息里本节只抽查了 `stop_token_ids` 一条。(3) `top_k` 的 int32 上限（`_MAX_TOP_K` = 2^31-1）与 `ModelRunner.prepare_sample` 的真实溢出点之间只查了常量相等，没有把张量构造跑一遍。(4) `stop` 的 4 条上限、`stop_token_ids` 的 128 条上限只测了"超一条被拒"，没测性能主张里那三个纳秒级扫描（`:21-33` 注释给的 8.5 ms/token 等数字是作者当时量的，本节未复现）。(5) `ignore_eos`、`skip_special_tokens` 两个无校验字段没测行为，只报告了"无校验"。(6) 本节不判断这些校验该不该更严（比如 `stop_token_ids` 该不该拒绝负数），只报告现状。

### 7.145 异步引擎 519 行里有 9 个公开入口、2 个 fatal 置位点、3 个守卫：注入一次 forward 异常后，3 个协程里 2 个立刻拒答，`shutdown` 与 3 个属性 3 个同步方法照常工作

`mini_vllm/engine/async_engine.py` 是引擎唯一的并发外壳：一个工作线程跑 `LLMEngine`，一个 event loop 逐请求投递。它的失败模型是"**一次就行**"——工作线程里任何未捕获的异常都把它钉进 `_fatal`，之后所有新请求被拒，而不是只坏掉那一条。本节用 tiny 模型起真引擎，故意让 `step` 抛一次异常，把公开面逐个点一遍。

| 口径 | 数量 |
| --- | ---: |
| 文件行数 | 519 |
| 类 | 2（`_ActiveRequest` `:27`、`AsyncLLMEngine` `:41`） |
| `def` 总数 | 28 |
| 公开入口 | **9**（3 属性 + 3 同步方法 + 3 协程） |
| 私有方法 | 18 |
| `_fatal` 置位点 | **2**（`:310` 捕获异常、`:315` 线程意外退出） |
| `_fatal` 初始化 | 1（`:59`） |
| `_raise_if_fatal` 调用点 | **3**（`:121` 经 `_raise_if_closed`、`:206` `generate`、`:255` `abort`） |

公开面 9 个入口：属性 `engine`（`:69`）、`config`（`:74`）、`tokenizer`（`:79`）；同步方法 `stats`（`:83`）、`fatal_error`（`:88`）、`is_fatal`（`:92`）；协程 `generate`（`:199`）、`abort`（`:254`）、`shutdown`（`:258`）。

实测（tiny 模型、`max_model_len=128`、16 块池，两个正常请求各 3 个输出后注入 `step` 异常）：

| 入口 | fatal 之后 |
| --- | --- |
| `generate` | 抛 `RuntimeError: engine is in a fatal state: injected forward failure` |
| `abort` | 抛 `RuntimeError`（被 `:255` 拦下，连取消都做不到） |
| `shutdown` | **正常返回**；连续调两次也返回 |
| `stats` | 正常返回 9 个键 |
| `engine` / `config` / `tokenizer` | 正常返回 |
| `fatal_error` | 返回原始 `RuntimeError`，消息就是注入的那句 |
| 再发一个 `generate` | 仍抛 `RuntimeError` |

第一件事实：**fatal 是"全机"而不是"单请求"**。一次 `step` 异常之后，3 个协程里 2 个立刻拒答（`generate`、`abort`），只有 `shutdown` 还能走完——这正是 `:96-105` 那个 `_fatal_runtime_error` 的语义：把原始异常包成 `RuntimeError` 并把真身挂在 `__cause__` 上（实测 `fatal_error()` 返回的 `RuntimeError` 消息是注入的原话，`__cause__` 也是 `RuntimeError`）。所以调用方看到的永远是一句"引擎坏了"，具体坏在哪要读 `__cause__` 或日志。

第二件事实：**3 个同步方法故意不查 `_fatal`**。`stats`、`fatal_error`、`is_fatal` 全都没有 `_raise_if_fatal` 守卫（3 处守卫分别在 `:121`、`:206`、`:255`），所以引擎已经死掉时它们照常返回值——这不是漏网，而是设计：`is_fatal()` 必须能在 fatal 之后被调用，否则调用方无从判断该不该重起进程。

第三件事实：**`shutdown` 是唯一在 fatal 之后仍然幂等的入口**。实测连调两次都返回，且它不经过任何守卫；`_shutdown` 事件与 `_control` 队列（`:258-280`）走的是与控制消息同一条路，与 `_fatal` 无关。这条对演算是关键的：fatal 之后 `shutdown` 可用，意味着进程可以体面退出而不是只能被杀。

第四件事实：**归档侧只有定性叙述，没有这张表**。`benchmarks/results/` 里 85 份产物提到 `fatal`，其中 `benchmarks/ledger/064432.json` 的 `reason` 写得最细（"raising IncrementalDetokenizer 构造 → worker 线程死 → 所有并发请求失败 → 之后所有请求在 `_raise_if_closed` 被拒"），但没有任何一份产物记过"哪些入口还活着"的逐项清单；本节补的就是这个——它与 §7.144 是同一个失败面（schema 校验必须抛 `ValueError` 正是为了让异常落在 admission 的 `try` 里而不是 `_engine_loop` 里）。

**口径**：(1) 故障用 `eng.engine.step = lambda: raise` 注入，等价于"forward 抛一次"，不等价于真实的张量异常（后者会带 traceback 与更大的现场）。(2) 公开入口按"是否出现在 `mini_vllm/server/api_server.py` 与 `examples/api_client.py` 里"外加源码可见性判定，`stats`/`fatal_error`/`is_fatal` 算公开是因为它们在文档与测试里被外部调用。(3) "正常返回"只断言没抛异常，不断言返回值内容（`stats` 的 9 个键是实测的键名）。(4) 两次实测各用独立进程与独立 tiny 模型目录，第一份只跑单请求序列，第二份跑 3 并发；第二份的 3 个请求在注入前已各自跑到 `max_model_len` 上限收尾，所以没有观察到"在飞请求被 fatal 打断"。(5) 行数与 `def` 数是当前树的静态计数，随重构变化。(6) 用例计数只取 4 个直接相关的文件，`test_api_server.py` 的 37 个用例多数走 HTTP 层，不能逐个算作对 `AsyncLLMEngine` 的覆盖。

**这条口径抓不到什么**：(1) 注入点在 `step`，绕过了 `_submit`/`_process`/`_emit` 的真实失败路径，所以"detokenizer 构造抛 TypeError"这条历史路径没有被复现。(2) 没有量 fatal 之后 `_fail_pending`（`:170`）对在飞请求的分发：本节没有构造出"故障时还有请求在跑"的时序。(3) 没有量线程生命周期：第二份实测里 `_thread.is_alive()` 在 fatal 置位瞬间仍为真（`finally` 还没跑完），所以"线程何时真正退出"本节没给出结论。(4) 没有验证 HTTP 层把这些 `RuntimeError` 映成什么状态码，`api_server.py` 的错误封装在上一节（§7.144）之外，本节未测。(5) 一次 fatal 之后引擎不能复位，本节没尝试"重建引擎实例"这条恢复路径。(6) 归档里 85 份提到 `fatal` 的产物本节只读了 `064432` 与 `052241` 两份，其余是计数。
### 7.146 HTTP 错误信封：4 个 handler、5 个调用点，422 一律改写成 400，`code` 只出现在 401

§7.144 量的是 `SamplingParams` 抛什么，§7.145 量的是 fatal 之后引擎里还剩什么，两者都停在
Python 层。这一节走完最后一公里：`mini_vllm/server/api_server.py`（735 行、10 个路由装饰器）
把异常折算成什么状态码、什么 JSON 键，以及哪些失败**不**走统一信封。

**静态面。** `create_app` 内部有一个 `error_response`（`:703-709`）和 4 个异常处理器：
`ValueError` `:711`、`HTTPException` `:715`、`Exception` `:719`、`RequestValidationError`
`:728`。`error_response` 有 5 个调用点：`:392`（500，词表大小不可用时拒绝 token-id 校验）、
`:713`（400）、`:717`（透传 `exc.status_code`）、`:726`（500）、`:733`（400）。信封本体只有
两个键，`message` 与 `type`（默认 `invalid_request_error`）；`code` 只在显式传入时才出现
（`:706-708`），而全文件只有一个地方传它。整份文件 10 处 `raise HTTPException`，**10 处全都
带 `detail=`**（8 处 400、1 处 404 在 `:329`、1 处 500 在 `:209`）。剩下 3 个状态码绕过
`HTTPException`：401 由 `_unauthorized` `:96-99` 自己拼 `JSONResponse`，503 由 `/health`
`:296-303` 自己拼，500 兜底由 `unhandled_error_handler` `:719-726` 出。

**四种信封 + 两种非信封。**

| 来源 | 状态码 | 顶层键 | `type` |
| --- | --- | --- | --- |
| `value_error_handler` `:711-713` | 400 | message, type | invalid_request_error |
| `http_error_handler` `:715-717` | 原样透传 | message, type | invalid_request_error |
| `validation_error_handler` `:728-733` | 400 | message, type | invalid_request_error |
| `unhandled_error_handler` `:719-726` | 500 | message, type | server_error |
| `error_response(500, ...)` `:392` | 500 | message, type | server_error |
| `_unauthorized` `:96-99` | 401 | message, type, code | invalid_request_error（`code` 为 invalid_api_key） |
| `/health` `:296-303` | 503 | status, uptime, detail | 无，不是 error 信封 |
| SSE 生成器 `:504` 与 `:660` | 200 | error | engine_error |

**实测：17 个请求，10 个 400、6 个 200、1 个 404。** tiny 模型（`max_model_len` 128、
`num_kvcache_blocks` 64、`served_model_name` 为 tiny、`default_max_tokens` 8）跑
`fastapi.testclient.TestClient`。

| 请求 | 状态码 | 信封键 | message 首段 |
| --- | --- | --- | --- |
| POST completions body 为空 | 400 | error | prompt: Field required |
| prompt 为空串 | 400 | error | prompt must contain at least one token |
| prompt 为整数 5 | 400 | error | prompt.str: Input should be a valid string |
| prompt 为单元素浮点列表 | 400 | error | prompt.str: Input should be a valid string |
| max_tokens 为 0 | 400 | error | max_tokens: Input should be greater than or equal to 1 |
| temperature 为串 | 400 | error | temperature: Input should be a valid number, unable to parse |
| top_k 为布尔 true | 200 | choices 等 6 键 | 接受（布尔被当成整数 1） |
| stop 为整数列表 | 400 | error | stop.str: Input should be a valid string |
| stop_token_ids 为浮点列表 | 400 | error | stop_token_ids.0: Input should be a valid integer |
| stop_token_ids 为负一 | 200 | choices 等 6 键 | 接受（同 §7.144） |
| model 为 other | 200 | choices 等 6 键 | 原样回显 other |
| prompt 为 200 个连续整数 | 400 | error | prompt token id 128 is outside the model vocabulary |
| chat 的 messages 为空 | 400 | error | messages must not be empty |
| GET models 下未知 id | 404 | error | model 'nope' not found |
| GET health | 200 | status, uptime | ok |
| GET metrics | 200 | 纯文本 | Prometheus HELP 行 |
| GET 根路径 | 200 | docs, endpoints, message, model, version | mini-vllm API server |

11 个错误响应里，10 个是两键信封，只有 401 是三键。也就是说 `error.code` 这个字段在
`/v1` 的所有请求错误上都是**缺省**的，客户端按 `code` 分支只能识别鉴权失败。

**422 被吞掉，而且只报第一条。** Starlette 与 FastAPI 对 `RequestValidationError` 的原生态
是 422，`validation_error_handler` `:728-733` 把它改成 400，并且只取 `exc.errors()[0]`。实测
一个同时非法 4 个字段的 body（prompt、max_tokens、temperature、n）在 pydantic 层产生 **7 条**
错误（`prompt.str`、`prompt.list[str]`、`prompt.list[int]`、`prompt.list[list[int]]`、
`max_tokens`、`temperature`、`n`），HTTP body 里只出现第一条 `prompt.str: ...`。处理器还把
`loc` 里的 `body` 段过滤掉（`:731-732`），所以字段名前面没有 `body.` 前缀。37 个测试文件里
`422` 出现 0 次，30 条 `status_code` 断言分布是 200 十五条、400 十条、401 两条、404 一条、
500 一条、503 一条 —— 这条改写从未被断言过。

**`model` 字段不校验。** `/v1/completions` 与 `/v1/chat/completions` 都做
`body.model or served_model_name`（`:428`），任意字符串原样回显并写进响应；404 只发生在
`/v1/models/{model_id}` `:329`。同一个 `model` 值在两个端点上得到相反结论，是这份实现里
唯一一处"同一个参数两种语义"。

**流式请求遇到 fatal 得到的不是 SSE。** `_refuse_fatal_stream` `:104-115` 在 handler 里、早于
`StreamingResponse` 构造（`:437-443` 先调用它，`:444` 才返回流），抛出的 `RuntimeError` 落到
`unhandled_error_handler`。实测把 `engine.step` 换成抛 `RuntimeError` 之后：非流式请求
500 `server_error`，`stream` 为 true 的请求同样 500 且 `content-type` 是 `application/json`，
body 是 `internal server error`。所以 `:504` 那个 `engine_error` 的 SSE 分支在 fatal 场景下
走不到 —— 它只覆盖"流已经开始、生成途中才坏"的时序。同期 `/health` 是 503，
`detail` 是 `simulated engine crash`，键是 status、uptime、detail 三个，不是 error 信封。

**鉴权：只有 `/health` 是公开的。** `PUBLIC_PATHS` `:125` 是单元素 `frozenset`，中间件
`:276` 对非公开路径先判 `_authorize`。实测 11 条路径（根路径、docs、openapi.json、metrics、
version、v1 下的 models 与两个 models 子路径、两个 tokenize 端点、health）里 10 条返回 401
并带 `WWW-Authenticate: Bearer`，只有 `/health` 是 200。`/docs` 与 `/openapi.json` 也被门禁
挡住，注释 `:120-124` 明说这是有意的。

**顺带修 §7.123 的一处错。** §7.123 的登记表写「`HTTPException` 10 条，且都不带消息」。
条数是对的，不带消息是错的：10 个 `raise HTTPException` 站点全部用 `detail=` 关键字给消息
（常量 6 处，f-string 4 处，分别在 `:329`、`:401-405`、`:419-421`、`:567-570`），而
`http_error_handler` `:717` 正是拿 `str(exc.detail)` 当 `message`。那份登记表抽取消息时只认
位置参数，`detail=` 关键字被整类漏掉，于是 10 处被判成"无消息"。

**这条口径抓不到什么**：(1) 只跑了 tiny 模型，词表边界来自 tiny 的 vocab 而不是 0.6B 的
151936，所以 `prompt token id 128 is outside ...` 这条在真实门禁配置下的阈值没有量。(2)
`:392` 那条 500 从未被触发 —— 它要求"请求里带 token 列表且词表大小拿不到"，本节只做了静态
阅读。(3) 401 只测了无 key 与错 key 两种输入，`_authorize` `:128-135` 的大小写与空白变体
（`startswith("bearer ")` 加 `split` 加 `strip`）没有逐格验证。(4) 框架级错误没测：405、
`/openapi.json` 被挡之后的 `WWW-Authenticate` 之外的头、以及 `http_error_handler` 透传
非 400 状态码的路径只有 `:329` 的 404 一例。(5) SSE 中途失败（`:504` 与 `:660`）只做了静态
阅读，没有构造"流已开、生成器内抛错"的时序，所以那两条 `engine_error` 的实际 body 未实测。
(6) 客户端侧没量：没有验证 openai SDK 对两键信封与缺省 `code` 的解析行为。

**口径**：状态码与信封键取自 `TestClient` 的响应对象，「信封键」是 JSON 顶层键排序后的集合，
计数单位是一个请求；`type` 与 `code` 的取值来自响应 body 内 `error` 子对象；静态条数是
`raise HTTPException`、`@app.exception_handler`、`error_response` 调用点的字面出现次数。

### 7.147 成功路径的请求契约：46 个字段、8 个未知字段一律放行，`finish_reason` 的 `abort` 会漏记 usage

§7.146 量的是失败面，这一节量成功面。`mini_vllm/server/protocol.py`（103 行、6 个类、46 个
字段）决定"什么请求算合法"，`Scheduler._finish_reason`（`:174-184`）与
`AsyncLLMEngine._usage`（`:512-519`）决定"成功后报什么"。三者的口径彼此不一致，且不一致处
都能在 HTTP 响应里直接看到。

**静态面。** 6 个类：`CompletionRequest` 16 字段、`ChatCompletionRequest` 18、`ChatMessage` 3、
`TokenizeRequest` 3、`DetokenizeRequest` 3、`Usage` 3。`_LENIENT = {"extra": "allow"}`
（`:7`）挂在**前 5 个类**上，`Usage` 没有 —— 入参宽松、出参严格。两个生成类共享 14 个字段，
差集是 3 个：`ChatCompletionRequest` 多 `messages`、`max_completion_tokens`、
`chat_template_kwargs`，`CompletionRequest` 多 `prompt`。`ChatCompletionRequest.effective_max_tokens`
（`:80-82`）让 `max_completion_tokens` 优先于 `max_tokens`，这是唯一一处同一语义两个字段名的
地方。

**8 个 OpenAI 参数被静默接受，输出逐字节相同。** 拿 `prompt` 三个 token、`max_tokens` 3、
`temperature` 0 作基线，逐个塞入下表字段，全部 200、`choices` 与基线相等、usage 也相等。

| 未知字段 | 状态码 | 与基线 choices 相同 | 说明 |
| --- | --- | --- | --- |
| echo | 200 | 是 | 不回显 prompt，文本与基线完全一样 |
| best_of | 200 | 是 | 不参与候选数，`n` 才是 |
| logprobs | 200 | 是 | 响应里 `logprobs` 恒为 null（`api_server.py:457`） |
| presence_penalty | 200 | 是 | 不参与采样 |
| frequency_penalty | 200 | 是 | 不参与采样 |
| logit_bias | 200 | 是 | 不改 logits |
| user | 200 | 是 | 不进日志也不进产物 |
| suffix | 200 | 是 | 不支持补全后缀 |

这条口径的实际后果：客户端把 `echo` 与 `logprobs` 当契约用时会拿到"没有报错、也没有内容"的
响应，而不是 400。`extra: "allow"` 只保证不炸，并不保证语义 —— 注释 `:6` 把 `presence_penalty`
与 `logit_bias` 当作"我们没实现所以放行"的例子，实测它们确实既不报错也不生效。

**`finish_reason` 的三个值都是真的，但 `length` 会吃掉 `stop`。** tiny 模型贪婪解码，prompt 三个
token（`w10 w11 w12`），模型前三个 token 是 36、25、17；下表 14 行全部来自
`LLMEngine.generate` 的返回字典（键只有 `finish_reason`、`prompt_token_ids`、`text`、
`token_ids`）。

| 参数 | reason | token_ids 条数 | text 字符数 | text |
| --- | --- | --- | --- | --- |
| max_tokens 1 | length | 1 | 3 | w36 |
| max_tokens 4 | length | 4 | 16 | w36 w25 w17 w125 |
| max_tokens 4 且 ignore_eos | length | 4 | 16 | 同上 |
| min_tokens 3 且 max_tokens 8 | length | 8 | 32 | 前 8 个 |
| min_tokens 8 且 max_tokens 8 | length | 8 | 32 | 前 8 个 |
| stop_token_ids 含第 3 个 token | stop | 3 | 7 | w36 w25 |
| stop_token_ids 含第 3 个 token 且 max_tokens 3 | length | 3 | 11 | w36 w25 w17 |
| stop_token_ids 为 eos（1） | length | 10 | 40 | 前 10 个 |
| stop 为 w17 且 max_tokens 10 | stop | 3 | 8 | w36 w25 加尾空格 |
| stop 为 w17 且 max_tokens 64 | stop | 3 | 8 | 同上 |
| stop 为 zzz | length | 6 | 24 | 前 6 个 |
| stop 为空串 | length | 4 | 16 | 前 4 个 |
| max_tokens 64 自然结束 | stop | 54 | 204 | 前 54 个 |

四条可核对的事实。(1) `_finish_reason`（`:174-184`）把长度判定放在 stop 判定**之前**，所以
"最后一个允许的 token 恰好是 stop token"返回 `length` 而不是 `stop`（第 7 行）。(2) 触发 stop 时
**stop token 留在 `token_ids` 里但从 `text` 里被剥掉**：第 6 行 3 个 token、7 个字符，两者差一个
token 的宽度。(3) 字符串 stop 截断后**保留尾随空格**（第 9、10 行是 8 个字符而不是 7 个），
`stop` 为空串等于不设 stop（第 12 行）。(4) 自然 eos 在第 54 个 token 上命中，返回 `stop`，
说明 eos 路径确实可达；而把 `config.eos` 事后改指到第 3 个 token 并**不**改变判定 ——
`Scheduler` 在构造时就把 `eos` 抄走了（`scheduler.py:22`），改配置不会追溯生效。

**usage 与 text 的错位。** `_usage` 报的是 `seq.num_prompt_tokens` 与
`seq.num_completion_tokens`（`:512-519`），即**计 token 而不计字符**，所以触发 stop 的那次请求
usage 是 3/3/6，而 `text` 只有 2 个 token。同一批请求在 HTTP 层的实测：

| 请求 | usage 三段 | choices | 备注 |
| --- | --- | --- | --- |
| max_tokens 1 | 3 / 1 / 4 | 1 | 正常 |
| max_tokens 4 | 3 / 4 / 7 | 1 | 正常 |
| stop_token_ids 含第 3 个 token | 3 / 3 / 6 | 1 | 计数含被剥掉的 stop token |
| stop 为 w17 | 3 / 3 / 6 | 1 | 同上 |
| n 为 3 且 max_tokens 2 | 3 / 6 / 9 | 3 | completion 是 3 份之和，prompt 只计一次（`api_server.py:461-463`） |
| prompt 为 token 列表 | 3 / 2 / 5 | 1 | 与字符串 prompt 一致 |
| chat 且一个用户消息 | 6 / 2 / 8 | 1 | 模板把 2 个 token 的正文变成 6 个 |
| 流式且 include_usage 为假 | 无 usage 帧 | 4 个非空 delta | 4 个 delta 帧加一个 DONE 帧，共 5 帧 |
| 流式且 include_usage 为真 | 3 / 4 / 7 | 4 个非空 delta | 多一帧空 choices 的 usage（`api_server.py:533-551`） |

另外两处不一致：离线 `LLMEngine.generate` 的返回字典**根本没有 usage 键**（只有 4 个键），
所以"离线结果能对账 token 数"这件事不成立；`echo` 不生效，`prompt_tokens` 永远只算 prompt，
不会因为 echo 而变大。

**`abort` 是第三个真实值，但它漏记 usage 且不还块。** 用异步接口在收到第 3 个 delta 后
`await engine.abort(request_id)`，流里最后一条是 `finish_reason` 为 `abort`、`finished` 为真、
3 个 token 的输出。随后立刻读 `stats()`：`requests` 1、`prompt_tokens` 0、`generation_tokens` 0，
而 `running` 仍是 1、`num_free_kvcache_blocks` 是 63（总 64）。原因是 abort 走
`_finish(state, "abort")`（`:337`、`:354`、`:383`），这条路径**没有** `:483-484` 那两行累加，
也没有把序列从 scheduler 的运行集里摘掉，于是 `/metrics` 与 `/health` 旁边那套计数会把每一次
abort 记成"没花 token、还占着一个块"。

**口径**：字段数用 AST 数 `AnnAssign`；三条 finish_reason 与 usage 数字取自
`LLMEngine.generate` 的返回字典与 `/v1/completions` 的响应 body；未知字段实验以"`choices` 与
基线逐字节相等"为判据；abort 实验用 `AsyncLLMEngine` 的异步生成器加 `abort`，读 `stats()` 的
时刻是生成器退出之后。计数单位是一个请求。

**这条口径抓不到什么**：(1) 只跑了 tiny 模型与 greedy，温度大于 0 时 `finish_reason` 的分布
（尤其 eos 与 stop 谁先到）没有做统计，`n` 大于 1 时也只有 3 份样本。(2) `abort` 只测了"生成
中途 abort"一种时序；请求还在 waiting 时 abort、以及 fatal 触发的 `_abort_all`（`:317`）都
未实测，后者的 usage 归零可能是对的（从未 admitted）。(3) 未知字段只测了 8 个，`response_format`
`tools` `tool_choice` `parallel_tool_calls` 这些会改变响应形状的字段没有逐一验证；`/v1/chat/completions`
的 `tools` 尤其值得单独一节。(4) `stop` 与 `stop_token_ids` 同时给时的优先级没有测；`stop` 列表
里多个串的先后顺序也没有测。(5) 块泄漏只看了 `num_free_kvcache_blocks` 一个数，没有确认那个
块会不会在后续请求里被回收，也没有测 abort 之后 `running` 是否还继续被 `step` 推进。(6)
`logprobs` 恒为 null 是静态阅读加实测响应，但没有验证"客户端传 `logprobs` 时服务端是否应该
拒绝"这条设计取舍。

### 7.148 采样可复现性：seed 的 9 条不变量全部成立，`repetition_penalty` 改了 logits 却在 48 条序列里只改 1 条

§7.147 量的是"响应里报什么"，这一节量"同样的请求会不会得到同样的 token"。这个问题的答案决定
门禁与回归能不能建立在"逐位对账"上，而 `mini_vllm/engine/model_runner.py` 里有一段专门为此写的
代码（`mix_seed_with_step` `:36-54`），注释把设计意图讲得很细，但没有一条实测。

**静态面。** 三条链：请求的 `seed` 经 `SamplingParams.greedy` 判断后进
`prepare_seeds`（`:599-613`），后者对第 n 个生成 token 用
`mix_seed_with_step(seed, num_completion_tokens)` 混合；`_candidate_params`
（`server/api_server.py:190-200`）给 `n` 个候选发 `seed + j`；`Sampler.forward`
（`layers/sampler.py:107-200`）在 `temperatures <= 1e-5` 时直接 argmax，否则按
`logits / temperature` 做 top-k、top-p、softmax 后抽。未播种的行用 `-1` 作标记
（`prepare_seeds` `:606-614`），整批都未播种时返回 `None`，不建张量也不改采样分支。

**9 条不变量，全部成立。** tiny 模型、prompt 三 token、temperature 1.0、`max_tokens` 6，
除注明外都在同一个引擎实例上跑。

| 不变量 | 测法 | 结果 |
| --- | --- | --- |
| 同 seed 可重复 | seed 7 连跑 3 次 | 三次逐位相同 |
| 与批组成无关 | 单独跑 与 4 行同批 与 反序同批 | 三者相同 |
| 与未播种请求同批不扰动 | 批内夹一条未播种请求 | 两条播种行都不变 |
| 新引擎实例同结果 | 同进程新建引擎再跑 seed 7 | 相同 |
| 预填方式不影响 | `max_num_batched_tokens` 从 256 降到 4 | 相同 |
| 不同 seed 产出不同 | seed 1 到 16 | 16 条互不相同 |
| 未播种则不可复现 | 同一请求连跑 8 次 | 8 条互不相同 |
| 温度 0 时 seed 无关 | seed 1、2、3 且温度 0 | 3 条相同 |
| 步混合不破坏前缀 | 同 seed 下 `max_tokens` 3 与 6 | 前 3 个 token 相同 |

另外四条边界也成立：`seed` 为 0 不等于未播种（两者产出不同，且 0 自身可重复）；`min_tokens`
设为 4 不改变前 4 个 token；`seed` 取 `2^63 - 1` 时仍可重复且与 seed 7 不同；HTTP 层
`n` 为 3 时三个候选的文本**逐个等于**单独发 `seed` 7、8、9 的结果，`n` 为 2 的结果是 `n` 为 3
的前两条 —— `_candidate_params` 的 `seed + j` 承诺是可验证的。

**四个采样开关的有效性并不一致。** 同一 prompt、8 个 seed、8 个 token，逐个开关扫一遍：

| 开关 | 取值 | 与默认值产出相同的 seed 数 | 8 条序列的互异度 |
| --- | --- | --- | --- |
| temperature | 0.2 | 1 | 8 |
| temperature | 0.5 | 5 | 8 |
| temperature | 2.0 | 6 | 8 |
| top_p | 0.9 | 8 | 8 |
| top_p | 0.5 | 6 | 8 |
| top_p | 0.1 | 1 | 8 |
| top_k | 1 | 0 | 1（等于温度 0 的输出） |
| top_k | 3 | 3 | 8 |
| top_k | 10 | 1 | 8 |
| repetition_penalty | 0.5 | 8 | 8 |
| repetition_penalty | 1.5 | 8 | 8 |
| repetition_penalty | 10.0 | 8 | 8 |

两处值得单独记。`top_k` 为 1 的输出与温度 0 的 argmax 逐位相同（`[36, 25, 17, 125, 21, 51]`），
说明"top-k 截到 1 等价于贪心"这条直觉在实现里成立；`top_k` 取 0 与取 -1 输出相同，都等于
不设 top-k —— 0 不是"截到 0 个"，是被当作关闭。

**`repetition_penalty` 是唯一一个"接上了却没效果"的开关。** 3 个 prompt 乘 8 个 seed 乘 2 个
取值（0.5 与 10.0）共 48 条序列，与 `repetition_penalty` 为 1.0 的对照相比只有 **1 条**不同。
为了排除"根本没接上"，把 `_apply_repetition_penalty`（`layers/sampler.py:36-52`）用一次性
猴补丁包了一层：`repetition_penalty` 为 10.0 的一次 4 步生成里，函数被调用 4 次、4 次都真的
改了 logits、最大改动量 **2.42**；而在同一层壳上观察 `repetition_penalty` 为 1.0 的那次生成，
4 次调用全部走 `:51-52` 的 no-op 早退（`token_ids` 为 `None`，因为
`prepare_sample` `:584-597` 只在有行偏离 1.0 时才铺 `token_ids` 与 `cu_seqlens`）。也就是说
惩罚确实进了 logits，却没有改变抽样结果 —— 本节记录这个事实，机制留给下一轮。

**口径**：token 序列取自 `LLMEngine.generate` 的 `token_ids`，逐位比较用元组相等；"互异度"是
去重后的序列条数；开关对照固定 prompt、seed 1 到 8、`max_tokens` 8、temperature 1.0（温度行
除外）；猴补丁只用于观察调用次数与 logits 改动量，不改变被观察函数的行为。

**这条口径抓不到什么**：(1) 全部在 CPU 与 fp32 上跑，`maybe_compile` 的编译路径与 CUDA 图
抓取路径未覆盖，GPU 上 `torch.multinomial` 的实现差异可能让"逐位可复现"不成立。(2) 只用了
tiny 随机权重，logits 分布比真实 0.6B 尖锐得多，所以"top_p 0.9 不改变任何 seed"这类结论
不能外推到 0.6B；温度 0.5 与 1.0 有 5/8 相同也大概率是模型尖而非实现问题。(3) `repetition_penalty`
只扫了 0.5、1.5、3.0、10.0 四个值，机制未定位，所以"没效果"是实测结论而不是成因结论；也没有
验证惩罚是否只作用于 prompt token 而不含已生成 token。(4) 没有测**跨进程**复现：同进程新建
引擎成立，不同解释器进程、不同 `PYTHONHASHSEED`、不同线程数下是否逐位相同本节没跑。(5) `n`
候选只在 HTTP 层验证了文本相等，没有验证 `seed + j` 在 `j` 很大时的溢出行为（`SamplingParams`
把 seed 限在 `2^63 - 1`，`seed + j` 可能越界，本节未构造）。(6) 没有量并发：`abort` 或
fatal 之后同一个 seed 是否还能复现，本节没测。


### 7.149 命令行只有 2 个子命令、19 和 20 个选项：12 个引擎开关与 `Config` 默认值逐一相同，但真正可复现的按请求 `seed` 在 CLI 上没有入口

前面几节量的是引擎与 HTTP 的行为，这一节量"从终端敲进去的那一层"：`mini_vllm/server/cli.py`
（139 行）是 `python -m mini_vllm` 唯一的目的地（`mini_vllm/__main__.py:5`），它既是文档里
`mini-vllm serve` / `mini-vllm generate` 两个示例的实现，也是"离线跑一遍"与"起服务"共用的
参数面。它没有任何测试直接覆盖（end-to-end 用例走的是 API 与引擎），所以下面每一条都是实测。

**静态面。** `build_parser`（`server/cli.py:47-77`）建 2 个子命令：`serve` 有 20 个 argparse
action（19 个选项加 `-h`），`generate` 有 21 个（20 个选项加 `-h`），根解析器 3 个：`-h`、
`--version`、以及 `required=True` 的 `command`（`:50`）。19/20 个选项里只有 3 个是
`store_true`（`--enforce-eager`、`--no-prefix-caching`、`--ignore-eos`），2 个是 `required`
（`--model`、`--prompt`），`--prompt` 还是 `action="append"`（`:69`），所以"批量"就是重复写
该参数。两个子命令共享 `_add_engine_args`（`:14-27`）的 12 个开关，`_engine_kwargs`
（`:30-44`）把这 12 个原样翻成一个 kwargs 字典；`Config` 有 16 个字段，CLI 能碰到的 12 个之外，
`eos` 与 `hf_config` 完全没有选项，`served_model_name` 只由 `serve` 自己的
`--served-model-name`（`:56`）设置，`generate` 侧没有对应物。

**默认值逐一对账。** 12 个 CLI 默认值与 `Config` 的 dataclass 字段默认值**逐一相同**
（`max_num_seqs` 512、`max_num_batched_tokens` 16384、`gpu_memory_utilization` 0.9、
`tensor_parallel_size` 1、`kvcache_block_size` 256、`num_kvcache_blocks` -1、`seed` 0、
`enforce_eager` False、`device` auto、`dtype` auto、`max_model_len` None、
`enable_prefix_caching` True 由 `--no-prefix-caching` 取反得到）。也就是说这一层没有"CLI 默认
与库默认不一致"的坑。真正的默认值分歧在下一层：`generate` 把 11 个 `SamplingParams` 字段里的
6 个写死成自己的默认（`temperature` 0.6、`max_tokens` 128、`top_p` 1.0、`top_k` -1、
`repetition_penalty` 1.0、`ignore_eos` False），另 5 个（`min_tokens`、`seed`、
`skip_special_tokens`、`stop`、`stop_token_ids`）根本没有选项。其中两个默认值与其他入口不同：
`temperature` 0.6 对 `SamplingParams` 的 1.0（`sampling_params.py:94`），`max_tokens` 128 对
`SamplingParams` 的 64（`:95`）与 HTTP 的 256（`server/cli.py:59-62` 的
`--default-max-tokens`）。所以同一个 prompt 在"库直调"、"CLI"、"HTTP"三处的默认输出本来就
不该相同。

**实测快照（tiny 模型，CPU，命令均在仓库根执行）。**

| 命令行 | 结果 |
| --- | --- |
| `generate --temperature 0 --max-tokens 6`，prompt `w10 w11 w12` | `w36 w25 w17 w125 w21 w51`，6 个 token，`finish_reason=length`，与引擎贪心逐位相同 |
| 同上但不加 `--temperature 0`，连跑 3 次 | 每次都是 `w123`，2 个 token，`stop`（自然 eos 在第 2 个 token） |
| 同上、`--max-tokens 8` 连跑 2 次 | 同样 `w123` / 2 个 token，两次逐字相同 |
| 同一次命令里放两个相同的 `--prompt w10 w11` | 第一条 `w123`（2 个 token，`stop`），第二条空文本、1 个 token |
| `--max-tokens 60` 不带 `--ignore-eos` | 54 个 token 后 `stop` |
| 同上加 `--ignore-eos` | 60 个 token，`finish_reason=length` |
| 两个 prompt `w10 w11`、`w12`，贪心 4 个 token | 按 argv 顺序输出两块：`w6 w80 w26 w115`、`w21 w81 w21 w81` |
| `--seed 7`，temp 0.6，5 个 token | `w72 w108 w8 w51 w51`，两次相同 |
| `--seed 0` 与 `--seed 3`，temp 0 | 两次输出完全相同（贪心不吃 seed） |
| `--max-num-batched-tokens 8 --kvcache-block-size 32` | 建出的 `Config.max_num_batched_tokens` 是 32 |

`--seed 7` 那一行不是巧合：进程内直接建 `LLM(seed=7)` 得到同一串 `[72, 108, 8, 51, 51]`，
建 `LLM(seed=0)` 得到 `[123, 1]`。这条链是 `LLMEngine.__init__` 的
`seed_everything(config.seed)`（`engine/llm_engine.py:41`，实现在 `:259-269`，同时 seed
`random`、`numpy`、`torch`），而"没请求 seed"的行走的是全局流：
`prepare_seeds` 在所有行都是未播种标记时返回 `None`（`engine/model_runner.py:613-614`），
`Sampler.forward` 于是在 `seeds is None` 分支调 `torch.multinomial(probs, num_samples=1)`
（`layers/sampler.py:203-204`）。**结果是：CLI 的 `--seed` 是"进程级流种子"，不是"按请求
种子"。** 它能让两次完全相同的命令行逐字复现，但不能让请求本身可复现——同进程里同一 prompt
连跑两次，第一次 `[123, 1]`、第二次 `[52, 115, 59, 42, 11]`；把它放进 2 行批的第 2 行，得到
`[3, 107, 26, 76, 38]`。作为对照，按请求播种（`SamplingParams(seed=7)`，HTTP 的 `seed`
字段走的就是这条）在同样的三种摆法下都是 `[123, 88, 107, 100, 110]`，批不变性成立——§7.148
量到的 9 条不变量只在按请求 seed 这条路上成立，而这条路 CLI 没有提供任何选项。

**seed 的两个定义域不一样。** `SamplingParams` 的上界是 2 的 63 次方减 1
（`sampling_params.py:7`），而 `torch.manual_seed` 只接受 0 到 2 的 32 次方减 1：
`--seed -1`、`--seed 9223372036854775807`、`--seed 99999999999999999999999` 三个值全部
在启动阶段退出码 1，报 `ValueError: Seed must be between 0 and 2**32 - 1`。CLI 的
`--seed` 只能落在这个更窄的区间里。

**错误面：两类，互不重叠。** argparse 自己拦下的输入一律退出码 2 并打印 usage：缺子命令、
未知子命令 `bogus`、`generate` 缺 `--prompt`、以及在 `generate` 上写 `--log-level debug`
（该选项只属于 `serve`，`:64`）。每一处**值级**拒绝都是退出码 1 加一段原始 traceback，没有
一句友好提示——实测 7 个输入全部如此：`--max-model-len 0`（`max_model_len must be positive,
got 0`）、`--temperature -1`、`--top-k -5`、`--dtype int8`、`--num-kvcache-blocks -5`、
空 prompt（`prompt must contain at least one token`）、`--device cuda`（在这台无 CUDA 的机器
上是 `AssertionError: Torch not compiled with CUDA enabled`）。argparse 只看类型，不看范围，
所以"负数/越界"这一类永远走到 `Config` 或 `SamplingParams` 的 `__post_init__` 里才炸，且带着
栈。另一个静默点是 `Config` 的钳位：`max_num_batched_tokens` 小于块大小时会被抬到块大小
（`config.py:70-72`），CLI 传 8 拿到 32，参数被改写而没有任何提示。

**`serve` 那一半实测能起。** `serve --api-key sk-test --default-max-tokens 3
--log-level warning` 在一个临时端口上拉起后：`GET /health` 无 key 返回 200
`{"status":"ok","uptime":0.7}`；`GET /v1/models` 无 key 返回 401 与 `invalid_api_key` 信封；
带 key 返回 200 且 `id` 是模型目录名 `tiny`（`Config.served_model_name` 的 basename 兜底，
`config.py:111-112`）；`POST /v1/completions` 不写 `max_tokens` 时 `completion_tokens` 正好是
3，文本 `w6 w80 w26` 与贪心前三个 token 相同，说明 `--default-max-tokens` 真的被用作缺省值而
不是被 schema 默认值盖掉。SIGINT 服务以 0 退出。

**这条口径抓不到什么。** (1) `serve` 只在一个端口、一个 key、一个模型上起过一次，`--host`
绑定地址与 `--log-level debug` 的实际效果没测；(2) 所有行为都在 CPU 上，`--dtype`、
`--enforce-eager`、`--tensor-parallel-size`、`--gpu-memory-utilization` 在这台机器上要么无效
要么直接拒绝（`--device cuda` 就是那 7 个 traceback 之一），它们的真实语义没有验证；
(3) `--repetition-penalty` 只验证了"被解析并传给 `SamplingParams`"，文本层面仍无变化（§7.148
的 47/48）；(4) 跨机器、跨 torch 版本的进程级复现性没测，这里只有一台 AMD EPYC 与
torch 2.15.0+cpu；(5) 一次只有单请求或 2 行批，没有和并发 HTTP 请求混跑，"进程级流种子"
在高并发下的顺序依赖未测；(6) tiny 模型的词表只有 128 个 token、自然 eos 落在第 54 个 token，
所以"3 次都停在 2 个 token"这类短序列结论不能直接搬到 15 万词表的真模型上。


### 7.150 增量去分词：40 步只调 79 次 `decode`（逐步 2 次），8 组流式增量拼起来与整段文本逐字相同，但增量本身事后不会被撤回

流式客户端只看得到增量，归档与门禁只对账整段文本。两者是否等价，取决于
`mini_vllm/utils/detokenizer.py`（276 行、1 个类 10 个方法）里那三条"压住不发"的规则。
本节把它们量成可核对的数字：一条是"逐步只解一小段上下文"，一条是"多字节字符/stop 串要
压住尾巴"，一条是"stop token id 先押后判"。

**静态面。** 模块 docstring（`:1-17`）写明三条设计：上下文窗口解出的结果只有在"以独立解出的
上下文为前缀"时才可信，否则整段重解；尾部 U+FFFD（被切开的字符）压住不发；用 stop 串时压住
最后 `max(len(stop)) - 1` 个字符。实现上：`CONTEXT_TOKENS = 4`（`:22`）是回看的 token 数；
`_decode_pending`（`:139-159`）用两步 `decode`——先解 `[start:_committed]` 的上下文，再解
"上下文 + 新 token"，两次结果做前缀检查，不自洽就返回 `None` 让 `_commit`（`:161-176`）整段
重解；stop 串的压尾在 `_safe_prefix`（`:125-137`，先剥 U+FFFD 再减 `_holdback`，两步顺序
本身是修过的一个 bug）；`min_tokens` 的保护区在 `_floor`（`:75-119`），返回"stop 串不许在此
结束"的字符偏移，并缓存与 `_text` 的逐字一致长度以免每步重扫；stop token id 的临时押后在
`update`（`:195-214`）里体现为 `pending = token_ids[:-1]`，最终是否裁掉由 `finalize`
（`:216-276`）根据 finish `reason` 决定（只有 `stop` 与 `None` 裁）。

**实测一：增量成本。** 用一张 50 个 token 的桩词表连喂 40 步，桩 tokenizer 记录 `decode`
调用次数：**79 次**，正好等于 `1 + 2 × 39`（第一步只解新 token，之后每步上下文与新窗口各一次），
而"每步重解整段"是 40 次调用、每次的输入长度从 1 涨到 40；窗口方案的每次输入最多
4 + 新增 token 个。这是本节唯一一个"成本"数字，它说明增量的收益在**输入长度**上，不在调用
次数上（调用次数反而接近翻倍）。

**实测二：流式增量与整段文本是否等价。** 起一个 `AsyncLLMEngine` + `TestClient`，同一请求
分别发 `stream=false` 与 `stream=true`，把增量帧的 `text` 拼起来与整段 `text` 比对，8 组全部
逐字相同：

| 请求 | finish_reason | 增量帧数 | 整段文本 |
| --- | --- | --- | --- |
| 贪心 8 个 token | length | 8 | `w36 w25 w17 w125 w21 w51 w21 w51` |
| stop 串 `w17` | stop | 3 | `w36 w25 ` |
| stop token id `[17]` | stop | 2 | `w36 w25` |
| `max_tokens=3` 且 stop id `[17]` | length | 3 | `w36 w25 w17`（长度先到，id 的文本保留） |
| 采样 seed 7，6 个 token | length | 6 | `w123 w88 w107 w100 w110 w19` |
| stop 串 `w21` + `min_tokens=3` | stop | 5 | `w36 w25 w17 w125 ` |
| `skip_special_tokens=false` | length | 6 | `w36 w25 w17 w125 w21 w51` |
| chat 流式（5 个 token） | length | 7 | `w93 w100 w96 w100 w96` |

压尾是能看见的：`stop` 为 `w17`（长度 3，压尾 2 个字符）时增量不是"每 token 一帧"，而是
`w`、`36 w`、`25 ` 三段——第一个字符单独一帧，之后每帧补上一 token 的尾巴，拼接后仍与整段
相同。任何一帧里都没有出现 U+FFFD。

**实测三：`min_tokens` 的保护区真的挡住了 stop 串。** 贪心的第 3 个 token 就是 `w17`，
`stop=["w17"]`，只改 `min_tokens`：0、1、2 三档都在 3 个 completion token 处 `stop`，
`min_tokens=3` 与 `4` 两档直接跳过这个 stop 跑到 `max_tokens=10`（`length`，文本
`w36 w25 w17 w125 w21 w51 w21 w51 w21 w67`）。这说明保护区是按"已生成 token 数"而不是按
"文本里出现过"来算的。

**实测四：stop token id 的裁剪与 finish reason 绑定。** 用桩 tokenizer 把 id 9 解成 `Z`，
`update([1, 9])` 之后调 `finalize`：`reason="stop"` 返回空增量（`Z` 被裁掉）、`reason="length"`
返回 `Z`（长度先到时 id 是正文）、`reason=None` 与 `stop` 一致。这正是注释里说的"id 本身
不是停止的证据"。

**实测五：被切开的字符压住不发。** 桩 tokenizer 让 id 4 单独解出 U+FFFD、id 4 后跟 id 5 才
解出"你"：`update([4])` 返回空串且 `_text` 仍为空（`_commit` 看到尾部 U+FFFD 就不提交），
`update([4, 5])` 一次吐出"你"。

**一个必须写下来的边界：增量不会被撤回。** 桩 tokenizer 复刻 `clean_up_tokenization_spaces`
的行为（`["a", " "]` 解成 `a `，`["a", " ", "."]` 解成 `a.`）时，三次增量是 `a`、` `、`.`，
拼起来是 `a .`，而权威整段解出的是 `a.`——`_emit`（`:178-193`）只能在发现"已发出的文本不再
是前缀"时从分歧点重新对齐，已经发给客户端的字符拿不回来。真实 tokenizer 在流式下是否触发这条
取决于它的 `clean_up_tokenization_spaces` 与特殊 token 处理，本节只用桩复现了机制，没有在
Qwen 的 BPE 上复现。

**这条口径抓不到什么。** (1) 全部 HTTP 实测都用 tests 里的 128 词表 WordLevel 桩 tokenizer，
它的 decode 是逐 token 拼接、天然前缀稳定，所以"整段等于增量"这个结论在真实 BPE 上需要重测；
(2) `_decode_pending` 返回 `None` 的整段重解分支在真实用例里一次都没触发（源码里标了
`pragma: no cover`），本节也没有构造出触发它的 tokenizer；(3) 79 次 `decode` 只是调用计数，
没有量每次调用的毫秒数，也没有和"整段重解"的墙钟时间做对比；(4) 没有测 stop 串重叠、stop 串
比整个补全还长、以及多个 stop 串同时命中的先后；(5) 全程单请求串行，没有并发流共享
tokenizer 时的行为（`serve` 用独立 tokenizer 实例的注释在 `server/cli.py:88-90`）；
(6) `reason="abort"` 的 `finalize` 路径没测——abort 走的是引擎侧的 `_finish`，去分词器这一层
收到什么 reason 本节没有验证。


### 7.151 权重加载是"先规划、后写盘"两阶段：6 类拒绝发生在写盘之前，4 类发生在写盘之后（模型对象已被写脏）

前面几节都在量引擎跑起来之后的行为，这一节量它跑起来之前的最后一步：把 safetensors 里的
权重倒进模型。`mini_vllm/utils/loader.py`（389 行）是唯一的入口，`load_model`（`:230`）
被 `engine/model_runner.py` 在模型构造完之后调用，中间没有任何测试直接覆盖它的拒绝分支
（`tests/` 里没有传坏 checkpoint 的用例），所以下面每一条都是拿 `tests/tiny_model.py`
造的小模型改一个张量实测出来的。

**静态面：两阶段的分界线在 `:251` 和 `:290`。** 第一阶段只读 key 名：`glob` 出
`*.safetensors`（`:244`），没有就 `FileNotFoundError`（`:245-246`），然后逐个文件
`safe_open` 只取 `f.keys()`（`:256-257`），交给 `_plan_one`（`:171`）算出
`("packed", 目标参数名, shard_id)`、`("plain", 名字, None)` 或 `None`（跳过）（`:258-265`）。
`_plan_one` 用"倒数第二个点分段"当 owner（`:183-184`），要求它与 `packed_modules_mapping`
的键**精确相等**（`:187`），因此 `q_proj`/`k_proj`/`v_proj` 会被改写成同一个
`qkv_proj` 目标名（`:188-190`），而 checkpoint 里本来就写好的 `qkv_proj` 会被
`:211-217` 拒绝；改名后的目标参数在第一阶段就用 `model.get_parameter` 解析（`:198-208`），
所以"checkpoint 多一层"不会等到写了一半才炸。第一阶段末尾按**模型自己的**参数表检查
packed 完整性（`:273-278`：遍历 `model.named_parameters()`，不是遍历已经到货的集合，
因此"一个 shard 都没到"和"到一半"是同一个错误），不完整就
`incomplete checkpoint ... packed projection(s) did not arrive in full`（`:284-288`）。
第二阶段才真正打开文件取张量（`:310-313`），每个张量先过 `_admit`（`:126`），
`_admit` 把 `torch.Tensor.copy_` 换成一个只记录 `(dst, src)` 对的桩（`:141-147`），
让 loader 自己算出它想写的那一小块，再逐对做形状/类型判定（`:165-167`），最后在
`finally` 里把 `copy_` 换回去（`:161-162`）。真正落盘在 `:362-369`。

**实测一：接受与拒绝的边界。** 每个用例都是全新目录、全新模型对象，改坏
`model.safetensors` 里的一个张量后调一次 `load_model`。小模型 2 层，checkpoint 25 个
张量、模型 19 个参数（qkv 与 gate_up 各把 3 个/2 个分片合并成 1 个参数，lm_head 与
embed_tokens 共享存储时是 24 个张量）。

| 改法 | 结果 | 实测证据 |
| --- | --- | --- |
| 原样 | 通过 | qkv `[128, 64]`，q/k/v 三段拼接逐位相等；gate_up、embed、lm_head、norm 逐位相等 |
| `q_proj` 转 float16 | 通过 | 参数仍是 float32（`copy_` 做浮点族转换） |
| 多一个 `model.bogus_extra.weight` | 通过 | 警告 `matches no parameter ... skipping it` |
| 只留一个 shard 文件 + 空 `index.json` | 通过 | `index.json` 根本没被读，`glob` 到哪个文件就加载哪个 |
| 两个 shard 文件里有同值重复 key | 通过 | 无警告，后写的同值覆盖 |
| `q_proj` 换成转置方阵（64×64） | 通过 | 形状相同即放行，实际权重被静默转置 |
| `q_proj` 换成 `[1, 1024]` | 拒绝 | `... has shape (1, 1024), but the destination is shape (64, 64), a shard view of ...` |
| `q_proj` 换成 `[64, 32]` | 拒绝 | 同上，`the sizes differ at dimension(s) 1` |
| `q_proj` 换成 1-D `[1024]` | 拒绝 | `it is 1-D but the destination is 2-D` |
| `q_proj` 换成 int8 | 拒绝 | `which is not a floating-point weight ... copy_ would cast the integer codes themselves in` |
| `q_proj` 换成 bool | 拒绝 | 与 int8 同一分支 |
| `q_proj` 换成 float8_e4m3fn | 拒绝 | `a sub-byte floating-point *storage* format ... magnitudes up to ~448` |
| ga 少 `q_proj` | 拒绝 | `received ['k', 'v'] but needs ['k', 'q', 'v']`，两层各报一条 |
| 少 `gate_proj`（少 `up_proj` 同） | 拒绝 | `received ['1'] but needs ['0', '1']` |
| 少整个第 2 层 | 拒绝 | `received [] but needs [...]`，证明"零 shard"不是警告 |
| 少 `input_layernorm`（非 packed） | 拒绝 | `2 parameter(s) never arrived ... No loaded parameter shares their storage` |
| 已有 `qkv_proj.weight`（哪怕值正确） | 拒绝 | `stores the already-fused projection 'qkv_proj', but this checkpoint format is loaded per shard` |
| 全部改写成统一 `qkv_proj` 格式 | 拒绝 | 与上一行同一条错误：本加载器只认分片格式 |
| 多出一层 `model.layers.2.*` | 拒绝 | `has no destination parameter ... the checkpoint declares a layer/module the model does not have` |
| 两 shard 里同名 key 值不同 | 拒绝 | `appears in both ... target one destination slot`，报最大元素差 `1.07` |
| tied 模型里 `lm_head.weight` 与 embed 不同 | 拒绝 | `both target the same storage because ... is a tied alias`，差 `0.083` |
| 只有 `pytorch_model.bin` | 拒绝 | `FileNotFoundError: no *.safetensors found in ...` |
| 空目录 | 拒绝（更早） | `Config` 的 `AutoConfig.from_pretrained` 先抛 `Unrecognized model`，加载器没跑到 |

**实测二：拒绝发生在写盘的哪一侧。** 光是"拒绝了"不够——调用方拿到异常之后，手里那个模型
对象是干净的还是脏的，决定了它能不能重试。对 19 个参数逐个做 int32 视图的逐位比较
（`torch.equal` 在未初始化的 `torch.empty` 上会因为 NaN 误报，所以用视图比字节）：

| 用例 | 拒绝类型 | 被改写的参数数（共 19） |
| --- | --- | --- |
| 少 `q_proj`（packed 不完整） | 第一阶段 | 0 |
| 已有 `qkv_proj` key | 第一阶段 | 0 |
| 多出一层 | 第一阶段 | 0 |
| `q_proj` `[1, 1024]` | 第二阶段形状 | 6 |
| 晚到的 `down_proj` `[1, 64]` | 第二阶段形状 | 6 |
| `q_proj` int8 | 第二阶段类型 | 6 |
| 两 shard 同名不同值 | 第二阶段 slot | 10 |
| tied 模型 `lm_head` 冲突 | 第二阶段 tied 别名 | 2 |
| 少 `input_layernorm` | 第二阶段之后（`:371-382`） | 10 |

结论很具体：文档里"先规划、校验完再写"的说法只覆盖到第一阶段的三类拒绝；**形状、类型、
重复 key、tied 别名这四类，以及最后那个"参数没到齐"的检查，都在已经写过若干参数之后才
发生**。`_admit` 保证的是"这一个张量一个字节都没写"，不是"整个模型没被碰过"。异常抛出的
那一刻，模型里是"一部分参数是 checkpoint 值、其余是 `torch.empty` 垃圾"的混合体——不能
靠重试修好，只能丢掉这个模型对象重建。

**这条口径抓不到什么。** (1) 全部用例都在 `tests/tiny_model.py` 的 2 层、128 词表小模型上
（19 个参数、25 个张量），"先写哪些参数"取决于 safetensors 的 key 顺序与参数注册顺序，
真实 0.6B 上的改写个数与顺序都会不同；(2) 只测了 safetensors：只有 `pytorch_model.bin`
时被 `:245-246` 拒绝，但"一部分 bin、一部分 safetensors"的混合目录没测，那种目录里 bin
里的张量会被当成"没到"；(3) 数值错乱抓不到——同形状的转置方阵实测直接加载成功，本节只
证明了它发生，没有量化它对 logits 的影响；(4) 没有测 `tensor_parallel_size > 1`：分片
偏移走的是各 Linear 自己的 `weight_loader`，`_admit` 的"loader 会 narrow 到目标形状"
这个前提只在 tp=1 下验证过；(5) 没有跑推理：拒绝后残留的混合权重会让 logits 变成什么样，
本节只数了被改写的参数个数；(6) 没有做跨文件哈希或 `index.json` 一致性校验——`index.json`
被完全忽略，缺 shard 只能靠"参数没到"间接发现，同值重复 key 静默接受。

### 7.152 调度器每一步只走一条通路：prefill 优先能把 decode 推后整步，`max_num_seqs` 数的是 running 与 waiting 之和，decode 抢占的永远是队尾

`mini_vllm/engine/scheduler.py`（214 行）决定"这一步算谁"，但它没有直接测试：所有调度
行为都是通过 `generate()` 的端到端结果间接验证的，而端到端看不出"某条请求被推后了一步"。
这一节不加载模型、不跑 forward，直接拿 `Scheduler` 手动驱动：每一步只调 `schedule()`
拿 `(seqs, is_prefill)`，再拿常量 token 调 `postprocess()`，这样"哪条被排进来、几个 token、
在哪一步被抢占"都能逐字段读出来。

**静态面：第一步永远是 prefill，只有它没排出任何东西才走 decode。** `_schedule`
（`:64`）先 `_requeue_unaccounted()`（`:68`），再进 prefill 循环（`:78`）；只要这一步排到了
至少一条，就在 `:105-106` 直接 `return scheduled_seqs, True`，decode 分支（`:109` 起）
根本不会执行。prefill 的准入受三个预算同时约束：`num_active` 初始化为 **已经在
running 里的条数**（`:77`），每准入一条加一（`:102`），循环条件是
`num_active < max_num_seqs`（`:78`）——所以 `max_num_seqs` 限的是"常驻 + 本轮新准入"的
总和，不是每步新准入的条数；token 预算走 `remaining = max_num_batched_tokens -
num_batched_tokens`（`:80`），为 0 就停（`:81-82`）；块预算走
`block_manager.can_allocate` 返回 -1 就停（`:84-86`），**prefill 阶段不会为此抢占任何
running 请求**，只能等它自己结束。`:92-93` 规定"只有队首可以被切成多步"：`scheduled_seqs`
非空时，遇到装不下的长 prompt 直接 break，所以长 prompt 不会反复插到短请求前面；
`:96` 给这条请求记 `min(num_tokens, remaining)`，`:98-101` 只有在
`num_cached_tokens + num_scheduled_tokens == num_tokens`（这一步就填满）时才把它从 waiting
挪到 running，否则它留在队首等下一步接着填。

**实测一：prefill 与 decode 的先后。** 池子 32 块、块大小 4、`max_num_batched_tokens=64`，
每步打印被调度的 seq、每条的 `num_scheduled_tokens` 与 `is_prefill`。

| 场景 | 逐步实测 |
| --- | --- |
| `max_num_seqs=2`，3 条 8-token 请求同时到达 | 第 1 步 prefill `[0, 1]`（各 8 token）；第 2 步 decode `[0, 1]` 两条都结束；第 3 步才 prefill `[2]`；第 4 步 decode `[2]` |
| `max_num_seqs=4`，先让第 0 条跑起来，再塞 2 条 | 下 1 步返回的是 prefill `[1, 2]`（16 token），第 0 条的 decode 被整整推后 1 步，之后才连续 3 步各 decode 1 token |

第一行说明 `max_num_seqs` 满员时新请求只能等 running 腾位置；第二行说明反过来——只要
`num_active` 还有余量，**等待队列里的请求会先把这一步的 prefill 用掉，已经在跑的请求
一条都不 decode**。两边都不是 bug，但"decode 优先"的直觉在这里是错的。

**实测二：分块 prefill 只切队首，切出来的块不产出 token。** `max_num_batched_tokens=4`，
先塞一条 10-token、再塞一条 4-token 的请求：连续三步的 `num_scheduled_tokens` 是
`[4]`、`[4]`、`[2]`，前两步 `postprocess` 返回的 `token_id` 是 `None`、`finished` 是
`False`（`:196-198`：`num_cached_tokens < num_tokens` 时只记进度不追加 token），第三步才
真正吐出一个 token；短请求要等长请求填满才被准入，第四步一次 4 个 token 填完。`:92-93`
的 break 在这里没被触发是因为长请求一直是 `waiting[0]`，只要它还没填满，后面的请求连
`can_allocate` 都不会被问到。

**实测三：队首大请求可以不报错地挡住后面的小请求。** 池子 4 块（`max_model_len=16`），
先塞 16-token 的大请求、再塞 4-token 的小请求：`schedule()` 只返回大请求（它正好占满
4 块，`free` 归 0），小请求留在 waiting 且 `block_table` 为空。这一步不抛异常——因为
`scheduled_seqs` 非空，`can_allocate` 返回 -1 只是 break（`:85-86`）。只有当这条大请求
自己结束（或永远不结束）时小请求才有机会；池子小到连一条都装不下时才会抛：

    KV cache is too small to run a single sequence: 2 total blocks x 4 tokens,
    sequence 7 needs 4 blocks (raise num_kvcache_blocks or lower max_model_len)

这条错误来自 `:123-136`，只在"prefill 一条都没排出、decode 也一条都没排出、但队列非空"
时触发；空队列时抛的是 `scheduler has nothing to run`（`:136`）。

**实测四：decode 抢占的是 running 队尾，被抢的一条从头 re-prefill。** 池子 3 块，两条
4-token 请求各占 1 块、剩 1 块。第一步 decode 时两条都要开新块，`can_append` 不够，
`:111-116` 的循环 `self.running.pop()` 把**队尾**（seq 9）抢占：seq 9 状态回 WAITING、
`num_cached_tokens` 归 0、块全部释放、`preemptions` 加 1、被 `appendleft` 到 waiting 队首
（`:166-171`）；seq 8 继续跑到结束（`free` 一直是 1），然后 seq 9 以 `is_prefill=True`
从 5 个 token 重新 prefill。整个过程中 seq 8 一次都没被抢——抢占顺序是"后进先抢"，
不是"最长先抢"或"最贵先抢"。

**实测五：没走完 postprocess 的那一步会被原样退回。** 先 `schedule()` 一次（返回 8 token、
`num_scheduled_tokens=8`、块表 `[0, 1]`），**不调 `postprocess`** 直接再 `schedule()`：
`_requeue_unaccounted`（`:141-164`）把这条请求从 running 摘下来、状态改回 WAITING、
`is_prefill=True`、`num_scheduled_tokens=0`、`deallocate` 释放旧块（新块表 `[2, 3]`、
空闲块数仍是 30）、`appendleft` 回 waiting 队首，并且**不加** `num_preemptions`
（实测仍是 0）。这一次 `schedule()` 于是又走 prefill 分支、重新排 8 个 token。这是
"forward 抛异常后引擎还能继续用"的那条修复路径：它不是把半截 KV 接着用，而是整段重算。

**实测六：`_finish_reason` 的判定顺序是"长度 → min_tokens → stop id → eos"。**
`:174-185` 里先算 `length_limit = min(max_tokens, max_model_len - num_prompt_tokens)`
（`:176`），达到就返回 `length`（`:177-178`），**然后**才看 `min_tokens` 保护区
（`:179-180`），最后才是 `stop_token_ids`（`:181-182`）和 eos（`:183-184`）。直接调私有
方法实测：

| 输入 | 返回 |
| --- | --- |
| `max_tokens=3`，已生成 3 | `length` |
| `max_tokens=3`，已生成 2 | `None` |
| `min_tokens=5`，已生成 1，token 是 stop id | `None`（保护区优先于 stop） |
| `min_tokens=0`，已生成 1，token 是 stop id | `stop` |
| token 等于 eos | `stop` |
| token 等于 eos 且 `ignore_eos=True` | `None` |
| prompt 8 token、`max_model_len=8`、已生成 0 | `length`（`length_limit` 被算成 0） |
| 同上但已生成 1 | `length` |

最后两行是 `min()` 的直接后果：prompt 已经占满 `max_model_len` 时，长度上限是 0，
第一个"生成"的 token 一到就按 `length` 结束，`max_tokens` 再大也没用。

**实测七：`abort` 与 `stats`。** 一条在 running、一条还在 waiting 时各 abort 一次：两条都
变成 FINISHED、`finish_reason` 都是 `abort`（`:47-48`），块全部归还（空闲块回到 32），
队列清空、`is_finished()` 为真；`abort` 对已经在 waiting 里的请求不报错（`:40-44` 的
`except ValueError: pass`）。`stats()`（`:50-58`）返回 6 个键，`kv_cache_usage` 是
`round(..., 4)`：4 块里用了 2 块时实测正好 `0.5`，全空时 `0.0`。

**这条口径抓不到什么。** (1) 全程 `enable_prefix_caching=False`：打开前缀缓存后
`can_allocate` 会返回可共享的块数（`block_manager.py:141-161`），准入判断、`num_tokens`
与分块长度都会变，本节没有一个数字可以外推到缓存开着的默认配置；(2) 没有跑 forward：
`postprocess` 的 token 是常量 5，真实 logits 只影响"哪一步结束"（eos/stop），不影响
准入与抢占的顺序，但本节没有用它交叉验证结束时刻；(3) 小池子（2、3、4 块）是靠把
`max_model_len` 压到 8/12/16 造出来的，门禁那份 4096 token、256 块大小的配置里
"一条请求占满池子"这种情形不会出现；(4) 抢占只测了"两条 decode 争一块"，没有测连续
抢占（同一请求被抢两次）、多请求同时被抢、以及抢占与 `abort` 交错；(5) 只量了步数和
`num_scheduled_tokens`，没有换算成 tok/s 或尾延迟，"decode 被推后一步"的代价有多大
本节没有量；(6) `_finish_reason` 是绕过引擎直接调私有方法的，`max_tokens=0`、
`min_tokens` 大于长度上限这类组合没有走 `SamplingParams`/`Config` 的校验层，端到端
是否先被拒绝本节没有验证。

### 7.153 LM head 的 prefill 只算每条序列的最后一个 token，但 logits 与 `F.linear` 并不逐位相等：batch ≤ 8 走列面板 bmm，词表行数必须逐行对齐

`mini_vllm/layers/embed_head.py`（77 行）是词表侧的全部代码：一个 `VocabParallelEmbedding`
加一个只多出"prefill 选行"的 `ParallelLMHead`。这一节把它从模型里拆出来单独驱动，量三件
端到端看不到的事：词表行数差一行会怎样、prefill 到底取哪些行、以及 logits 与
`torch.nn.functional.linear` 的逐位关系。

**静态面：嵌入表必须与模型声明的行数完全相等。** `VocabParallelEmbedding.__init__`
（`:14-24`）断言 `num_embeddings % tp_size == 0`（`:18`），按 rank 切出自己的
`[num_embeddings_per_partition, embedding_dim]` 参数（`:20-23`），并把
`weight_loader`（`:26-46`）挂到参数上。这个 loader 不再直接 `narrow`：它先算
`expected_rows = shard_size * tp_size`（`:35`），与 checkpoint 的实际行数比较（`:36-37`），
不等就抛 `embedding table mismatch`（`:38-44`）——注释 `:28-34` 说明了原因：
`narrow` 对更长的表会静默截断，对更短的表会在稍后以一条既不提词表也不提 config 的
形状错误炸掉。`forward`（`:48-56`）在 `tp_size == 1` 时就是一行 `F.embedding`（`:52`）。

`ParallelLMHead`（`:59-62`）先断言不支持 bias（`:61`），forward（`:64-77`）在
`context.is_prefill` 为真时用 `context.cu_seqlens_q[1:] - 1` 取出每条序列的最后一个
位置（`:66-69`），再做 `_linear`（`:72`）；`tp_size > 1` 时把各 rank 的 logits
`dist.gather` 到 0 号再拼列（`:73-76`）。

第二层是 `mini_vllm/layers/linear.py` 的 `_linear`（`:50-109`）。只有
`0 < x.size(0) <= _BMM_PANELS`（`:81`，常量 8 在 `:20`）且权重满足"无 bias、二维、
连续、输出维能被 8 整除"（`:34-39`）时才走列面板：把权重看成
`[8, out/8, in].transpose(1, 2)`（`:47`），用 `torch.bmm` 一次算 8 个面板（`:98`），
再 `transpose(0, 1).reshape` 回 `[rows, out]`（`:101-102`）。面板不适用且只有 1 行时，
它把激活复制成两行走多线程 GEMM 再切回一行（`:103-107`）；其余情况原样落回
`F.linear`（`:108-109`）。真正的 LM head 有 622 MB、元素数超过
`_LARGE_WEIGHT_ELEMS = 64_000_000`（`:28`），面板数会降到 4（`:29`、`:41-45`）。

**实测一：词表差一行就拒绝，多一行也一样。** 参数 `[128, 16]`、`tp_size=1`，喂三种
行数的表：

| checkpoint 行数 | 结果 |
| --- | --- |
| 128 | 接受，参数与整张表逐位相等（`tp=1` 时分区就是全表，`vocab_start_idx=0`、`end=128`） |
| 127 | `ValueError: embedding table mismatch: the checkpoint has 127 rows but the model declares num_embeddings=128` |
| 129 | 同一条错误，只是数字变成 129：更长的表被拒绝而不是截断 |

嵌入前向本身是精确的：`forward([0, 5, 127])` 返回 `[3, 16]`，与表里对应三行
`torch.equal` 为真。

**实测二：prefill 取的是每条序列的最后一个位置，与"前几行"很容易区分。** 手工构造
`cu_seqlens_q = [0, 3, 5]`（两条序列，长度 3 和 2）与 `[5, 16]` 的激活：
返回 `[2, 128]`，与 `F.linear` 的第 2、4 行相差 `1.9e-06`、argmax 完全一致；与第 0、1
行相差 `29.8`，所以"取错行"不会被误判成数值噪声。三条长度各 1 的序列
（`cu_seqlens_q = [0, 1, 2, 3]`）返回 `[3, 128]`，与逐行 `F.linear` 逐位相等；
分块 prefill 只喂第二个 chunk（`cu_seqlens_q = [0, 2]`）时返回 `[1, 128]`，取的是这个
chunk 的最后一行——也就是说选行只依赖这一步传进来的 `cu_seqlens_q`，与整条 prompt 的
绝对长度无关。`cu_seqlens_q = [0]`（空 batch）返回形状 `[0, 128]`，不报错。

**实测三：logits 与 `F.linear` 不是逐位相等，边界在 8 行。** 同一个 `[128, 16]` 权重，
`x` 从 1 行扫到 10 行，每次与 `F.linear(x, W)` 比 `torch.equal` 和最大绝对差：

| 行数 | 逐位相等 | 最大绝对差 |
| --- | --- | --- |
| 1 | 否 | `1.9e-06` |
| 2 | 是 | 0 |
| 3 | 是 | 0 |
| 4 | 是 | 0 |
| 5 | 否 | `9.5e-07` |
| 6 | 否 | `2.9e-06` |
| 7 | 否 | `1.9e-06` |
| 8 | 是 | 0 |
| 9 | 是 | 0 |
| 10 | 是 | 0 |

1 到 8 行走的是列面板 `bmm`（`:96-102`），9 行起 `x.size(0) > 8` 直接落回
`F.linear`（`:109`），所以 9、10 行"相等"是构造上的恒等，不是数值巧合；1 到 8 行里
2、3、4、8 行碰巧逐位相同，5、6、7 行差到 `2.9e-06`——同一份权重、同一个输入分布，
逐位相等与否取决于行数落在哪个 bmm 分块里。词表行数不被 8 整除时面板不适用：`[100, 16]`
的权重 `_panel_plan` 返回 `None`，1 行走"复制两行"的补行路径（差 `9.5e-07`），3 行原样
`F.linear`（逐位相等）。

**实测四：`Context` 是被整体替换的，不是被就地改写。** `Context` 是 11 个字段的
`slots=True` dataclass（`utils/context.py:13-42`），`get_context()` 返回模块全局
`_CONTEXT`（`:45-49`），`set_context(...)` **新建**一个对象再绑定全局（`:52-76`），
`reset_context()` 换回一个全默认的新对象（`:79-81`）。实测：先持有 `get_context()` 的
旧引用，再 `set_context(is_prefill=True, ...)`，旧引用的 `is_prefill` 仍是 `False`、
`cu_seqlens_q` 仍是 `None`，新对象才是 `True`；`reset_context()` 之后 `is_prefill` 回到
`False`、`cu_seqlens_q` 回到 `None`。所以"这一步的元数据"不会漏进下一步，但也意味着
**跨 `set_context` 持有的引用必然过期**。

**这条口径抓不到什么。** (1) 全程 `tp_size=1`：`VocabParallelEmbedding.forward` 的
`mask`/`all_reduce` 分支（`:49-55`）与 `ParallelLMHead` 的 `dist.gather` 分支
（`:73-76`）一次都没执行，`num_embeddings % tp_size` 的断言也没有被触发过；
(2) 词表 128、隐藏维 16、权重 2048 个元素，全是手搓张量，真实 head 的
151936×1024 与"元素数超过 6400 万就降到 4 个面板"那条分支（`:41-45`）本节没有构造，
面板数从 8 变 4 对数值的影响没量；(3) 精度数字是 CPU float32 上 bmm 与 GEMM 累加顺序
的差异，换线程数、BLAS 后端或 dtype（float16/bfloat16）都会变，本节一个都没扫；
(4) 没有走引擎端到端：logits 的 `2.9e-06` 差异是否改变 greedy 选出的 token，只在
"两条序列 prefill"一处用 argmax 对过一次，其余没验证；(5) `cu_seqlens_q` 是手工构造的，
真实引擎里分块 prefill 的第二个 chunk 是否也传 `[0, chunk_len]`（本节按此假设）没有从
`model_runner` 的 `set_context` 调用点核对；(6) 没有测 `cu_seqlens_q` 与激活行数不一致
的病态输入：那种情况下 `x[last_indices]` 会越界或静默少算，本节没有构造。

### 7.154 decode 注意力的读路径：零拷贝视图、批内合并与掩码省略，三条捷径都逐位等价

`mini_vllm/layers/attention.py` 418 行是引擎里唯一同时有四个后端分支的文件（flash 预填、
flash 解码、naive 预填、naive 解码），而 CPU 门禁只走最后两条。§7.153 量的是 LM head 的
选行，这一节往下走一层，量 `_naive_decode`（`:255-340`）里三条会改变数值路径的捷径：
把分页 KV 直接看成连续视图（`:180-201`）、把 B 条序列合成一次 SDPA、以及长度全等时省掉
key 掩码。三条都是"看起来等价"的优化，本节把它们逐条与最笨的写法对账。

**静态面。** 文件分四段：写缓存 `:61-149`（torch 散射 `:61-85`、镜像散射 `:87-105`、
`store_kvcache` 调度 `:107-149`）、可移植注意力 `:151-340`（`_sdpa` `:151-165`、
`_gather_cached` `:168-178`、`_cache_view` `:180-201`、`_naive_prefill` `:203-235`、
`_step_memo` `:237-253`、`_naive_decode` `:255-340`）、`Attention` 类 `:342-418`
（`_flash_forward` `:358-384`、`forward` `:386-418`）。`forward` 在 `:389-397` 每步只算
一次 `slots_nonneg` 并塞进 step memo，随后传给 28 层各自的 `store_kvcache`；`_step_memo`
（`:237-253`）在 `set_context` 每步新建的 `Context` 上挂一个 dict，鸭子类型的替身对象挂不上
时退化成一次性 dict（`:242-250`），只丢缓存不改语义。

**零拷贝视图的适用边界是"块表是连续升序的一段"。** `k_cache` 形状 `[num_blocks, block_size, H_kv, D]`，
`_cache_view` 先把 `length` 换算成前 `num_blocks` 个块 id（`:190-191`），要求首块非负且逐个
满足 `block_id == first + i`（`:194-198`），否则返回 `None` 让调用方回落到 `_gather_cached`。
用 `[32, 4, 2, 8]` 的随机缓存实测：

| 块表（length） | `_cache_view` 结果 | 说明 |
| --- | --- | --- |
| `[4, 5]`（6） | 视图，形状 `[6, 2, 8]` | 与 `_gather_cached` 逐位相同 |
| `[4, 5]`（5） | 视图，形状 `[5, 2, 8]` | 块尾多出的 3 个位置被切掉 |
| `[4, 7]`（6） | `None` | 不连续，走 gather |
| `[4, 5, -1]`（6） | 视图 | 只取前 2 个块，尾部 `-1` 不参与判定 |
| `[-1, 5]`（6） | `None` | 首块为负，走 gather |

"视图"不是靠形状判断的：`_cache_view` 返回的第一段与 `k_cache` 共享同一块 storage
（`untyped_storage().data_ptr()` 相等），而 `_gather_cached` 是 `index+reshape` 出的新张量；
两者在 `[4, 5]` 上逐位相等，所以"零拷贝"在数值上是恒等变换，不是近似。

**批内合并与逐条循环逐位相同。** `_naive_decode` 把 B 条序列的 KV 拼成 `[B, H_kv, L, D]`
做一次 SDPA（`:322-336`）。用同一个缓存，分别跑"整批一次"和"逐条 B 次"，两条路径的输出
逐位相等：长度全等的 `[5, 5, 5]` 最大差 `0.0`，长度不等的 `[3, 5, 7]` 最大差也是 `0.0`
（后者在 `:333-336` 走显式 key 掩码 `arange(max_len) < context_lens`）。也就是说"把 B 次
小 SDPA 换成 1 次大 SDPA"在这台 CPU 上没有引入可见误差，`[B, H_q, D]` 的输出形状不变。

**长度全等时省的掩码也不改结果。** `:330-331` 用一次 `all(length == max_len)` 缓存成
`memo["uniform"]`，为真时 `:332-333` 直接 `_sdpa(q_b, k_b, v_b)` 不给掩码。把同一批
`[5, 5, 5]` 显式喂一个全 True 的 `[3, 1, 1, 5]` 掩码重算，与无掩码结果逐位相等（最大差
`0.0`）。

**镜像读路径与分页路径逐位相同，代价是只在"行序等于批序"时才免拷贝。** `_naive_decode`
在 `:288-295` 判断镜像可用：`k_mirror` 非空、`context.mirror_index` 非 `None`、
`batch <= k_mirror.size(0)`、`max_len <= k_mirror.size(1)`，且 `mirror_rows` 要么为 `None`
要么长度等于 batch。全部满足时 `:302-307` 直接切 `k_mirror[:batch, :max_len]`（或按
`mirror_rows` 做一次行选择），完全跳过逐 token 的分页 gathering。实测四件事：镜像行序等于
批序时与分页路径逐位相同；给 `mirror_rows=[2, 0, 1]` 时，结果等于"按 `(2, 0, 1)` 顺序
重排块表"的分页结果，逐位相同；`mirror_rows=[0, 1, 2]` 与不传 `mirror_rows` 逐位相同；
四个准入条件任缺一个（空张量、`mirror_index` 为 `None`、行数不足、列数不足）都回落到分页
路径，且输出形状仍是 `[3, 4, 8]`，不报错。

**step memo 只在批大小这一维上分叉。** 一次 decode 步骤里 B 条序列要过 28 层，每层都会
重进 `_naive_decode`。批为 1 时 memo 只缓存 `block_ids` 与 `len0` 两个键（`:262-273`），
批大于 1 时缓存 `lens`、`max_len`、`uniform` 三个键（`:276-286`、`:330-331`）；两种情况下
第二次调用都命中已有键，不再做 `.tolist()` 或 `.item()` 的元数据往返。

**GQA 不再复制 KV。** `_sdpa`（`:151-165`）在 `q.size(1) != k.size(1)` 时给
`F.scaled_dot_product_attention` 传 `enable_gqa=True`（`:156-160`），只有遇到不认识这个
参数的老 torch 才回落到 `repeat_interleave`（`:161-165`）。本机 torch 2.15 上 `H_q=4`、
`H_kv=2` 的调用直接返回 `[1, 4, 1, 8]`，没有复制 KV 头。

**口径**：(1) 全部数值来自一次性探针直接调用 `_cache_view`/`_gather_cached`/`_naive_decode`/
`_sdpa` 四个函数，张量手工构造（`D=8`、`H_kv=2`、`H_q=4`、`block_size=4`、32 块），没有经过
`ModelRunner`，所以量的是函数契约不是引擎端到端行为。(2) 上下文用 `types.SimpleNamespace`
拼出 `context_lens`/`block_tables`/`is_prefill`/`mirror_index`/`mirror_rows`/`decode_memo`
六个字段，与 `Context` 的字段同形但不走 `set_context`。(3) "逐位相等"用 `torch.equal`，
"最大差"用 `(a-b).abs().max()` 的 float 打印值。(4) 镜像内容按 `_gather_cached` 的结果
手工铺进 `[4, 16, 2, 8]` 的稠密张量，模拟 runner 写镜像的那一步，不是真的跑一次预填。
(5) `memo` 的键集合是调用一次 `_naive_decode` 之后直接读 `context.decode_memo` 得到的，
没有统计命中率。(6) 行的镜像实验只做了批 3、长度 5，没有扫更大批或更长上下文。

**这条口径抓不到什么**：(1) `_flash_forward`（`:358-384`）一条都没跑，flash-attn 与 CUDA
在本机不可用，所以"两条后端数值等价"这件事本节没有证据。(2) 批内合并省下的是"B 次 SDPA
启动"这一次开销，本节只验了数值等价，没有测墙钟时间，也没有测 28 层乘起来的总收益。
(3) `_cache_view` 的 storage 判定只证明了它在这组块表上是视图，没有覆盖"块表跨 allocator
边界"或"缓存被别处 realloc"的情形。(4) 掩码省略的等价性只在长度 `[5, 5, 5]` 与
`[3, 5, 7]` 两组上验过，`max_len` 为 1、或 `context_lens` 含 0 的退化批没测。(5) 镜像
的 LRU 淘汰与行回收逻辑在 `mini_vllm/engine/model_runner.py`（`:339-382`），本节只用了
现成的行序，没有让 runner 真的淘汰一行后再读。(6) 探针用的是随机权重同分布的 KV，
真实 0.6B 权重的 KV 幅值分布不同，`_sdpa` 的浮点误差量级可能不同 —— 不过三条捷径的
最大差都是 `0.0`，不是"很小"，所以这一条不影响本节结论。

### 7.155 稠密解码镜像的准入：内存预算换成行数，六条拒收路径一条都不留半张镜像

§7.154 量的是注意力的读路径，其中镜像读分支只在 `context.mirror_index` 非 `None` 时生效。
这一节量另一半：`mini_vllm/engine/model_runner.py` 里谁决定这一步要不要写镜像、一张镜像
能装几行、以及写失败时会不会留下"写了一半"的镜像。这一段代码在归档里只有两处痕迹，
都是环境变量表（`:3031-3032` 与 `:3043`），函数级行为没有量过。

**静态面。** 五个方法：`allocate_kv_mirror`（`:290-337`）按预算算行数与窗口并给 28 层
挂视图；`_take_mirror_row`（`:339-363`）空行优先、否则按 LRU 淘汰"不在本批里"的行；
`_release_finished_mirror_rows`（`:365-372`）把已完成序列的行立刻退还；
`_rebuild_mirror_row`（`:374-394`）把序列已有的 `[0, start)` 从分页缓存抄进行里；
`plan_kv_mirror`（`:396-465`）把这一步的行计划写成 `{seq_id: (row, start, end)}`。
预算公式是 `rows = min(max_num_seqs, budget_mb * 2**20 // (stride * per_token))`
（`:320`），其中 `per_token = 2 * num_hidden_layers * num_kv_heads * head_dim * itemsize`
（`:306-314`）；窗口默认 160 token（`:62`）、预算默认 300 MB（`:63`）。

**预算换成行数是阶梯函数，`rows < 2` 直接放弃。** Qwen3-0.6B 的形状（28 层、8 个 KV 头、
头维 128、fp32）下 `per_token` 是 **229376 字节**，按默认窗口 160 算，一张镜像每行
36.7 MB 量级：

| `MINI_VLLM_KV_MIRROR_MB` | 算出的行数 | 结果 | 实际占用字节 |
| --- | --- | --- | --- |
| 0 | 0 | 不分配 | 0 |
| 1 | 0 | 不分配 | 0 |
| 64 | 1 | 不分配（`rows < 2`） | 0 |
| 100 | 2 | 分配 2 行 | 73400320 |
| 128 | 3 | 分配 3 行 | 110100480 |
| 300（默认） | 8 | 分配 8 行 | 293601280 |
| 2000 | 32 | 分配 32 行（被 `max_num_seqs` 截住） | 1174405120 |
| 100000 | 32 | 同上，预算不再起作用 | 1174405120 |

`rows < 2` 的注释（`:315-317`）给的理由是"单行镜像只服务批 1，而批 1 已经走 `_cache_view`
零拷贝，不值得为它付一次写"。所以默认预算下真正的形状是
`[2, 28, 8, 160, 8, 128]`，28 层的 `k_mirror` 是这张大张量的视图（`untyped_storage().data_ptr()`
相等），不是 28 份独立分配。窗口也能单独压：`MINI_VLLM_KV_MIRROR_MAXLEN=8` 时行数涨到
32 行、窗口 8；设 99999 时被 `max_model_len` 夹到 512（`:319-320`）。

**六条拒收路径，全都不写也不读。** `plan_kv_mirror` 的失败语义是"`_mirror_plan` 保持
`None`"，注意力的写与读同时关闭，回落到分页 gather。逐个构造并实测：

| 触发条件 | 代码位置 | `_mirror_plan` |
| --- | --- | --- |
| 镜像未分配（`kv_mirror is None`） | `:406-408` | `None` |
| 序列数超过行数 | `:410-411` | `None` |
| 解码且批只有 1 条 | `:412-417` | `None` |
| 解码且长度不齐（`len({len(seq)}) > 1`） | `:418-427` | `None` |
| 某条序列的 `end` 超过窗口 | `:442-443` | `None` |
| 行缺口要重建但序列没有块表 | `:374-380`（返回 `False`） | `None` |

长度不齐那条是本节最值得记的一处：注释（`:418-427`）直接引了 **cycle 130141** 的实测——
长度 16/6/18 的三个 prompt 在镜像上解码成 `[15,0,0,0]`，分页路径是 `[15,21,80,44]`。
也就是说镜像在混合长度批上不是"慢一点"，而是**读到了别的序列的 token**，所以代码选择
直接拒收而不是靠 `context_lens` 掩码去挡。这条注释是引擎里少数把事故编号写进代码的地方，
它让"镜像只在等长批上开"从优化选择变成了正确性约束。

**成功路径的不变量：写完之后每一行恰好是 `[0, end)`，中间缺口先补。** 预填第一步
（`num_cached_tokens=0`、`num_scheduled_tokens=4`）得到 `{0: (0, 0, 4)}`，`filled` 变成
`[4, 0, 0, 0]`；两条 4-token 序列的等长解码得到 `{8: (0, 3, 4), 9: (1, 3, 4)}`，只写最后
一个位置（`:430-435` 把解码的 `start` 定成 `len(seq) - 1`）。当某行已有 `filled=0` 却要
从 `start=2` 开始时，`_rebuild_mirror_row` 先把 `[0, 2)` 从分页缓存抄进来：实测抄进来的
两行与 `_gather_cached` 逐位相等、`[2:]` 仍是零，随后计划是 `(row, 2, 4)`，即"补齐历史 +
写新位置"。

**行回收有两级，先退完成再淘汰 LRU。** 两行镜像上依次服务 `sa`、`sb`（`last_use` 为 1 与 2），
再来第三条 `sc`：`_take_mirror_row` 在"不在当前批里"的候选里挑 `last_use` 最小的，淘汰
`sa` 拿到行 0（`_mirror_row_of` 从 `{12:0, 13:1}` 变成 `{13:1, 14:0}`）。另一条路是
序列标记完成后下一次 `plan_kv_mirror` 立刻把行退还（`:365-372`），实测 `sa` 置为
`FINISHED` 后 `sc` 直接拿到行 0、`filled` 重置为该步的 4，不需要等淘汰。

**口径**：(1) 探针用 `ModelRunner.__new__` 造对象，只填 `allocate_kv_mirror`/`plan_kv_mirror`
真正读的字段（`enforce_eager`、`config` 的 `dtype`/`max_model_len`/`max_num_seqs`、
`hf_config.num_hidden_layers`、一个 28 子模块的 `nn.Module`、`kv_mirror`/`kv_cache`/五个
`_mirror_*` 槽位），没有构造完整 runner、没有加载 0.6B 权重。(2) 预算表里的"实际占用字节"
是 `rows * stride * per_token` 的乘积，不是 `torch.empty` 之后量到的 RSS。(3) `per_token`
取 28 层、8 KV 头、头维 128、`itemsize=4` 四项手算，与 `:306-314` 的表达式逐项对应。
(4) 行号取自 `mini_vllm/engine/model_runner.py`（812 行）的当前内容，函数跨度按 `def` 到下一个
`def` 计。(5) `_mirror_plan` 的判空只读该属性，没有连带检查 `prepare_prefill` 是否真的
没铺 `mirror_index`（那一层由 §7.154 的读侧实验间接证明）。(6) 环境变量用 `os.environ`
直接设，没有走引擎的配置装载路径，所以"两个变量被谁读"只有 `:301`/`:304` 两处 `getenv`
的静态证据。

**这条口径抓不到什么**：(1) 没有真跑一次生成，所以"镜像打开后 token 序列与关闭时逐位相同"
这条端到端等价性本节没有证据；§7.154 证的是读函数在给定镜像内容下等价。(2) LRU 只测了
两行的最小场景，`_mirror_last_use` 在长时间运行后的偏斜、以及淘汰后重建的频率都没有统计。
(3) 拒收路径都是"函数返回 `None`"，没有测引擎在拒收步上的墙钟代价（多一次 gather 的
绝对值），也没有测默认 8 行在真实 32 并发下命中率是多少。(4) 预算表只算了 Qwen3-0.6B 的
形状，换头数或换 fp16 后 `per_token` 会变，行数阶梯跟着变，本节没有做敏感性扫描。
(5) `_rebuild_mirror_row` 只验了一层的一段拷贝，28 层循环里的层序与 `kv_cache` 的第一维
是否严格对应只看的是同一下标写法，没有跨层对账。(6) 非 eager（CUDA 图）路径直接
`return`（`:298-301`），本节只在 CPU 上验了"不分配"，没有 CUDA 图抓取环境可测。

### 7.156 预填注意力的两级掩码与缓存 gather：分块预填与整段预填差一个浮点末位，gather 是纯重排

§7.155 停在镜像的准入，本节回到预填。`_naive_prefill`（`mini_vllm/layers/attention.py:203-236`）
是 CPU 上唯一处理"变长批 + 分块预填 + 前缀缓存"三种形状的函数，它内部只有两条分支：
从缓存 gather 还是用本步张量直接切、以及给 `_sdpa` 传 `is_causal` 还是显式掩码。这两条
分支的组合决定了一条 prompt 分几次喂进去会不会算出同样的结果 —— 门禁的 B8 全是单步预填，
所以这条等价性在归档里没有痕迹。

**静态面。** 函数按 `cu_seqlens_q`/`cu_seqlens_k` 逐条序列循环（`:208`），把
`first_pos = seqlen_k - seqlen_q`（`:214`）当作"这条序列的第一个 query 在自己的上下文里
的位置"。`block_tables` 非空就走 `_gather_cached`（`:217-218`），否则直接切本步的
`k[k_start:k_end]`（`:219-220`）。掩码只有两种：`first_pos == 0` 且 `seqlen_q == seqlen_k`
时传 `is_causal=True` 不给掩码（`:221-222`），否则用 `k_pos.unsqueeze(0) <= q_pos.unsqueeze(1)`
造一个显式布尔掩码（`:223-226`）。是否铺 `block_tables` 由 `ModelRunner.prepare_prefill`
决定：只有 `cu_seqlens_k[-1] > cu_seqlens_q[-1]`（有缓存前缀或分块）才铺
（`mini_vllm/engine/model_runner.py:509-511`）。

**整段预填与逐条参考差一个浮点末位，不是逐位相等。** 两条长度 3 与 2 的序列一次喂进去，
与"逐条序列、每行单独算因果注意力"的参考相比最大差 `1.19e-07`（fp32 尾数级），`torch.equal`
为假。也就是说批量 SDPA 与逐行 SDPA 在 CPU 上不保证逐位一致 —— 这条事实对"用逐位对账做
回归"的口径是个约束。

**缓存 gather 是纯重排，逐位相等。** 同样的两条序列，把 KV 先写进分页缓存（序列 0 用块 4、
序列 1 用块 6，各自写入自己的 token），让 `block_tables` 非空走 gather，输出与直接切张量
的最大差是 `0.0`，`torch.equal` 为真。`_gather_cached`（`:168-178`）只是
`index + reshape + 切片`，不参与任何算术语义。

**分块预填与整段预填只差一个浮点末位。** 同一条 5-token 序列拆成"前 2 个 token 无缓存"
加"后 3 个 token 从缓存 gather"，拼起来的 5 行与整段一次预填的最大差 `1.19e-07`；只比最后
一行也是 `1.19e-07`。差值的来源是掩码形式而不是 gather：前一块走 `is_causal=True`
（`:221-222`），后一块因为 `first_pos=2` 必须走显式布尔掩码（`:223-226`），两种形式在 SDPA
里落进不同内核。把 3 行整段预填的两种走法放在一起对照：直接切张量走 `is_causal` 的输出，
与 gather 后走显式掩码的输出 **逐位相等**（最大差 `0.0`），说明显式造出来的
`k_pos <= q_pos` 与 `is_causal` 在这组形状上给出同一组被选中的键，上面那个 `1.19e-07`
来自"3 键 vs 5 键"的归约顺序，不是掩码本身漏了键。

**块表里的 `-1` 在中段会变成形状错误，在尾部则无害。** `_gather_cached` 先把
`block_ids[:num_blocks]` 里的负数全部过滤（`:171`），所以 `[4, 5, -1]` 取 5 个 token 时正常
（gather 出 5 行）；但 `[4, -1, 5]` 要 12 个 token 时过滤掉中间那块后只剩 8 行，SDPA 拿到
`k` 的 8 行对 `q` 声明的 12 个键，抛的是
`RuntimeError: The size of tensor a (8) must match the size of tensor b (12)`
—— 报错点在张量形状，不在块表。整张表都是 `-1` 时走 `:173-174` 的防御分支，抛
`RuntimeError: empty block table while gathering the KV cache`，消息点明块表，可读性明显更好。

**口径**：(1) 全部数值来自一次性探针直接调用 `_naive_prefill`/`_gather_cached`/`_sdpa`，
张量手工构造（`D=8`、`H_kv=2`、`H_q=4`、`block_size=4`、32 块、随机 KV）。(2) 上下文用
`SimpleNamespace` 拼 `cu_seqlens_q`/`cu_seqlens_k`/`block_tables`/`is_prefill` 四个字段，
不经过 `set_context`，也不经过 `ModelRunner.prepare_prefill` 的 `slot_mapping` 铺排。
(3) "逐位相等"用 `torch.equal`，"最大差"是 `(a-b).abs().max()` 的打印值，`1.19e-07` 与
`0.0` 都是实测值不是阈值。(4) 逐行参考实现用的是同一台机器上的 `_sdpa(is_causal=True)`，
所以"批量 vs 逐行"的差里不含内核实现差异，只含批形状。(5) 缓存张量按 `block_size=4`
手工写入，序列 1 的块 6 只写了前 2 个位置，其余保持零，没有走 `store_kvcache`。
(6) 分块实验固定为 2+3 两段、序列长度 5，没有扫 chunk 数与 chunk 大小的组合。

**这条口径抓不到什么**：(1) 没有跑真实模型的 `num_cached_tokens` 推进，所以"引擎真的会把
`block_tables` 铺成什么样"只有 `:509-511` 的条件可读，没有端到端观测。(2) 前缀缓存命中
（两条序列共享同一块）只测了"各用各的块"，共享块时的引用计数与覆盖风险没有涉及。
(3) `max_seqlen_q`/`max_seqlen_k` 只在 flash 路径（`:358-384`）用，不进 naive 路径，本节
没有量它们的取值。(4) `scale` 参数在本节固定传 `None`，`Attention.forward` 传的是
`self.scale`（`:386-418`），两者对数值的影响没有对照。(5) 只测了 `-1` 在块表中段与整表负数
两种畸形，块 id 越界（大于 `num_blocks`）没有测。(6) 分块预填在真实引擎里还牵涉
`num_scheduled_tokens` 与调度器的分块上限（§7.152），本节只把两端当黑箱输入。

### 7.157 KV 写入：快慢两条散射路径逐位相同，`slots_nonneg` 是正确性开关而非性能提示

§7.154 与 §7.156 量的都是"读"，本节量"写"。`store_kvcache`（`mini_vllm/layers/attention.py:107-149`）
在 CPU 上只有一条真实路径：`_store_kvcache_torch`（`:61-85`），它按"这一步的槽位是否全非负"
分成 fast path（`index_copy_` 直写，`:70-79`）与 masked path（布尔掩码过滤后写，`:80-85`）。
两个分支的注释都声称"写进去的值相同"，而这个判断（`slots_nonneg`）是每步算一次、由 28 层
共用（`Attention.forward:389-397` 把它塞进 step memo）。本节量的是：这两条路径到底是不是
同一件事、判断错了会怎样、以及镜像写入与分页写入的关系。

**槽位到物理位置的映射是一次整除。** 缓存形状 `[num_blocks, block_size, H_kv, D]`，槽位
`s` 落在第 `s // block_size` 块的第 `s % block_size` 个位置。`block_size=4` 时写槽位
`[5, 6, 7]` 之后，第 1 块的偏移 1、2、3 非零、偏移 0 仍是零 —— 三个 token 连续落在同一块内，
没有跨块错位。

**fast path 与 masked path 逐位相同。** 同一组 `[5, 6, 7]` 槽位，一次走自动判断的 fast path、
一次显式传 `slots_nonneg=False` 逼它走 masked path，两张缓存 `torch.equal` 全为真。这正是
`:73-76` 注释承诺的"全 True 的掩码选中的是每一行，值不变"。

**`slots_nonneg=True` 遇到 `-1` 不是"写错位置"，是直接抛。** 槽位 `[5, -1, 7]` 时
masked path 只写第 5 与第 7 个位置（第 6 个保持零）；如果强行传 `slots_nonneg=True`，
`index_copy_` 抛 `IndexError: index_copy_(): index -1 is out of bounds for dimension 0 with size 32`
—— 负索引不会被静默当成"最后一个槽位"。所以这个 memo 是**正确性开关**：判断错了不会写脏
数据，而是炸在写的那一层。全 `-1` 的槽位表在 masked path 里走 `:82-83` 的 `any()` 早退，
缓存一个字都不改（全零张量的绝对值之和仍是 `0.0`）。

**越界槽位与 dtype 不匹配是两条不同的边界。** 槽位 `999` 超出 32 个物理槽位时同样抛
`IndexError`（`999 is out of bounds ... size 32`），消息点明的是槽位号；缓存是 fp16、key 是
fp32 时走 `:77-78`/`:84-85` 的 `.to(dtype)` 转换，写进去的值与 fp32 原值的最大差是
`0.00041`（fp16 舍入），不是零。空槽位表（`numel() == 0`）在 `store_kvcache:118-119` 直接
返回，缓存不动。

**镜像写入是"额外一次"而不是"替代一次"。** `store_kvcache:138-146` 在分页散射之后判断
`mirror_index is not None and mirror_index.numel() == key.size(0) and k_mirror.numel() > 0`，
三条都成立才调 `_store_kvcache_mirror`（`:87-105`）。实测槽位 `[5, 6, 7]` 配镜像下标
`[3, 4, 16+5]` 时：分页缓存被写，镜像的第 0 行第 3/4 位与第 1 行第 5 位同时被写，两处
内容都是同一批 `key`/`value` 行。把 `mirror_index` 换成只有 1 个元素时，三条守卫的
`numel() == key.size(0)` 不成立，镜像**静默不动**（整张镜像的绝对值之和仍是 `0.0`），
分页写入照常完成 —— 镜像写失败不会回滚分页写，也不会报错。

**口径**：(1) 全部数值来自一次性探针直接调用 `store_kvcache`/`_store_kvcache_torch`，
缓存是手工构造的全零张量（`block_size=4`、`H_kv=2`、`D=8`、8 块 = 32 个物理槽位），
key/value 是 `[3, 2, 8]` 的随机张量。(2) "逐位相同"用 `torch.equal`，"非零位置"用
`(t != 0).any(...)` 的布尔表，"最大差"是 `(a-b).abs().max()` 的打印值。(3) dtype 实验把
缓存建成 `float16`、key 保持 `float32`，差值 `0.00041` 是两者相减的最大值，不是相对误差。
(4) 镜像实验手工铺 `[2, 16, 2, 8]` 的稠密张量，下标按 `row * 16 + position` 构造，与
`ModelRunner` 铺 `mirror_index` 的公式（`model_runner.py:494-496` 预填、`:543` 解码）同形。(5) 三条守卫的
行为是逐个改一个输入验出来的，没有把三种失败同时叠加。(6) 本节不测 Triton 内核路径
（`_get_store_kvcache_kernel` `:28-59`），它在 `key.is_cuda and triton_available()` 时才走
（`:128-137`），本机两个条件都不成立。

**这条口径抓不到什么**：(1) 没有跑 28 层，所以"memo 里那个 `slots_nonneg` 一直是对的"
这条只能靠 `:389-397` 的计算方式读出来，没有在真实 decode 步上验证过它与
`slot_mapping.min()` 一致。(2) `index_copy_` 的负索引行为是 torch 2.15 的实现，换成旧版本
是否同样抛 `IndexError` 没有测。(3) 镜像写入只验了"写进去的行等于 key/value"，没有验
`mirror_rows`/`mirror_index` 在多序列交错批里的下标正确性（那部分在 §7.155 的行计划里）。
(4) 分页写入与镜像写入的先后顺序意味着中途异常会留下"分页已写、镜像未写"的中间态，本节
没有构造这种异常。(5) `block_size` 只用了 4，真实引擎用 256，跨块写入（一个 token 落在
块边界）没有单独测。(6) fp16 转换的误差只报了一个最大值，没有统计整批 token 的分布，也
没有对比 bf16。

### 7.158 位置编码与归一化：RoPE 保范数到 9.5e-07，RMSNorm 在 fp16 输入上回吐 fp32

`mini_vllm/layers/rotary_embedding.py`（47 行）与 `mini_vllm/layers/layernorm.py`（56 行）是引擎里
最短的两个模块，也是归档里唯一"只有传递可达、没有任何测试文件直接 import"的那一类
（§7.132 只记了可达性，没有量行为）。两个模块都被 28 层反复调用，前者的保范数性质决定
attention 的 scale 能不能只看 `head_dim`，后者的 dtype 决定解码步会不会在层间被静默升精度。

**静态面。** RoPE 三件东西：`apply_rotary_emb`（`:15-24`）把最后一维劈成两半做旋转
（`x1*cos - x2*sin`、`x2*cos + x1*sin`）；`RotaryEmbedding`（`:27-42`）在建表时用
`inv_freq = 1 / base ** (arange(0, dim, 2) / dim)`（`:32`）、`freqs = einsum(positions, inv_freq)`
（`:34`）、`cache = cat(cos, sin)` 后 `unsqueeze_(1)`（`:35`）；`get_rope` 是 `lru_cache(maxsize=8)`
的工厂（`:45-47`）。RMSNorm 只有一句数学：`x * rsqrt(mean(x^2, dim=-1) + eps)`（`:12-14`），
`rms_forward`（`:26-33`）与 `add_rms_forward`（`:35-47`）都先按需升到 fp32 再乘
`self.weight`（初值全 1，`:21`）。

**RoPE 表：一行 `head_size` 个数，前半是 cos、后半是 sin，平方和恒为 `head_size/2`。**
`head_size=128`、`max_position=512`、`base=1e6` 建出来的缓存形状是 `[512, 1, 128]`、
dtype `float32`（与模型 dtype 无关）。`inv_freq` 首项是 `1.0`、末项是 `1.24e-06`
（`1e6^(-126/128)` 量级），表本身与 `cos(outer(positions, inv_freq))` 逐位相等（最大差 `0.0`）。
第 0 行前半全为 `1`、后半全为 `0`，所以位置 0 的旋转是**精确恒等**：`rope(positions=0)` 的
输出与原张量 `torch.equal`。

| 性质 | 测法 | 结果 |
| --- | --- | --- |
| 位置 0 恒等 | `torch.equal` 对比输入 | 真（query 与 key 都是） |
| 保范数 | 旋转前后逐头 L2 范数 | 最大差 `9.54e-07`，相对 `8.77e-08` |
| 半维规范化 | 整行平方和 | 恒为 `64`（=`head_size/2`） |
| 旋转公式 | `cat` 写法逐位对比 | 相等 |
| 半维偏置 | 前半范数与后半范数 | 可以差 `2.41`，不保证两半等范 |

最后一行值得单独记：旋转把能量在**成对维度之间**搬运，所以整头范数不变、两个半维各自的
范数却可以差很多（实测 `2.41`）。fp16 输入下 `apply_rotary_emb` 返回 fp16，与 fp32 结果转
fp16 后的最大差是 `0.00167`。

**`get_rope` 的 `lru_cache(maxsize=8)` 是有界的。** 同一组 `(head_size, rotary_dim, max_position, base)`
连调两次返回同一个对象（`hits=1, misses=1`）；再喂 8 组不同 `base` 之后缓存项数停在 `8`、
`misses=9`，最初那个对象被淘汰 —— 第 9 个配置会重新建表。全进程只有 1 种模型时这没有
影响，但它意味着"建表只发生一次"的说法只在 ≤8 种配置下成立。另外两条边界：`rotary_dim`
小于 `head_size` 时 `:31` 的 `assert` 抛
`AssertionError: partial rotary embeddings are not supported`；`positions` 取到
`max_position` 时按索引抛 `IndexError: index 512 is out of bounds for dimension 0 with size 512`，
不会钳位、也不会回绕到 0。

**RMSNorm 是"只除均方根"，不是 LayerNorm。** 把整行加一个常数后输出会变（`x+3` 与
`x` 的结果差一个 `3/rms` 项），这一点如果被当成 LayerNorm 去推数值会错。实测输出与手工
`x / sqrt(mean(x^2)+eps)` 的最大差是 `2.1e-06`；`weight` 全 1 时每行输出范数等于
`sqrt(hidden_size)`（`64` 维时与 `8.0` 的差在 `4e-06` 以内）。`eps` 是加在**均方**上的：`eps=1.0`、
输入全 1 时输出 `0.7071`（即 `1/sqrt(2)`），输入全 `1e4` 时输出 `1.0` —— eps 在大值上
完全不起作用。全零输入在默认 `eps=1e-6` 下输出 0，但 `eps=0.0` 时 `rsqrt(0)` 是 `inf`、
`0 * inf` 得到 **NaN**：这条路径引擎不会走到（eps 由 config 给正值），但它是唯一能让
RMSNorm 产出 NaN 的输入。

**残余连接接口返回的是"加过之后的 residual"，逐位等于 `x + residual`。**
`add_rms_forward`（`:35-47`）在 fp32 下先 `total = x + residual` 再把 `residual` 覆盖成
`total`，返回 `(norm(total) * weight, total)`；实测返回的第二个张量与 `x + residual`
`torch.equal` 为真，第一个张量与 `rms_forward(x + residual)` 也逐位相等。也就是说
"融合的 residual add"只是把加法挪进同一个函数，没有改变任何数值。

**fp16 输入会被静默升成 fp32 输出。** 这是本节最实用的一条：`rms_forward` 在
`:28-33` 里把 `out` 转回 `orig_dtype`，但紧接着 `return out * self.weight`，而 `weight`
是 fp32 参数（`:21`），所以 fp16 输入拿到的是 **fp32 输出**（`rms_forward` 与 `forward`
两个入口都是）。`add_rms_forward` 的 residual 分支反而把 `total` 转回 fp16（`:43`），于是
同一层里"归一化输出"是 fp32、"新 residual"是 fp16。fp32 模型上这条不生效（`dtype is _f32`
走的是 `:38-40` 的原地分支），但它意味着**换成 fp16/bf16 权重后，层间张量 dtype 不再由
输入决定** —— 这正是"降精度"实验必须先验的一件事。

**口径**：(1) 全部数值来自一次性探针，RoPE 用 `head_size=128`、`max_position=512`、
`base=1e6`（与 Qwen3-0.6B config 同量级），RMSNorm 用 `hidden_size=64`、默认 `eps=1e-6`。
(2) "保范数"是逐头 `norm(dim=-1)` 的差，不是余弦相似度；相对差按 `|n1-n0|/n0` 的最大值算。
(3) 表与 `outer` 的对照用 `torch.cos`/`torch.sin` 在 fp32 上现算，逐位比较 `torch.equal` 在
该对照上未单独打印，打印的是最大差。(4) fp16 实验只把输入转 half，`weight` 仍是 fp32，
所以"输出 dtype"这一条是模块接口行为，不是完整 fp16 推理的行为。(5) `lru_cache` 的计数
是 `get_rope.cache_info()` 的直接读数，含本节前面调用留下的命中。(6) `eps=0` 的 NaN 是
手工构造的非法配置，引擎不会产生它，本节只用它标出唯一会出 NaN 的输入。

**这条口径抓不到什么**：(1) 没有跑真实 0.6B 模型，所以"28 层累积后 RoPE 的 `9.54e-07`
会不会放大成可见误差"没有端到端证据。(2) 表里的 `base=1e6` 与 config 的 `rope_theta`
是否一致只按量级对齐，没有读 `qwen3.py` 的取值路径（§7.135 记过 `rope_theta` 差 100 倍，
但那是配置面）。(3) `maybe_compile` 装饰的两条路径（`:38`、`:26`）在本机没有触发编译，
编译后的数值一致性未验。(4) RMSNorm 只测了 fp16，bf16 与 fp8 未测；`weight` 不是全 1 时
输出范数的偏差也没测。(5) 长位置（接近 `max_position`）的表精度只统计了首末两行，中间
位置的 cos/sin 误差分布没有扫。(6) `apply_rotary_emb` 的 `_chunk`/`_cat` 走的是"半维
交错"约定，与 HF 的 `rotate_half` 是否逐位一致只按公式对照过，没有与 transformers 的
实现做交叉验证。

### 7.159 Qwen3 的逐头 q/k 归一化与 SwiGLU 门控：逐头口径差 0.88，silu 只吃前半

`mini_vllm/models/qwen3.py`（176 行）是归档里唯一"模型装配"文件，前面的节只消费它的产物
（§7.153 用它的 `qkv_proj` 选行面板、§7.158 用它的 `RMSNorm`/`get_rope`），没有一节量过它自己
的三条口径：q/k 归一化到底作用在哪个轴上、SwiGLU 的两半怎么分、`head_dim` 从哪来。
这三条都直接改数值——作用轴选错是"能跑但错"的那类 bug，且 `benchmarks/golden/` 抓不到。

**静态面。** `Qwen3Attention` 先算三个尺寸：`head_dim` 缺省时取 `hidden // total_num_heads`
（`:38`），`q_size = num_heads * head_dim`、`kv_size = num_kv_heads * head_dim`（`:39-40`），
一次 `qkv_proj` 出来按 `[q_size, kv_size, kv_size]` 三段切（`:41`、`:75`）。之后
`q.view(-1, num_heads, head_dim)`、`k.view(-1, num_kv_heads, head_dim)`（`:76-78`），
`use_qk_norm` 为真时分别过 `self.q_norm` / `self.k_norm`（`:79-81`），再进 RoPE（`:82`）、
attention（`:83`）、`o_proj`（`:84`）。两个归一化在 `:65-67` 按 `head_dim` 建，权重形状因此是
`(head_dim,)` 而不是 `(q_size,)`。SwiGLU 在 `mini_vllm/layers/activation.py`：
`SiluAndMul.forward` 只有两行——`_chunk(x, 2, -1)` 后 `_silu(x) * y`（`:17-19`），
`Qwen3MLP` 把 `gate_up_proj` 建成 `[intermediate] * 2` 的合并列并行层（`qwen3.py:90`），
权重映射里 `gate_proj → 0`、`up_proj → 1`（`:158-163`）。

**逐头归一化。** tiny 配置（`hidden=32`、4 头、2 个 KV 头、`head_dim=8`、fp32、`eps=1e-06`、
naive backend）下 `qkv_proj` 输出 64 列 = 32 + 16 + 16，切完 reshape 成 `(5, 4, 8)` 与 `(5, 2, 8)`。
`q_norm.weight` 形状 `(8,)`，与 `head_dim` 相等、与 `q_size=32` 不等。手工公式
`q * rsqrt(mean(q^2, -1, keepdim=True) + eps) * weight` 与模块输出逐位相等（最大差 `0.0`）。
归一化后每个头的 L2 范数落在 `sqrt(head_dim)` 附近（权重按 `N(1, 0.02)` 扰动后实测
2.803 / 2.800 / 2.884 / 2.794，`sqrt(8)` 是 2.828；k 的两个头 2.801 / 2.834）——
即"每个头各自 RMS=1"，不是"整条 q 向量 RMS=1"。

把同一份 q 改成按 `q_size` 整条归一化（`reshape(T, H*D)` 后再散回头）再比，最大差
**0.879**（相对 0.371）。这是本节最硬的一条：作用轴从 `head_dim` 换到 `q_size` 不是舍入级差别，
是 O(1) 的数值差别，而两种写法在 shape 上都合法、都能跑完。

**"尺度不变"有 eps 边界。** RMSNorm 对输入的整头缩放理论上不变，实际只在不缩放项远大于
`eps` 时成立。把同一份 q 乘不同系数再归一化，与原始归一化结果的最大差：

| 缩放系数 | 与未缩放归一化结果的最大差 |
| --- | --- |
| 1e-3 | 1.81 |
| 1e-1 | 4.45e-03 |
| 10 | 4.46e-05 |
| 1000 | 4.49e-05 |

`eps=1e-06` 是绝对量，当头 RMS 掉到 1e-3 量级时 `variance + eps` 里的 `eps` 已经压过信号，
归一化输出整体偏大约三个数量级；`1e-1` 时还有 4.45e-03 的残差。另一方面即使缩放 10 倍、
1000 倍，残差也只降到 4e-05 量级而不再继续变小——这是 fp32 里平方和的舍入误差，
不是公式偏差。结论：`q_norm` 只能吸收"整头同比例缩放"，一旦某头的 RMS 接近 `eps` 的平方根，
它就不再是尺度不变的，而这一点在 fp32 权重上通常不会发生。

**dtype 与开关。** `rms_forward`（`layernorm.py:26-33`）先升 fp32 算、再按需降回原 dtype，
最后乘 `self.weight`；由于权重是 fp32，`q_norm` 吃 fp16 输入吐 **fp32**（`out.to(fp16) * fp32`
被提升），吃 fp64 输入吐 fp64。`use_qk_norm=False` 时 `:65` 分支不建子模块，
`hasattr(attn, "q_norm")` 为 False（不是建了不用）。`Qwen3ForCausalLM.use_qk_norm = True`（`:155`）、
实例化时被 `getattr(config, "use_qk_norm", ...)` 覆盖（`:166`），`llama.py:13` 的子类把类属性置
`False` 来关掉；`Qwen3DecoderLayer` 把 `use_qk_norm` 一路透传（`:113`），两层 RMSNorm 的 `eps`
都取 `config.rms_norm_eps`（`:106`、`:121-122`）。真实 0.6B 配置是 `head_dim=128`、
16 头、8 个 KV 头、28 层，`128 * 16 = 2048` 与 `hidden_size=1024` 不等，所以走的是显式
`head_dim` 而不是 `hidden // heads` 的兜底；两个归一化逐层共 7168 个参数（28672 B，28 KiB），
在 0.6B 的体量里可以忽略。

**SwiGLU 的两半。** `SiluAndMul` 与显式的 `silu(x[..., :d]) * x[..., d:]` 逐位相等
（`torch.equal` 为 True，最大差 `0.0`），换非连续输入（转置再转回）仍逐位相等；
`chunk` 沿最后一维走，所以 1 维、3 维输入都能用（输出形状分别是 `(24,)`、`(2, 3, 24)`）。
最后一维是奇数时没有显式校验：49 列被切成 25 与 24，乘法广播失败并抛
`RuntimeError: The size of tensor a (25) must match the size of tensor b (24) at non-singleton dimension 1`。

打包顺序用一个 tiny `Qwen3MLP` 直接验：`gate_up_proj.weight` 形状 `[2*inter, hidden]`，
一次矩阵乘后把前半过 `silu` 乘后半、再过 `down_proj`，与模块输出差 **2.24e-08**；
反过来（后半过 `silu`、前半当门）差 **2.61e-02**。两者差 6 个数量级，说明前一半确实是
`gate_proj`（吃 `silu`）、后一半是 `up_proj`，与权重映射 `gate_proj → 0`、`up_proj → 1` 一致。
`VocabParallelEmbedding` 与 `lm_head` 在 `tie_word_embeddings=True` 时共享同一块存储
（`data_ptr` 相等为 True，`:170-172` 直接赋值 `.data`），模型全部参数 dtype 都是 fp32。

**口径。** 单序列 `T=5` 或 `T=6`、tiny 配置、naive backend、fp32、`MINI_VLLM_COMPILE` 未设
（CPU 上 `compile_enabled()` 默认 False，`SiluAndMul`/`rms_forward` 因此是普通函数而不是编译图）。
per-head L2 的数字带 `N(1, 0.02)` 的权重扰动，只用来验证"归一化轴是 `head_dim`"，不是精度指标。
本节所有数字都来自一次性探针，不进任何 gate。

**这条口径抓不到什么。** (1) 没有加载真实 0.6B 权重，逐头归一化在实际权重上的量级、
以及 `q_norm` 权重是否真的一头一个标量，只由 config 算术和代码路径推断；(2) 没在
`torch.compile` 打开时重测 `SiluAndMul`，图融合后是否仍逐位等于显式写法未知；(3) 没做
attention 端到端数值——`Attention.forward` 需要构造 `context`（prefill/decode 分派），本探针只量到
`q`/`k` 出归一化这一步；(4) 没量 qk-norm 的耗时，小 batch 下两次 `rsqrt` 不可分辨；(5) 没覆盖
`tp_size > 1` 时 `QKVParallelLinear` 的列切分与 `q_norm` 的交互；(6) 没验真实 HF checkpoint 的
`q_norm.weight` 形状能否被加载器接受，只看了建模块这一侧。

### 7.160 模型注册表只认 architectures 的第一个匹配：Qwen3 权重走 Llama 类只警告，反向却硬失败

`mini_vllm/models/__init__.py`（25 行）与 `mini_vllm/models/llama.py`（24 行）是整个模型栈的
入口，却是归档里唯一"四个类共用一个实现、差异只有一个类属性"的地方。§7.159 量了 qk-norm 的
数值口径，但没量**谁来选这个开关**：`architectures` 写错一个字，引擎不会报错，而是换一个类、
去掉 qk-norm、再照常加载——这条链上的静默程度决定了"服务了错的模型"能不能被看见。

**静态面。** 注册表是一个字面量字典，挂着四个名字（`:10-15`）；`get_model_class`（`:18-25`）
先 `getattr(hf_config, "architectures", None) or []`（`:19`），再按顺序遍历、命中即返回
（`:20-22`），全不命中才抛 `ValueError`，消息里带原始 `architectures` 的 repr 和
`sorted(MODEL_REGISTRY)`（`:23-25`）。调用点只有一处：`model_runner.py:115` 在建模型前取类，
`:116` 实例化，`:117` 立刻 `load_model`——三者都在 `:113-118` 的 `set_default_dtype`/`set_default_device`
窗口里。`llama.py` 的三行 `class ... (Qwen3ForCausalLM): use_qk_norm = False`（`:12-21`）
把"Llama 家族不归一化 q/k"表达成一个类属性，`Qwen2`/`Mistral` 直接继承它。

**分派行为。** 四个 arch 字符串各自返回**同一个对象**（`is MODEL_REGISTRY[...]` 全部为 True），
`LlamaForCausalLM.__mro__` 前四段是 `LlamaForCausalLM → Qwen3ForCausalLM → Module → object`，
`packed_modules_mapping` 与 Qwen3 的逐项相等（`q_proj → (qkv_proj, q)`、`k_proj/k`、`v_proj/v`、
`gate_proj → (gate_up_proj, 0)`、`up_proj → (gate_up_proj, 1)`）。错误路径的消息是

`unsupported architecture(s) ['FooForCausalLM']; supported: ['LlamaForCausalLM', 'MistralForCausalLM', 'Qwen2ForCausalLM', 'Qwen3ForCausalLM']`

四个边界写法都能走到这条消息：`architectures=[]`、缺这个属性、`architectures=None` 三条都渲染成
`unsupported architecture(s) []`——因为 `:19` 的 `or []` 把三种"空"合并了；而**传一个裸字符串**
`"Qwen3ForCausalLM"` 也不是"遍历字符"，`str` 没有 `architectures` 属性，同样落到 `[]`。
大小写敏感（全小写直接 `ValueError`）；`architectures` 是 tuple 或 dict 都能跑
（dict 遍历键）；列表里前一个是未知、后一个是已知时返回**后一个**（实测
`["Foo", "MistralForCausalLM"] → MistralForCausalLM`）——即"第一个匹配"，不是"必须全部已知"。

**类属性只是兜底。** `Qwen3ForCausalLM.use_qk_norm = True`（`qwen3.py:155`）在 `:166` 被
`getattr(config, "use_qk_norm", self.use_qk_norm)` 覆盖，所以 config 能双向压过类：
tiny 配置下同一个类，`use_qk_norm` 缺省/`False`/`True` 三种 config 分别建出
`(True, 27968)`、`(False, 27936)`、`(True, 27968)` 的（qk-norm 开关、参数数）；`LlamaForCausalLM`
反过来也吃 `use_qk_norm: True` 建出 qk-norm。参数差恒等于 `2 * head_dim * num_layers`
（tiny 是 32；真实 0.6B 是 `2 * 128 * 28 = 7168`）。

**checkpoint 与类不匹配是**非对称**的。** 用 tiny 模型导出一份 HF 分片命名的 safetensors
（融合后的 `state_dict` 19 个键，拆成 `q_proj`/`k_proj`/`v_proj` 与 `gate_proj`/`up_proj` 后 25 个键）：

| 方向 | 结果 |
| --- | --- |
| Qwen3 权重 → Llama 类 | 加载成功，4 条 warning（2 层 × q/k），logits 最大差 0.261 |
| Qwen3 权重 → Qwen3 类 | 逐位相等（`torch.equal` 为 True） |
| 去掉 qk-norm 的权重 → Qwen3 类 | `ValueError: incomplete checkpoint ...: 4 parameter(s) never arrived ...` |

丢权重那一侧**不是静默**：`_plan_one` 在 `model.get_parameter` 抛 `AttributeError` 时
`logger.warning("checkpoint tensor %r in %s matches no parameter of %s; skipping it", ...)`
（`loader.py:219-226`）并返回 `None`，tensor 因此根本不进 plan。真实 0.6B 走错类会打
**56 条** warning（28 层 × 2），丢 7168 个参数，进程照常 exit 0。反过来缺参数是硬失败：
`named_parameters()` 里没到货的 4 个 qk-norm 参数被 `loader.py` 的 "never arrived" 分支拦下
（消息里点名第一个 `model.layers.0.self_attn.q_norm.weight`）。

顺带一条静态事实：`load_model` 里 `skipped: list[str] = []`（`:254`）与
`skipped.append(...)`（`:260`）之后再没有任何读取——这个列表是死变量，真正面向用户的报告
来自 `_plan_one` 的 `logger.warning`。也就是说"跳过了哪些 tensor"只以 warning 形式存在，
默认 logging 配置下打到 stderr，谁把 logger 关掉谁就彻底看不见。

**口径。** tiny 配置（`hidden=32`、4 头、2 个 KV 头、`head_dim=8`、2 层、`vocab=50`、fp32、
naive backend、`tie_word_embeddings=True`），随机初始化（线性层 `N(0, 0.05)`、qk-norm 权重
`N(1, 0.1)`），单序列 5 token 的 prefill（`set_context(is_prefill=True, slot_mapping=arange(5))`）。
logits 最大差是同一份权重下"归一化 vs 不归一化"的一次前向差，不是精度指标。

**这条口径抓不到什么。** (1) 用的是随机 tiny 权重，真实 Qwen3 的 qk-norm 权重离 1 多远、
丢掉它会不会改贪心输出，本节只有"argmax 5 行全同"这一个反例样本，不足以证明真实模型不变；
(2) 只测了 prefill 单序列，没测 decode、prefix cache 或 chunked prefill；(3) 没有 fp16/bf16
下的同一对照；(4) 没测 `tie_word_embeddings=False` 与 `tp_size > 1` 时的分片加载；
(5) 没加载真实 HF Llama 权重，"形状能对上"只由 tiny 导出验证；(6) warning 的可见性依赖
logging 配置，本节只确认它走 `logger.warning`，没验证 API server 下的 logger 去向。

### 7.161 OpenAI 兼容 schema：pydantic 挡下 12 类越界，top_k 全放行，非字符串 content 拍平成 500

`mini_vllm/server/protocol.py`（102 行）是唯一"对外契约"文件：六个 pydantic 模型定义
`/v1/completions`、`/v1/chat/completions`、`/tokenize`、`/detokenize` 的 body 形状。
§7.144 量的是引擎侧 `SamplingParams` 的校验，本节量的是它**前面**这一层：HTTP body 进 pydantic
时被挡住什么、放过去什么，以及"放过去"的那部分由谁接手。两层之间的缝决定了畸形请求是
400 还是 500。

**静态面。** 所有模型都是 `model_config = {"extra": "allow"}`（`_LENIENT`，`:9`），即未知字段
不报错、原样保留——注释写明这是为了兼容 OpenAI 客户端多发的 `presence_penalty`/`logit_bias`
（`:7-8`）。`CompletionRequest`（`:12-30`）的 17 个字段里 9 个带 `Field` 约束；`ChatCompletionRequest`
（`:55-76`）多一个 `max_completion_tokens` 与 `chat_template_kwargs`，另有
`effective_max_tokens` 属性（`:78-80`）；`ChatMessage.text()`（`:40-52`）负责把 OpenAI 的
`content`（字符串或 content-part 列表）拍平成文本；`Usage`（`:99-102`）三个字段全默认 0。

**协议层：26 个边界值，12 个被挡、14 个放行。** 全部用 `CompletionRequest(prompt="hi", ...)` 喂：

| 被挡下的（`ValidationError`） | 触发条件 |
| --- | --- |
| `max_tokens` 0、-1 | `ge=1` |
| `temperature` -0.1、NaN | `ge=0.0`（NaN 与任何数比较都为假，所以落进 `greater_than_equal`） |
| `top_p` 0.0、1.0001 | `gt=0.0, le=1.0` |
| `min_tokens` -1 | `ge=0` |
| `repetition_penalty` 0 | `gt=0.0` |
| `seed` -1、`2**63` | `ge=0, le=2**63-1` |
| `n` 0、9 | `ge=1, le=8` |

放行的 14 个是：`max_tokens=1`、`temperature` 取 0.0 / 1e9 / `inf`、`top_p` 取 1.0 / 1e-9、
`top_k` 取 -100 / 0 / 1e12 / `True`、`repetition_penalty=1e-9`、`seed=2**63-1`、`n=8`、
`temperature=True`。两条要点：**`temperature` 没有上界**，`inf` 能过协议层；**`top_k` 一个约束
都没有**（`:18` 是裸 `int = -1`），负值、0、万亿都合法。`bool` 也漏得进来——`top_k=True` 变成
`1`、`temperature=True` 变成 `1.0`（pydantic 非严格模式把 `bool` 当 `int` 收下）。

未知字段确实留着：`presence_penalty=0.5`、`logit_bias={"1": 1}`、`foo="bar"` 三个都进了
`model_extra`，也出现在 `model_dump()` 里。`prompt` 的联合类型按分支报错：`prompt=123` 是
`string_type`；`[1, "a"]` 报四条错（`str`、`list[str]`、`list[int]`、`list[list[int]]` 各一条）；
`[1,2,3]` 与 `[[1,2],[3]]` 正常收下；`[]`、`[[]]`、`["a","b"]` 也合法。

**第二层接手了什么。** 把协议层放行的值继续交给 `SamplingParams`（引擎侧，§7.144 量过它的
21 处 raise）：

| 协议层放行 | 引擎层结果 |
| --- | --- |
| `top_k=0` | 归一化成 -1 |
| `top_k=-5` | `ValueError: top_k must be -1/0 (disabled) or a positive integer` |
| `top_k=2**31-1` | 接受 |
| `top_k=2**31` | `ValueError: top_k must be <= 2147483647 ... got 2147483648` |
| `temperature=inf` | `ValueError: temperature must be finite, got inf` |
| `max_tokens=1e9` | 接受 |
| `seed=2**63-1` | 接受 |
| `seed=2**63-1, n=8` | `check_seed_overflow` 抛 `seed + n - 1 must be <= 9223372036854775807` |

也就是说 `top_k` 的**全部**语义校验都在第二层，`temperature` 的"是否有界"也有一半在第二层。
`seed + n - 1` 的溢出只能在拿到 `n` 的地方查（`sampling_params.py:72-82`），协议层分别看两个
字段都合法。

**400 与 500 的分界。** `pydantic.ValidationError` 是 `ValueError` 的子类（实测
`issubclass(ValidationError, ValueError)` 为 True），而 `api_server.py` 只有
`@app.exception_handler(ValueError)` 一条 400 通道（`:711-713`，另有 `RequestValidationError`
的专用 400 通道 `:728-733`）与一条 `@app.exception_handler(Exception)` 的 500 通道（`:719-724`）。
所以上面 12 个 `ValidationError` 和引擎侧的每个 `ValueError` 都是 400。

缝在 `ChatMessage.text()`。它的拍平规则是：`content=None` → `""`；字符串原样；part 列表里
`type` 为 `None` 或 `"text"` 的取 `text`（缺省 `""`），type 不是 `"text"` 但只要带字符串 `text`
也照收（`:50-51`）。实测 `"hi"` → `"hi"`、两个 text part → `"ab"`、`image_url` part → `""`、
`{"type":"junk","text":"x"}` → `"x"`、`{"text":"no-type"}` → `"no-type"`、`{"type":"text"}` → `""`。
但 `content` 的类型是 `list[dict[str, Any]]`，`text` 不校验类型：`[{"type":"text","text":123}]`
能通过 pydantic，然后在 `"".join(parts)` 上抛
`TypeError: sequence item 0: expected str instance, int found`。这个调用发生在
`_apply_chat_template` 的第一行列表推导（`api_server.py:143`），在 try 之外，于是落到
`Exception` 的 500 通道——同一份请求体，`["plain"]` 这种非法形状是 400，`text: 123` 这种
"形状合法、内容非法"是 500。另外 `chat_template_kwargs` 里任何让 tokenizer 抛异常的东西都被
`:150-156` 的 `except Exception: pass` 吞掉，回退成 `"role: content\n..."` 纯文本 transcript
（实测 `user: ok` + 空 assistant 得到 `'user: ok\nassistant: \nassistant: '`）。

**尺寸与默认值。** `effective_max_tokens` 是 `max_completion_tokens or max_tokens`：两者都给时
取 `max_completion_tokens`（5 对 7 得 5），只给 `max_tokens` 得 7，都不给得 `None`——而
`_build_sampling_params` 用 `raw_max_tokens or default_max_tokens`（`api_server.py:177-178`）
把 `None` 换成服务端默认。`Usage` 三个字段默认全 0，实际响应里 `total_tokens` 由
`prompt_tokens + completion_tokens` 现加（`api_server.py:473` 等处），不是 `Usage` 自己算的。

**口径。** 纯 schema 层实测：pydantic v2 直接构造模型，未起 HTTP 服务、未接 tokenizer；`inf`/NaN
用 `math.inf`/`math.nan` 传入。`_apply_chat_template` 的 TypeError 用 `tokenizer=None` 触发，
只验证"拍平发生在 try 之外"，不代表真实 tokenizer 路径的全部行为。

**这条口径抓不到什么。** (1) 没起 FastAPI 服务，400/500 的映射是根据三条 handler 的注册关系
读出来的，没有抓真实响应体；(2) 没测 streaming 分支的错误形状（SSE 里的 `engine_error`）；
(3) 没覆盖 `/v1/models`、`/health` 与鉴权中间件；(4) `ChatMessage.text()` 的图像/音频 part 只
验证了"被丢弃"，没验证真实多模态模型该不该收；(5) 没测 `n>1` 时 `seed+j` 的实际重放一致性
（§7.148 量过 seed 不变量）；(6) 没验证 `extra=allow` 在 `model_dump(exclude_unset=True)` 下的
行为差异。

### 7.162 Sequence 的两份状态：block 几何在构造时冻结，pickle 之后 4 个属性消失、decode 序列的 `token_ids` 变空

`mini_vllm/engine/sequence.py`（162 行）是调度器唯一持久的对象：prompt、生成 token、
KV block table 全挂在它身上。前面几节都把它当输入（§7.152 量调度、§7.147 量请求契约），
没有一节量过它自己的不变量——尤其是"构造时到底是深拷贝还是引用"、"改 `block_size`
会不会改到活着的序列"、"跨进程那一份到底带走了什么"。这三条任何一条错都会表现为
"偶发的错 token / 错 block"，而且都不会让测试变红。

**静态面。** 两个类属性：`block_size = 256`（`:29`）与 `counter = count()`（`:30`）。
`__init__` 先拒空 prompt（`:33-34`），再逐个检查 token 是不是 `numbers.Integral`（`:41-45`），
然后 `copy(token_ids)`（`:50`）、把 `block_size` 抄成实例属性（`:61`）、
`num_cached_tokens`/`num_scheduled_tokens` 置 0（`:62-63`）、`is_prefill=True`（`:64`）、
`block_table=[]`（`:65`）、`sampling_params` 缺省时现建一个（`:66`）。`append_token`（`:107-110`）
只动 `token_ids`/`last_token`/`num_tokens` 三样。`__getstate__`/`__setstate__`（`:114-161`）
是自定义的 8 元组，且兼容旧的 6 元组。

**容量几何。** `num_blocks` 是上取整（`:96-97`）、`last_block_num_tokens` 用
`num_tokens - (num_blocks-1) * block_size`（`:99-101`），所以长度正好是块整数倍时
最后一块报**满块**而不是 0（4 个 token、`block_size=4` 实测 `num_blocks=1`、
`last_block_num_tokens=4`）。`block(i)` 是纯切片（`:103-105`），越界是 `AssertionError`
不是 `IndexError`；10 个 token、块长 4 时三块分别是 `[0,1,2,3]`、`[4,5,6,7]`、`[8,9]`。

`block_size` 在**构造时冻结**：`set_block_size(4)`（`:69-71`）只改类属性，先前建好的序列
仍然是 256（`num_blocks` 还是 1），新序列才是 4（`num_blocks` 3）。这正是 `:54-60` 注释
在防的事——如果每次访问都过类属性，第二个引擎（或一次重配）会让活着的序列重新分块，
`block(i)` 这个 `compute_hash` 的输入就变了。默认值 256 与 `Config.kvcache_block_size`
的默认值一致（`config.py:45`）。

**token id 校验。** 5 类畸形输入全部被 `:41-45` 拦下，消息统一是
`prompt token id <repr> (<type>) is not an integer`：`[]` 走另一条
`prompt must contain at least one token`；`1.5`、`"3"`、NaN、`None` 走类型分支。
两个"看着畸形其实合法"的：`True` 是 `numbers.Integral`，`Sequence([True]).token_ids` 就是
`[True]`（当 1 用）；`np.int64(5)` 也是 `Integral`，收下后原样存成 `[5]` 的成员。

**pickle 两份状态。** prefill 序列带完整 `token_ids`，decode 序列只带 `last_token`：
同一份 4 token 的 decode 序列 pickle 往返后 `token_ids` 是 `[]`、`last_token` 是 9、
`num_tokens` 仍是 4——于是 `len(seq)` 报 4，`seq[0]` 却抛 `IndexError`。
`prompt_token_ids` 因为是对空列表切片，返回 `[]` 而不报错。**四个属性在往返后彻底消失**：
`seq_id`、`status`、`sampling_params`、`finish_reason`（`__init__` 不再跑，state 里也没有），
留下的是 `token_ids`/`last_token`/`num_tokens`/`num_prompt_tokens`/`num_cached_tokens`/
`num_scheduled_tokens`/`block_table`/`block_size`/`is_prefill` 九个。`block_table` 与两个计数
都原样带过去（实测 `[5, 6]`、2、1）。

`block_size` 与 `is_prefill` 是**跟着走**的：往返后类属性改成 4，被 unpickle 的那份仍是 256
（`:123-131` 的注释说明这是为了不让 worker 用"最后一个引擎发布的块长"重新分块）。
旧的 6 元组 payload 走 `:135-145` 的兼容分支：`is_prefill` 由
`isinstance(last_state, list)` 反推、`block_size` 取当前类属性——实测
`(7, 4, 3, 2, [1,2], 42)` 得到 `num_tokens=7`、`block_size=256`、`is_prefill=False`、
`token_ids=[]`、`last_token=42`；把最后一项换成列表就得到 `is_prefill=True` 与完整 token_ids。

`seq_id` 来自进程级 `count()`（`:48`），实测两个实例是 0 和 1，没有任何重置入口；
序列之间也没有 `__eq__`，`Sequence([1]) == Sequence([1])` 是 False（对象身份比较）。

**口径。** 纯对象级实测，不经过调度器/引擎，`block_size` 用类方法直接改再改回；
pickle 用 `pickle.dumps`/`loads` 在同进程往返。`num_cached_tokens`/`num_scheduled_tokens`
的赋值来自探针手写，不代表调度器行为。

**这条口径抓不到什么。** (1) 没经过 `Scheduler`，`block_table` 真实增长、preempt 回退没量；
(2) pickle 只做同进程往返，TP worker 跨进程的真实载荷大小与共享内存行为没测；
(3) 没覆盖 prefix cache 里 `compute_hash` 消费 `block(i)` 的那条链；
(4) 没测 `counter` 在长进程里的溢出或与多引擎并存的冲突；
(5) 没测 `status` 的 WAITING→RUNNING→FINISHED 转换（属调度器侧）；
(6) 没测 `finish_reason` 的三种取值与 `max_tokens`/stop 的对应关系。

### 7.163 采样过滤器是一条有序流水线：top-k 按索引补齐并列，top-p 的并列交给排序，贪心短路只让 top-k/top-p 失效

§7.148 量的是"同样的请求会不会得到同样的 token"，它按端到端序列数开关的有效性；这一节量的是
开关本身：把 `_apply_top_k`、`_apply_top_p`、`_apply_repetition_penalty` 直接拿出来喂合成 logits，
再用 `Sampler.forward` 走完整条流水线，看每一步到底改了哪些 id。结论是这四件事都不是"一个阈值
截断"那么简单：并列怎么处理、边界 token 留不留、哪个开关在贪心行上根本不执行、以及一行概率
算不出来时落到哪个集合。

**静态面：七个阶段，顺序不可交换。** `Sampler.forward`（`mini_vllm/layers/sampler.py:109-207`）
从头到尾只有一条路径：`logits.float()`（`:123`）→ `_apply_repetition_penalty`（`:124-125`）→
`ban_ids` 的 `index_put` 置 `-inf`（`:134-143`）→ `greedy = temperatures <= 1e-5` 的整批短路
（`:144-146`，`greedy.all()` 时直接 `return logits.argmax`）→ 除温度（`:148`）→ `_apply_top_k`
（`:149-150`）→ `_apply_top_p`（`:151-152`）→ `softmax`（`:153`）→ 抽签（`:203-206`）→
逐行 `torch.where(greedy, logits.argmax, samples)`（`:207`）。三处注释直接把设计意图写在代码里：
top-k 的掩码要"按值切、再按索引补并列"（`:21-27`），top-p 要"保留核内起点加边界 token"
（`:73`），采样种子要"一行一个生成器"（`:85-92`）。

**第一件事实：top-k 保留恰好 k 个，并列时按索引升序补齐。** 全并列（40 维全零 logits）时
k=1/3/7 分别只剩 `0`、`0 1 2`、`0..6`；把最大值同时放在 5 和 7 号上，k=1 只留 5、k=2 留 5 和 7。
也就是说 `top_k=1` 在任何并列下都退化成"最小索引的最大值"，与温度 0 的 argmax 同源。

| 输入 | k | 保留的 id |
| --- | --- | --- |
| 全并列 40 维 | 1 | 0 |
| 全并列 40 维 | 3 | 0, 1, 2 |
| 全并列 40 维 | 7 | 0 到 6 |
| 最大值并列在 5 与 7 | 1 | 5 |
| 最大值并列在 5 与 7 | 2 | 5, 7 |

**第二件事实：这个保留集合与同批的其它行无关。** 这是 `:23-27` 那段注释声称修掉的 bug——
`torch.topk` 的并列顺序依赖被请求的 k，于是同一行会跟着批内 `max_k` 变。实测把 200 条"取整
制造并列"的随机行各跑两次：单独一行按自己的 k 过滤，与同一行夹在另一行（k 取 1 到 59 之间随机）
里过滤，逐位比较掩码，**0 / 200 行不同**。同批里 `top_k` 为 0 或 -1 的行也不受邻居影响：
三行批 `[3, 0, -1]` 中后两行保留全部 100 个 id，且与输入逐位相同（`:14-16` 的提前返回与
`:33` 的 `& active` 各管一半）。

**第三件事实：top-p 保留的不是"刚好 p 的质量"，而是恰好 `floor(p*V)+1` 个 token。**
全并列的 100 维行上，p 取 0.001 / 0.1 / 0.5 / 0.9 / 0.999 / 1.0 时保留 1 / 11 / 51 / 91 / 100 / 100
个 id。`:74` 的判据是 `(cumsum - probs) > top_p`，即"这个 token 之前已经攒够 p 就丢"，所以
第 `floor(p*V)` 个 token 自己的起点还没超过 p，它被留下；`1.0` 走 `:69-70` 的整批提前返回。
代价是核内实际质量比 p 多一个 token 的量级：

| p | 保留 token 数（V=100 全并列） | 被丢掉的原分布质量 | 1-p |
| --- | --- | --- | --- |
| 0.1 | 11 | 0.89 | 0.9 |
| 0.5 | 51 | 0.49 | 0.5 |
| 0.9 | 91 | 0.09 | 0.1 |

**第四件事实：top-p 的并列由 `torch.sort` 决定，不按索引。** 与 top-k 相反，`:71` 先整行排序，
`:76-77` 再用 `scatter_` 还原，并列 token 的相对次序完全由排序实现给出。同一个"全并列"输入：

| V | p | 保留 token 数 | 保留的 id |
| --- | --- | --- | --- |
| 8 | 0.25 | 3 | 0, 1, 2 |
| 16 | 0.5 | 9 | 0 到 8 |
| 20 | 0.5 | 11 | 0, 10 到 19 |
| 100 | 0.1 | 11 | 62, 65 到 74 |
| 100 | 0.5 | 51 | 12, 50 到 99 |

数量始终是 `floor(p*V)+1`，但**是哪些 id 不服从索引顺序**：V=20 时留下的是 0 加末尾十个，
V=100 时留下的是 62 加末尾十个。同一输入重复调用结果一致（排序是确定性的），所以这不是
随机性，是"实现定义的次序"。对全并列的行（初始化权重、退化 logits 都会出现）来说，
top-p 切开的是哪一块不能从文档推出来；而 top-k 切开的是哪一块可以从注释推出来，还能实测。

**第五件事实：贪心短路让 top-k 与 top-p 完全不执行，但 ban 与惩罚照旧生效。**
`greedy.all()` 为真时 `:146` 直接返回，`:148-152` 三行根本没跑。实测温度 0 下把 top_k 换成
1 / 2 / 5 或把 top_p 换成 0.01 / 0.5，输出与不设这两个参数时逐位相同，且等于原始 logits 的
argmax。但 `:124-125` 的惩罚与 `:134-143` 的 ban 在短路之前，所以它们能改贪心的选择：

| 干预（温度 0） | 输出 id | 说明 |
| --- | --- | --- |
| 无 | 4 | logits 上 4 号 2.0、9 号 1.5 |
| `repetition_penalty=2.0` 作用于 4 号 | 9 | 正值被除，2.0 变 1.0，让位给 1.5 |
| `repetition_penalty=10.0` 作用于 4 号 | 9 | 更彻底 |
| ban 4 号 | 9 | 等价于把 4 号置 `-inf` 后再 argmax（实测逐位等于手工置 `-inf` 的 argmax） |
| `repetition_penalty=0.5` 作用于 4 号 | 4 | logits 上 4 号 0.4、9 号 0.45，除 0.5 后 0.8 反超 |

最后一行是 `:42-48` docstring 强调的"`penalty < 1` 是奖励"：判空必须是 `|p - 1| <= 1e-5`
（`:51`），实测 `p = 1 + 1e-7` 时输出与不传惩罚逐位相同。

**第六件事实：一行概率算不出来时，落到"有限 logits 的支撑集"，而溢出的那个 token 反而被排除。**
`:154-198` 处理的是"合法参数也能造出的全行非有限"：`repetition_penalty=1e-40` 作用在正 logit 上
得到 `inf`（`:64` 的除法），`softmax` 见 `inf - inf` 返回整行 NaN。此时 `:175` 取
`torch.isfinite(scaled)` 当支撑集——`inf` 不是有限值，**被惩罚的那个 token 因此从支撑集里消失**。
实测 40 维行、3 号 logit 1.0 且 3 号被惩罚、`top_k=7`：2000 个 seed 抽出的 id 只有 0 到 6 里的
6 个，3 号出现 **0 次**，六者计数 312 到 364，最大最小差 52。换句话说 one-token 的溢出让它
自己不可抽，而不是让它主导整行。

`ban` 覆盖整个词表时支撑集为空，`:186-195` 退回"未被 ban 的 id 上的均匀分布"，而 ban 覆盖全部时
`allowed_count` 为 0，才允许用整个词表：实测 40 维行全 ban、2000 个 seed 抽到 40 个不同 id，
最小计数 35，是均匀而非集中。

**口径**：(1) 全部是 CPU fp32 张量上的直接函数调用与 `Sampler.forward` 调用，不经过 HTTP 层，
`SamplingParams` 的边界值（§7.147 的 46 个字段）不在本节范围内；(2) "保留"的判据是
`> -1e30`，因为三条掩码都写 `-inf`（`:33`、`:75`、`:135-143`），没有别的哨兵值；(3) "全并列"
指整行 logits 相同，是一个真实权重下看不到的退化分布，用它把并列行为单独隔离出来；
(4) 200 次批独立性的行是 `randn` 乘 3 再 `round` 制造的整数 logits，不是连续分布；
(5) 退化行的 2000 次抽样数的是分布形状与支撑集，不是逐位可复现性，seed 语义归 §7.148；
(6) `floor(p*V)+1` 是"全并列"这一特例下的闭式，一般分布下保留数由累积质量决定，不能套用。

**这条口径抓不到什么**：(1) 全程在 CPU 上跑，`maybe_compile`（`mini_vllm/platform.py:124-137`）
在 CPU 上不编译，所以 `_seeded_multinomial` 的 `@torch.compiler.disable`（`sampler.py:81`）与
"静态分支不断图"这两个理由都没有被验证，只被引用；(2) 没有跑通引擎，`Scheduler` 的 min_tokens
ban（`ban_ids` 的实际来源）与 `prepare_seeds` 的步混合只按代码引用，未在本节测量；
(3) top-p 的并列次序只在 5 个 (V, p) 组合上测过，能证明"不按索引"，**不能**给出
"`torch.sort` 在什么规模上换成哪种算法"的一般规则；(4) 退化行只用了 `repetition_penalty=1e-40`
这一种构造，其它能造出 `inf`/NaN 的路径（例如 `temperature` 的 subnormal 输入）没有扫；
(5) 没有测 `float16`/`bfloat16` logits，而 `:123` 的 `.float()` 对这两种 dtype 不是恒等变换；
(6) `_seeded_multinomial` 里逐行建生成器的开销没有量，本节只说它对结果的影响，不说它的成本。

### 7.164 Config 在构造期悄悄改两个值、拒掉 14 类输入，dtype 的两条来源共用四项白名单，token id 上界会被分词器收窄

前面几节量的都是"跑起来之后"的行为，这一节量"还没跑之前"：`mini_vllm/config.py` 的
`Config.__post_init__`（`:45-108`）是一个会**改写输入**的构造函数，而 `token_id_upper_bound`
（`:163-189`）是请求入口上的一道收窄。两件事都没有单独的文档页，行为只能从代码和实测里读出来。

**静态面：先改写，再校验，最后解析 dtype。** `__post_init__` 的顺序是：目录存在性（`:46-47`）→
三个范围检查（`:48-50`、`:59-63`）→ `max_num_batched_tokens` 抬到块长（`:69-73`）→
`resolve_device` 与 `AutoConfig`（`:75-76`）→ `max_model_len` 取 `min(请求值, max_position_embeddings)`
（`:78-83`）→ `max_model_len`/`max_num_seqs`/`num_kvcache_blocks` 三个检查（`:88-110`）→
`min_blocks` 复查（`:111-118`）→ `_resolve_dtype`（`:120`）→ `served_model_name` 取目录名
（`:121-122`）。要点是**改写发生在校验之前**，所以错误消息里报的是改写后的值。

**第一件事实：两个字段会被静默改写，方向都是单向的。** 实测（tiny 检查点，
`max_position_embeddings` 是 256）：

| 传入 | 构造后的值 | 说明 |
| --- | --- | --- |
| `max_num_batched_tokens=4, kvcache_block_size=256` | 256 | 被抬到块长，不报错 |
| `max_num_batched_tokens=4, kvcache_block_size=1` | 4 | 不小于块长时原样保留 |
| `max_model_len=100` | 100 | 小于上限时原样保留 |
| `max_model_len=100000` | 256 | 被压到 `max_position_embeddings`，不报错 |
| 不传 `max_model_len` | 256 | 默认就是上限 |
| 不传 `max_num_batched_tokens` | 16384 | 默认值远大于块长，不被改写 |

也就是说 CLI 上把 `max_model_len` 写到十万，得到的是 256，**没有任何输出提示它被压过**；
把 `max_num_batched_tokens` 写到比块长还小，得到的是块长。两个方向的改写都不写日志。

**第二件事实：14 类输入一律 `ValueError`，消息里带字段名。** 逐条构造：

| 输入 | 消息主干 |
| --- | --- |
| 模型路径不是目录 | `model must be a local directory, got: ...` |
| `kvcache_block_size=0` | `kvcache_block_size must be positive` |
| `tensor_parallel_size` 取 0 或 9 | `tensor_parallel_size must be in [1, 8]` |
| `gpu_memory_utilization` 取 0 | `gpu_memory_utilization must be in (0, 1], got 0.0` |
| 同上取 1.5 | 同上，`got 1.5` |
| 同上取 NaN | 同上，`got nan`（同一个比较顺手挡住 NaN） |
| `max_model_len=0` | `max_model_len must be positive, got 0` |
| `max_model_len=-5` | 同上，`got -5` |
| `max_num_seqs=0` | `max_num_seqs must be positive, got 0` |
| `num_kvcache_blocks=-2` | `num_kvcache_blocks must be -1 or >= 0, got -2` |
| 块长 64 且 `num_kvcache_blocks=1` | `cannot hold a single sequence of max_model_len=256 tokens at kvcache_block_size=64 (needs at least 4 blocks)` |
| `dtype="int8"` | `unsupported dtype: 'int8'` |
| `dtype="bogus"` | `unsupported dtype: 'bogus'` |
| `dtype=torch.int8` | `unsupported dtype from dtype: torch.int8 (mini-vllm can only run ...)` |

`num_kvcache_blocks` 的 0 与 -1 都不进 `min_blocks` 复查（`:111` 的条件是 `0 < n < min_blocks`），
实测块长 64、`max_model_len` 256（`min_blocks` 为 4）时 0、-1、4、5 四个取值全部构造成功，
只有 1 被拒。这与 `:96-98` 的注释一致：0 是"按 `max_model_len` 精确开池"，-1 是"按可用内存开池"。

**第三件事实：dtype 的三条来源共用一张四项白名单，但挡在哪一层不一样。** `_resolve_dtype`
（`:127-160`）先按来源取 dtype（字符串走 `_STR_DTYPE_TO_TORCH` 五点表 `:11-17`，`torch.dtype`
原样，`"auto"` 走检查点 `_checkpoint_dtype` `:158-160`），再用 `_RUNTIME_DTYPES`
（`:27`）复查。实测 9 个取值全部被接受：6 个字符串拼写（`auto`/`float16`/`half`/`bfloat16`/`float`/`float32`）
与 3 个 `torch.dtype` 直传（`float64`/`float32`/`float16`）——注意 **`float64` 在白名单里**，
所以 `Config` 会放行一个 fp64 引擎配置，`:27` 的注释只说"必须是浮点"，没说"必须是推理常用的三种"。
字符串 `"int8"` 在拼写表就被挡下，`torch.int8` 才走到白名单消息，所以同一种意图有两条不同文案。

检查点声明的那条来源同样过白名单，且消息里点名路径：

| `config.json` 的 `dtype` | `dtype="auto"` 的结果 |
| --- | --- |
| `"float16"` | 接受，解析成 `torch.float16` |
| `"int8"` | `ValueError: unsupported dtype from checkpoint '<路径>': torch.int8` |
| `"float8_e4m3fn"` | `ValueError: ... torch.float8_e4m3fn` |
| 缺失 | 接受，回落 `torch.float32` |

**第四件事实：`token_id_upper_bound` 把上界收到分词器长度，收窄后引擎的报错会跟着变。**
`:163-189` 的逻辑是"取 `vocab_size` 与 `len(tokenizer)` 的较小者"，且分词器不可丈量时保留原上界。
纯函数层的六种输入：

| `vocab_size` | 分词器 | 返回 |
| --- | --- | --- |
| 128 | `None` | 128 |
| 128 | `len` 返回 100 | 100 |
| 128 | `len` 返回 128 | 128 |
| 128 | `len` 返回 200 | 128 |
| 128 | `len` 返回 0 | 128（0 不算收窄） |
| 128 | `len` 抛 `TypeError` | 128 |

引擎侧（`llm_engine.py:99` 调用、`:100-104` 报错）用同一个 tiny 模型实测：真实分词器长度 128 时
`[0, 1, 127]` 被接受、`[0, 1, 128]` 报 `prompt token id 128 is outside the model vocabulary [0, 128)`、
`[-1, 5]` 报同样的句式（取 `low` 而不是 `high`）。把引擎的分词器换成一个 `len` 返回 100 的桩之后，
`[0, 99]` 仍被接受，`[0, 100]` 报 `... [0, 100)`，`[0, 127]` 也报 `... [0, 100)`——**同一条请求在
收窄前后一个是合法、一个被拒**，这正是 `:92-95` 注释里说的"表能表示、分词器叫不出名字"的那段 id。
把分词器换成 `len` 抛 `TypeError` 的桩，`[0, 127]` 又变回合法，与纯函数层第 6 行一致。

另外两个默认值实测：`served_model_name` 不传时取检查点目录名（tiny 下是 `tiny`），`device="auto"`
在无 CUDA 的机器上解析成 `cpu`。

**口径**：(1) 检查点是 tiny（`max_position_embeddings` 256、`vocab_size` 128），所以
"表比分词器宽 267 个 id"这个 Qwen3-0.6B 的真实缺口是用 `len` 返回 100 的桩模拟的，不是真模型；
(2) 14 条拒绝是手工枚举的代表值，不是模糊测试，同一字段的其它坏值（例如超大的
`max_num_batched_tokens`、非整数的 `tensor_parallel_size`）没有逐个扫；(3) 全部在 CPU 上构造，
`gpu_memory_utilization` 只被校验、在 CPU 上被忽略，所以"这个值会影响显存预算"是静态结论；
(4) 引擎侧是直接替换 `engine.tokenizer` 属性，没有走 HTTP 层，`api_server.py:81-86` 那条
"取不到分词器就退回表上界"的分支只做了静态阅读；(5) `float64` 只验证到 `Config` 接受，
没有真的用 fp64 跑一次前向；(6) `num_kvcache_blocks` 取 0 之后池子如何精确按 `max_model_len`
开出来没有量，本节只证明它不被 `min_blocks` 拒绝。

**这条口径抓不到什么**：(1) 没有测 `Config` 与 `ModelRunner` 的衔接：被抬到块长的
`max_num_batched_tokens` 在分块预填里到底如何切分，属 §7.156 的范围，本节只看到字段值变了；
(2) 没有测 GPU 路径，`resolve_device` 的 `"auto"`→`cuda` 分支只在有卡的机器上才走到；
(3) 没有验证"改写不写日志"这件事在 CLI 层是否还有别处提示，`server/cli.py` 的输出没有逐行核对；
(4) 分词器收窄只用了两种桩（`len` 返回 100、`len` 抛 `TypeError`），`len` 返回非整数的
畸形分词器没有构造；(5) 没有测 `sentencepiece`/`tiktoken` 这类"长度语义不同"的分词器，
`len(tokenizer)` 对它们是不是"能叫出名字的 token 数"未验证；(6) 检查点 `dtype` 的读取只测了
`dtype` 字段，`torch_dtype` 那条回落（`:158` 的 `or`）是静态阅读。

### 7.165 `generate()` 的批是"全进或全不进"，而 stop 字符串截断文本却不截断 `token_ids`，`min_tokens` 一旦错过就永久错过

§7.150 量的是增量去分词器怎么吐字，§7.148 量的是同一请求能不能复现同样 token；这一节量的是
`generate()` 这一层：一批 prompt 里有一条不合格时引擎被留在什么状态，以及 stop 命中后
"文本 / token id / finish_reason"三者为什么会对不上。

**静态面：两条回滚路径，一个 `order` 列表。** `LLMEngine.generate`
（`mini_vllm/engine/llm_engine.py:149-256`）先校验 `sampling_params` 与 prompt 数量
（`:159-169`），再逐条 `add_request` 并把 seq 记进 `admitted`（`:174-185`）。只要中途抛任何异常，
`:187-200` 把已入队的 seq 逐条交给 `scheduler.abort` 再原样抛出——注释写得很清楚：留在
`scheduler.waiting` 里的孤儿会被**下一次** `generate()` 步进，而那次调用没有它的 detokenizer，
查表就死，且没人出队，于是之后每次调用都死在同一处。步进循环（`:205-238`）另有一条同样的回滚
（`:239-255`）。结果按 `order`（`:172`、`:256`）返回，不是按完成顺序。

**第一件事实：前一条合法、后一条非法时，引擎回到调用前的状态。** tiny 模型、批
`["w10 w11", [0, 9999]]`：

| 观测点 | 结果 |
| --- | --- |
| 抛出的异常 | `ValueError: prompt token id 9999 is outside the model vocabulary [0, 128)` |
| 失败后的 `scheduler.waiting` / `running` | 0 / 0 |
| 失败后的 `stats()` 与调用前 | 逐键相同（`preemptions` 0、`num_free_kvcache_blocks` 16） |
| `is_finished()` | `True` |
| 紧接着再跑一批 `["w10 w11"]` | 正常返回文本，`max_tokens=6` 得到 6 个 token、`finish_reason` 为 `length` |

也就是说"入队一半才发现坏 id"不会留下孤儿，也不会泄漏 KV 块。`sample_params` 数量不匹配的那条
（`:159-169`）在**任何入队之前**就抛：`number of prompts (2) and sampling_params (1) must match`，
此时队列仍是 0 / 0。

**第二件事实：结果顺序由入参决定，与完成顺序无关。** 同一批 `["w12", "w10"]` 里第 1 条明显更早
结束（`w12` 一个 token 就撞 eos），但返回列表的 `[1]` 与单独跑 `["w10"]` 的 token id 逐位相同，
证明 `order` 映射是生效的，不是"谁先完成谁排前面"。

**第三件事实：eos 是 `stop` 而不是 `length`，且 eos 的 id 留在 `token_ids` 里、不进文本。**
不设 `stop`、`max_tokens=12` 跑 `w10 w11`：

| 字段 | 值 |
| --- | --- |
| `text` | `w6 w80 w26 w115 w67 w58 w105`（7 个词） |
| `token_ids` | `[6, 80, 26, 115, 67, 58, 105, 1]`（8 个，末位 1 是 eos） |
| `finish_reason` | `stop` |

反过来 `max_tokens=2` 时 `finish_reason` 是 `length`，`token_ids` 恰好 2 个（`[6, 80]`），
所以二者用同一个字段区分，`length` 只在长度上限真的截断时出现。

**第四件事实：字符串 stop 截的是文本，不是 token id，而且会留下前一个 token 带的空格。**

| `stop` | `text` | `token_ids` | `finish_reason` |
| --- | --- | --- | --- |
| 无（跑到 eos） | `w6 w80 w26 w115 w67 w58 w105` | 8 个，含 eos | `stop` |
| `["w26"]` | `w6 w80 `（带尾空格） | `[6, 80, 26]`（3 个，含 stop） | `stop` |
| `["w115"]` | `w6 w80 w26 ` | `[6, 80, 26, 115]`（4 个） | `stop` |
| `["w80 w26"]` | `w6 ` | `[6, 80, 26]`（3 个） | `stop` |
| `["w26 w115 w67"]` | `w6 w80 ` | 5 个（含三个 stop token） | `stop` |
| `["w6"]` | 空串 | `[6]`（1 个） | `stop` |

三处可核对的错位：文本里**没有** stop 字符串本身，`token_ids` 里**有**产生它的那些 token；
文本保留了 stop 之前的那个空格（`w6 w80 ` 以空格结尾），因为它属于上一个 token 的 decode 结果；
`["w6"]` 这种"第一个 token 就命中"的情形返回空文本加 1 个 id。对照 `stop_token_ids=[26]`：
文本是 `w6 w80`（**没有**尾空格），id 是 `[6, 80, 26]`——按字符串截和按 id 截在空白上不一样。

**第五件事实：`min_tokens` 只是在计数期间不检查 stop，错过之后就永久错过。**
`stop=["w26"]`、`max_tokens=12`，改 `min_tokens`：

| `min_tokens` | `text` | `token_ids` 个数 | `finish_reason` |
| --- | --- | --- | --- |
| 0 | `w6 w80 ` | 3 | `stop` |
| 1 | `w6 w80 ` | 3 | `stop` |
| 3 | `w6 w80 w26 w115 w67 w58 w105` | 8 | `stop` |
| 5 | 同上 7 个词 | 8 | `stop` |

`min_tokens` 为 3 或 5 时，stop 命中的那一刻（第 3 个 token）还在保护期内，检查被跳过；
之后 `w26` 已经进了已发文本，检测的是**新增**文本里有没有 stop（`detokenizer.py:195-215`），
于是这条 stop 再也不会触发，请求一直跑到 eos。注意 `finish_reason` 仍是 `stop`（eos 的语义），
所以**只看 `finish_reason` 分不出"stop 命中"和"跑完 eos"**，能分辨的是文本是否被截断。

**口径**：(1) 全部在 tiny 模型（`vocab_size` 128、玩具分词器）上跑，`stop` 的匹配是解码文本上的
子串匹配，换分词器后"一个 token 带一个前导空格"的形态会变，第四件事实里的尾空格不能外推；
(2) 只用了贪心（`temperature=0`），采样路径下同一 `stop` 是否命中取决于抽到的 token，
本节不涉及；(3) "引擎回到调用前状态"是用 `stats()` 字典相等与队列长度判定的，没有逐块核对
KV 块的归属；(4) 结果字典的四个键（`text`、`token_ids`、`finish_reason`、`prompt_token_ids`）
取自 `:232-237`，本节没有测 HTTP 层怎么再包一层；(5) `min_tokens` 只扫了 0、1、3、5 四个值，
没测"保护期结束后被禁的 eos 如何补抽"（那属 `ban_ids` 路径）；(6) `use_tqdm=False` 关掉了进度条，
`:203-218` 里那对吞吐 postfix 只写进进度条、不进返回值，本节没有量它。

**这条口径抓不到什么**：(1) 没有构造"步进循环中途抛错"的情形（例如前向里 OOM），`:239-255` 的
第二条回滚只有静态阅读，它比第一条多关了一个进度条；(2) 没有测并发：`abort_request`
（`:109-114`）是给异步引擎用的，本节只走了同步 `generate()`，HTTP/SSE 层的中断时序未验证；
(3) 没有验证孤儿序列在**真实**故障下是否真的会毒化后续调用，本节只证明了正常回滚后队列干净，
"不回滚就会死"是注释的说法；(4) stop 只测了单 token 与三 token 两种长度，跨 token 边界被
分词器改写（例如 `decode` 把 `w1` 与 `2` 合成 `w12`）的情形没有构造；(5) 没有测 `skip_special_tokens`
对 `text` 的影响，本节所有 `token_ids` 都只是原始 id；(6) 没有量尾空格在客户端拼接时的影响，
只说"文本与 id 的截断点不同"，不说哪一种更符合 OpenAI 的语义。

### 7.166 前缀缓存只共享"填满的块"：末块永不命中，7 token 的重复请求第二次只预填 3 个，块长 1 时 8 个 token 只省下 7 个

`mini_vllm/engine/block_manager.py` 的 `can_allocate`（`:141-161`）在开头就把命中上限写死了：
循环是 `for i in range(seq.num_blocks - 1)`（`:150`），紧挨着的注释是 "The last block is never
shared: it may still be partially filled."（`:149`）。末块随时可能被后续 decode 追加 token，
所以它不进共享集合。命中几个块由 `:156` 累加，最终换算成 token 数的地方在 `allocate` 的
`:180`——`seq.num_cached_tokens = num_cached_blocks * self.block_size`，单位是整块。

**第一件事实：命中数上界是"块数减一"，请求长度正好是块长整数倍时最亏。** 直接调用分配器
（16 块池、块长 4、同一串 token 连跑两次，第一次跑完 `hash_blocks` 之后 `deallocate`，模拟
"上一轮请求已经结束"）：

| token 数 | 块数 | 第一次 `num_cached_tokens` | 第二次 `num_cached_tokens` | 第二次命中块数 |
| --- | --- | --- | --- | --- |
| 4 | 1 | 0 | 0 | 0 |
| 5 | 2 | 0 | 4 | 1 |
| 8 | 2 | 0 | 4 | 1 |
| 9 | 3 | 0 | 8 | 2 |
| 12 | 3 | 0 | 8 | 2 |

4 个 token 时 `num_blocks` 是 1，`range(0)` 空转，所以第二个请求一个块也命中不到；8 个 token
正好是两个整块，第二个请求仍然只命中 1 块（4 个 token），因为第 1 块是末块。**"命中整块"不是
"命中尽可能多的整块"，而是"命中除末块以外的整块"。**

**第二件事实：块长 1 时这条上界退化成"少一个 token"。** 块长 1 意味着每个 token 一块，末块
就是最后一个 token，于是理论上 8 个 token 的重复请求应当命中 7 个。引擎 trace 的实测正是如此：

| 配置 | 第一次预填 | 第二次预填 |
| --- | --- | --- |
| 7 token、块长 4、缓存开 | 7 | 3 |
| 8 token、块长 4、缓存开 | 8 | 4 |
| 7 token、块长 4、缓存关 | 7 | 7 |
| 8 token、块长 4、缓存关 | 8 | 8 |
| 8 token、块长 1、缓存开 | 8 | 1 |
| 8 token、块长 1、缓存关 | 8 | 8 |

7 token 的请求第二次只预填 3 个，因为块数是 2（4 加 3），末块是第 1 块，只有第 0 块（4 个
token）可共享。块长 1 那一行把这套算法的最坏比例摊开了：省下 7 个、仍要预填 1 个，省下的
比例随请求长度增长，但"永远省不掉最后一个 token"的缺口不随长度消失。

**第三件事实：命中沿前缀链滚哈希，断在第一个不匹配的块；但"能命中几块"取决于此前跑过哪些
请求。** `:146` 用 `h = -1` 起步，`:152` 把上一步的哈希与当前块内容一起滚进
`compute_hash`（`:62-63`），`:153` 查表，`:154-155` 再做一次 `token_ids` 逐项比较，不相等就
`break`。所以命中数必然是"从第 0 块起连续相同的前缀块数"。真正容易读错的是
`hash_to_block_id` 的生命周期：`:221` 每登记一块就覆盖写表，**这张表是跨请求累积的**，同一串
token 能命中几块取决于此前有没有别的请求把中间那些块填进来。下表三行是在**同一个块池上依次**
跑出来的，后一行看得到前一行的登记：

| 请求（依次执行） | 命中块数 | `num_cached_tokens` |
| --- | --- | --- |
| 先登记 `0..7`，再请求 `0 1 2 3 90 91 92 93` | 1 | 4 |
| 再请求 `0..8`（前 8 个 token 与第一次相同） | 2 | 8 |
| 再请求 `0 1 2 3 90 91 92 93 94`（前 8 个与第二行那次相同） | 2 | 8 |

第三行的 2 块不是"块 1 内容不同却仍然命中"：第二行那次已经把 `(0,1,2,3)` 与
`(90,91,92,93)` 两块登记进了表，第三行只是复用了它们。把这三行当成三个互相独立的用例，就会
得出与静态读法矛盾的结论——这次测量最早的一版正是这么错的。

**第四件事实：关掉开关后命中恒为 0，而且登记那一侧也一起停了。** `can_allocate` 的
`:143-144` 在 `enable_prefix_caching` 为假时直接返回 0（块够）或 -1（块不够），根本不进循环；
`hash_blocks` 的 `:209-210` 同样早退。上表两列 `缓存关` 的行里，第二次预填长度与第一次逐位
相同，直接调用分配器时第二次也是 0 块 0 token。这两处早退是**成对**的：只关一侧会让
`hash_to_block_id` 里留下永远不会被使用的条目。

**第五件事实：`hash_blocks` 只登记"这一次新填满的整块"，部分填充的末块永远进不了表。**
登记区间是 `start = num_cached_tokens // block_size`（`:211`）到
`end = (num_cached_tokens + num_scheduled_tokens) // block_size`（`:212`），两个整数相等时
`:213-214` 直接返回。这解释了第一件事实的另一面：末块的内容在预填结束时还没定，`end` 的整除
把它挡在表外，所以下一个请求即使逐 token 完全相同也共享不到它。

这条机制还有个副作用：直接对刚构造好的 `Sequence` 调 `hash_blocks` 会抛 `IndexError`。
`block_table` 要到 `allocate`（`:163-179`）才被填满，`:164` 甚至断言它进来时是空的；而
`hash_blocks` 在 `:217` 用 `seq.block_table[i]` 取块。实测块长 1、9 个 token 的
`Sequence` 在 `allocate` 之前 `block_table` 长度为 0，`num_blocks` 是 9，`hash_blocks` 在
`:217` 抛 `IndexError: list index out of range`。这就是为什么块长 1 的命中数据只能从引擎
trace 读，而不是像块长 4 那样直接调分配器。

**口径**：(1) 全部是 tiny 模型（`vocab_size` 128、2 层）与 CPU fp32 路径，块长只有 1 与 4
两种，真实门禁用 256；(2) "预填长度"取自 `LLMEngine.trace` 钩子里的 `n_tokens`，不是墙钟
时间，所以本节只说"少预填了多少 token"，不说"快了多少"；(3) 直接调用分配器的两张表是 16 块
池，先 `hash_blocks` 登记再 `deallocate`，模拟"上一轮请求已经结束"的时序，与引擎里"新请求
到达时上一条还在 running"的时序不同；(4) 第三件事实的三行共享一个块池，读法必须按行序；
(5) 没有测驱逐：块池被占满后 `hash_to_block_id` 里"僵尸条目"的表现属 §7.143，本节只测有空闲
块时的命中；(6) "命中"一律指 `seq.num_cached_tokens` 这个计数器，它由分配器写、由调度器读，
本节没有独立复核调度器是否真的跳过了这些 token。

**这条口径抓不到什么**：(1) 没有量前缀缓存带来的实际吞吐变化——少预填 token 不等于少花时间，
注意力与调度两侧的开销都没进本节；(2) 没有测多请求并发下的命中：一条请求还在 running 时
另一条共享前缀的请求能否复用，`used_block_ids` 分支（`:157-158`）只影响 `num_new_blocks` 的
记账，未被实测；(3) 没有测分 chunk 预填（`max_num_batched_tokens` 很小时）跨 chunk 的块能否
命中，`hash_blocks` 的 `start` 依赖 `num_cached_tokens`，跨 chunk 的时序不在本节；(4) 没有
覆盖 `xxhash` 缺失时的 sha1 兜底路径（`_hash`，`:10-29`），仓库里 `xxhash` 是已声明依赖；
(5) 没有验证哈希碰撞的后果，只按"哈希加 `token_ids` 双比较"的静态读法记录（`:153-155`）；
(6) 没有测 `enable_prefix_caching` 对显存/内存占用的影响，命中率上去了但块表与哈希表本身也
占资源，本节只谈命中与预填长度。

### 7.167 `skip_special_tokens` 只改文本不改 token：默认 True 把 `<eos>` 从正文里抹掉，改成 False 后同一串 id 的正文多出 6 个字符，还能让文本 stop 字符串第一次生效

`SamplingParams.skip_special_tokens` 的默认值是 `True`（`mini_vllm/sampling_params.py:104`），它只被
传进 `IncrementalDetokenizer.__init__`（`mini_vllm/engine/llm_engine.py:180-185`，转手处
`:183`），存成 `self.skip_special_tokens`（`mini_vllm/utils/detokenizer.py:36`），唯一的消费点是
`decode` 里那一行 `self.tokenizer.decode(token_ids, skip_special_tokens=self.skip_special_tokens)`
（`:71-72`）。换句话说这个开关**只在"token id 变成字符串"这一步起作用**，不进调度器、不进采样器、
也不改 `token_ids`。本节把这半句话逐一称重。

**第一件事实：tiny 分词器有三个特殊 id，`skip_special_tokens=True` 时三个都解成空串，
`False` 时解成各自的书面形式，而且加不加前导空格取决于位置。** `all_special_ids` 是 `[1, 2, 0]`，
分别对应 `<eos>`、`<unk>`、`<pad>`（词表 128）。同一个 id 单独解码与放在序列里解码并不一样：

| 输入 id | `skip_special_tokens=True` | `skip_special_tokens=False` |
| --- | --- | --- |
| `[1]` | 空串 | `<eos>` |
| `[6, 80, 1]` | `w6 w80` | `w6 w80 <eos>` |
| `[6, 1, 80]` | `w6 w80` | `w6 <eos> w80` |
| `[1, 6, 80]` | `w6 w80` | `<eos> w6 w80` |
| `[6, 80, 0]` | `w6 w80` | `w6 w80 <pad>` |
| `[6, 80, 2]` | `w6 w80` | `w6 w80 <unk>` |

特殊 token 在序列中间时前面会补一个空格（`w6 <eos> w80`），在开头时没有（`<eos> w6 w80`）。
所以"打开这个开关等于把 6 个字符删掉"并不准确：删掉的字符数取决于特殊 token 落在哪一格。

**第二件事实：引擎里 eos 结束的请求，开关只改文本，`token_ids` 与 `finish_reason` 逐位相同。**
prompt 是 `w10 w11`，贪心生成到 eos：

| `skip_special_tokens` | 正文 | `token_ids` | `finish_reason` |
| --- | --- | --- | --- |
| `True`（默认） | `w6 w80 w26 w115 w67 w58 w105` | `[6, 80, 26, 115, 67, 58, 105, 1]` | `stop` |
| `False` | `w6 w80 w26 w115 w67 w58 w105 <eos>` | `[6, 80, 26, 115, 67, 58, 105, 1]` | `stop` |

eos 的 id 本来就在 `token_ids` 末位（§7.165 已记），默认视图里它不进正文纯粹是这里过滤掉的。
换成 `False` 后正文比默认长 6 个字符，`token_ids` 一个都没动。

**第三件事实：把特殊 id 塞进流中间，增量路径与整段解码仍然逐字相同，开关不影响增量机制。**
直接驱动 `IncrementalDetokenizer`，每个前缀步调一次 `update`、最后 `finalize`，把增量拼起来与
`decode(全序列)` 比较，四个用例乘两个开关全部相等：

| 注入的 id 流 | `skip_special_tokens=True` 的正文 | `skip_special_tokens=False` 的正文 |
| --- | --- | --- |
| `[6, 80, 1, 26, 115]` | `w6 w80 w26 w115` | `w6 w80 <eos> w26 w115` |
| `[0, 6, 80, 26]` | `w6 w80 w26` | `<pad> w6 w80 w26` |
| `[6, 2, 80, 26]` | `w6 w80 w26` | `w6 <unk> w80 w26` |
| `[6, 80, 26, 1]` | `w6 w80 w26` | `w6 w80 w26 <eos>` |

8 个组合的"增量拼接"与"整段解码"全部逐字相等，`_decode_pending` 的整段回退
（`:139-159`，返回 `None` 的那条路）一次也没触发，`_committed` 最终都等于序列长度。也就是说
特殊 token 没有让"上下文窗口前缀稳定"这条假设失效：窗口里带上特殊 token 时，`context_text`
与 `window_text` 两侧都带着同样的特殊串，`:154-158` 的两个比较照常成立。

**第四件事实：如果特殊 id 同时被配成 `stop_token_ids`，开关在正文上完全不可见；`length` 结束时
又可见。** `finalize` 的裁剪分支（`:235-241`）在 `reason` 为 `stop` 时把 `token_ids[:-1]` 重新
解码（`:242`）再截断，于是 eos 被这一步提前去掉：

| 配置 | `skip_special_tokens=True` | `skip_special_tokens=False` |
| --- | --- | --- |
| `stop_token_ids=[1]`，`reason=stop`，id 流 `[6, 80, 26, 1]` | `w6 w80 w26` | `w6 w80 w26` |
| `stop_token_ids=[1]`，`reason=length`，同一 id 流 | `w6 w80 w26` | `w6 w80 w26 <eos>` |

第二行是 `:235-241` 的注释明说的那条边界：长度上限先于 stop id 生效，所以 `length` 里的末位 id
是普通内容，裁剪分支不启动，特殊 token 的文本就留了下来。两行合起来说明：**开关的效果会被
"这个特殊 token 是否也是停止标记"盖住**，只看默认配置读不出这层。

**第五件事实：开关能决定一个文本 stop 字符串有没有机会出现。** 把 `<eos>` 本身写成 stop 字符串，
同一串 id 得到两种截然不同的结果：

| 配置 | 提前停止 | 正文 |
| --- | --- | --- |
| `stop=['<eos>']`，`skip_special_tokens=True` | 否 | `w6 w80` |
| `stop=['<eos>']`，`skip_special_tokens=False` | 是 | `w6 w80 ` |

开的时候正文里根本没有 `<eos>` 这 5 个字符，`_first_stop`（`:121-123`）无处可匹配；关的时候
匹配发生在特殊串的首字符上，正文被截到 `<eos>` 之前，于是**多出一个尾随空格**（`w6 w80 ` 对
`w6 w80`）。引擎路径同样：`stop=['<eos>']` 时 `skip_special_tokens=True` 的正文是
`w6 w80 w26 w115 w67 w58 w105`，`False` 的正文是同一串加一个尾随空格；两次的 `token_ids` 都是
`[6, 80, 26, 115, 67, 58, 105, 1]`、`finish_reason` 都是 `stop`，从这两个字段完全分不出差异。

**第六件事实：配了 stop 字符串时，特殊 token 的字符会被"保留窗口"切成两半发给客户端。**
`_holdback = max(len(s) for s in stop) - 1`（`:60`），`_safe_prefix` 按它从可发前缀里扣
（`:135-136`）。于是 `<eos>` 不会在一个增量里出现完整：

| stop | `skip_special_tokens` | 四个前缀步的增量 |
| --- | --- | --- |
| `['w115']` | `True` | `'', 'w6 ', '', 'w80 '` |
| `['w115']` | `False` | `'', 'w6 ', 'w80 <e', 'os> '` |
| `['w26w115']` | `True` | `'', '', '', 'w6 w'` |
| `['w26w115']` | `False` | `'', '', 'w6 w80', ' <eo'` |

id 流是 `[6, 80, 1, 26]` 的前缀。第四行把 `<eos>` 切成了 `' <eo'`，第三行连 `w80` 都还没发出去；
holdback 越长，客户端越晚看到特殊串，而且看到的第一段永远是半截。这不是缺陷，是"绝不提前
吐出 stop 字符串"的代价，但它意味着**流式客户端在 `skip_special_tokens=False` 时会看到
`<eo` 这样的半截标记**，拼起来才完整。

**口径**：(1) tiny 分词器只有 3 个特殊 id（`[1, 2, 0]`），词表 128，真实模型的 chat 模板标记、
added tokens 都不在这个集合里，本节结论只按这 3 个 id 记录；(2) 第一、三、四、五、六件事实是
直接构造 `IncrementalDetokenizer`、手工按前缀步喂 id 得到的，模拟的是引擎每步 `update`
（`mini_vllm/engine/llm_engine.py:221-223`）与收尾 `finalize`（`:229-231`）的调用序，不是真跑
引擎；(3) 第二、五件事实的引擎行是真跑 `LLMEngine.generate`，temperature 为 0、`max_tokens=20`、
块长 4；(4) "正文"一律指 `detokenizer.emitted`，也就是结果字典的 `text` 字段（`:233`）；
(5) 特殊 id 出现在流中间在真模型上不可达（eos 一到就结束请求），第三、四、六件事实的中间位置
是手工注入的；(6) 本节不判断默认值该不该是 `True`，只记录两种取值的可观测差异。

**这条口径抓不到什么**：(1) 没有覆盖带大量 added tokens 的分词器，`all_special_ids` 变长后
"删掉几个字符"的算术完全不同；(2) 没有覆盖 `async_engine` 那条流式路径
（`mini_vllm/engine/async_engine.py:356-359`），那里的 `skip_special_tokens` 来自同一字段但
增量下发时机不同；(3) 没有测 `ignore_eos=True`：真让模型越过 eos 继续生成才能验证"特殊 id 在
流中间"的端到端行为，本节只有手工注入；(4) 没有改动
`clean_up_tokenization_spaces` 之类的分词器选项，跨 token 改写的路径未触发；(5) 没有量开关的
性能开销，`decode` 内部是否真的扫 `all_special_ids` 由分词器实现决定，本节只测输出；(6) 没有
测 HTTP 层：`skip_special_tokens` 在请求 schema 里是否可传、CLI 上有没有入口分别归 §7.147 与
§7.149，本节只从 `SamplingParams` 往下测。

### 7.168 调度器统计的 6 个数：计数口径是队列长度不是块占用，`kv_cache_usage` 是自由表的四位小数，抢占只留下一个只增不减的计数器

`Scheduler.stats()`（`mini_vllm/engine/scheduler.py:50-58`）返回 6 个键，顺序固定：
`waiting`、`running`、`num_kvcache_blocks`、`num_free_kvcache_blocks`、`kv_cache_usage`、
`preemptions`。前两个是队列长度（`:52-53`），中间三个取自块管理器（`:54-56`），最后一个是
`:57` 的计数器。本节逐个称重，重点在三处容易读错的地方：`waiting` 不代表"还没占块"、
`kv_cache_usage` 只描述自由表、被抢占的请求会带着已经生成的 token 重预填。

**第一件事实：6 个键的类型固定，空载值由配置直接决定。** 5 个 int 加 1 个 float，
`num_kvcache_blocks` 就是 `Config.num_kvcache_blocks`（`mini_vllm/config.py:46`）原样透传
（`:54`），不是按显存重新算的：直传 96、块长 4 时统计里就是 96。空载快照：

| 键 | 值 | 类型 |
| --- | --- | --- |
| `waiting` | 0 | int |
| `running` | 0 | int |
| `num_kvcache_blocks` | 96 | int |
| `num_free_kvcache_blocks` | 96 | int |
| `kv_cache_usage` | 0.0 | float |
| `preemptions` | 0 | int |

**第二件事实：`waiting` 是队列长度，不是"还没分配块"。** 请求刚进队时块表为空、用量为 0；
分块预填的第一步之后它**仍然在 `waiting` 里**（预填没完成不进 `running`，`:98-101`），可块已经
分出去了：

| 时刻 | `waiting` | `running` | `num_free_kvcache_blocks` | `kv_cache_usage` | 该请求块表长度 |
| --- | --- | --- | --- | --- | --- |
| 刚 `add_request` | 1 | 0 | 96 | 0.0 | 0 |
| 分块预填第 1 步（4 token）后 | 1 | 0 | 94 | 0.0208 | 2 |
| 预填完成的那一步后 | 0 | 1 | 94 | 0.0208 | 2 |

中间一行是本节最容易被读错的状态：`waiting` 是 1、`running` 是 0，看起来"什么都没跑"，
实际上 2 个块已经被占、用量已经非零。`waiting + running` 恒等于请求数，与块占用没有关系。

**第三件事实：`kv_cache_usage` 是 `1 - 自由块数 / 总块数`，在 `:56` 用 `round(..., 4)` 截到
四位小数，舍入是"到偶数"。** 96 块、块长 4 的池子，手工占掉若干块后的报告值：

| 已占块 | 自由块 | 精确比例 | 报告值 |
| --- | --- | --- | --- |
| 1 | 95 | 96 分之 1 | 0.0104 |
| 2 | 94 | 96 分之 2 | 0.0208 |
| 3 | 93 | 96 分之 3 | 0.0312 |
| 5 | 91 | 96 分之 5 | 0.0521 |
| 95 | 1 | 96 分之 95 | 0.9896 |
| 96 | 0 | 1 | 1.0 |

第三行值得单独看：`96 分之 3` 精确等于 0.03125，四位小数下既是 0.0312 也是 0.0313，`round`
选了偶数那一侧，报告 0.0312。也就是说这个字段**不是"读数的近似"，而是一个舍入后的显示值**，
想用两位有效数字做阈值判断的看板会看到 `0.0312` 而不是 `0.0313`。

**第四件事实：块池不够时抢占发生在 decode 通路，统计里只留下 `preemptions` 加一与两个队列
一进一出。** 4 块池（`max_model_len=16`、块长 4，正好是 `mini_vllm/config.py:111-118` 允许的
最小值）、两条 8 token 的请求、`max_tokens=6`：

| 步 | 步 token 数 | `waiting` | `running` | 自由块 | `kv_cache_usage` | `preemptions` |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 16 | 0 | 2 | 0 | 1.0 | 0 |
| 2 | -1 | 1 | 1 | 1 | 0.75 | 1 |
| 6 | -1 | 1 | 0 | 4 | 0.0 | 1 |
| 7 | 9 | 0 | 1 | 1 | 0.75 | 1 |
| 11 | -1 | 0 | 0 | 4 | 0.0 | 1 |

第 1 步两条请求都预填完，池子刚好占满（用量 1.0）。第 2 步 decode 要给队尾那条开新块，
`can_append` 为假，`preempt`（`:166-171`）把它退回 `waiting` 队首并释放块，于是
`waiting` 从 0 变 1、`running` 从 2 变 1、自由块从 0 变 1、`preemptions` 从 0 变 1。
步 token 数沿用 `:128-129` 的符号约定：正数是预填 token 数，`-1` 表示这一步是纯 decode 步
（负数的绝对值是解码条数）。

**第五件事实：被抢占的请求带着已经生成的 token 一起重预填，进度不丢、工作要重做。**
上表那条被抢占的请求在退回时 `num_cached_tokens` 归零、块表清空（`deallocate`，
`mini_vllm/engine/block_manager.py:182-189`），但 `num_tokens` 保留 9（8 个 prompt token 加
抢占前已经吐出的 1 个）。重新被接纳时预填的正是这 9 个 token，所以第 7 行的步 token 数是 9
而不是 8：

| 观察点 | 被抢占请求的状态 |
| --- | --- |
| 抢占瞬间 | `num_tokens` 9、`num_cached_tokens` 0、块表 0、`completion_token_ids` `[36]` |
| 重新预填后 | `num_cached_tokens` 9、块表 3、`completion_token_ids` `[36, 78]` |
| 最终完成 | `completion_token_ids` `[36, 78, 12, 25, 78, 12]` |

另一条没被抢占的请求最终也是 `[36, 78, 12, 25, 78, 12]`，逐位相同。抢占有代价（多一步、
多算一个 token），但对最终 token 序列没有影响，`preemptions` 停在 1 不再增长——计数器数的是
"发生过几次抢占"，不是"被抢占过的请求数"。

**第六件事实：请求跑完统计回到空载，但块池里还留着可复用的缓存，这 6 个数一个也看不出来。**
两条请求全部结束后 `waiting` 0、`running` 0、自由块 96、`kv_cache_usage` 0.0，与启动时逐键
相同；同一时刻前缀缓存的索引里还有 2 条记录，2 个块的 `hash` 不是 -1、`ref_count` 是 0。
把 `enable_prefix_caching` 关掉再跑同一条请求，这两个数都变成 0。也就是说
`kv_cache_usage` 报 0.0 只说明"自由表是满的"，不说明"没有缓存可复用"——这两件事在
§7.143 的"僵尸条目"里已经出现过一次，这里是它在统计字段上的直接后果。

**口径**：(1) 全部是 tiny 模型与 CPU 路径，`num_kvcache_blocks` 一律直传（96 或 4），不经过
按显存预算的自动计算；(2) "块表长度"读的是 `len(seq.block_table)`，与
`num_free_kvcache_blocks` 相减就应当等于已占块数，本节只抽查了第一件事实那一行；(3) 第三件
事实的舍入表是直接对 `BlockManager` 调 `_allocate_block`（`mini_vllm/engine/block_manager.py:114-119`）、
再读 `Scheduler.stats()` 得到的，不经过调度器；(4) 第四、五件事实是手工 `step()` 推进的，
不是 `generate()` 的一次调用，所以能看到每一步的队列；(5) 抢占实验固定块长 4、
`max_model_len` 16、`max_tokens` 6，换参数会改变抢占发生在第几步；(6) 本节不评价抢占策略
本身，只记录统计字段在这些状态下的读数。

**这条口径抓不到什么**：(1) 没有覆盖真实模型与真实显存预算下的块池大小，
`num_kvcache_blocks` 自动计算那条路（`-1` 分支）一次也没走；(2) 没有量抢占对吞吐的影响，
"多一步、多算一个 token"是步数与 token 数，不是时间；(3) `kv_cache_usage` 与"真实可复用率"
的差距只量了一组数字（2 条索引对 96 块），没有做成比例曲线；(4) 没有覆盖
`async_engine` 那条路径的统计读取，那里的快照时机与离线 `step()` 不同；(5) 没有测
`preemptions` 在长期压力下反复增长的形态，本节只有一次抢占；(6) 没有验证 GPU 路径与
`num_kvcache_blocks` 自动推导的边界，GPU 上的块数会随 `gpu_memory_utilization` 变。

### 7.169 CPU 上的 KV 块池是"最坏批"与"cgroup 头寸一半"的较小者：`memory.high` 单独超限时那一层会被跳过，读不到用量一律按零头寸处理

`Config.num_kvcache_blocks` 的默认值是 `-1`（`mini_vllm/config.py:46`），意思是"按可用内存自己算"。
算这一步发生在 `ModelRunner.allocate_kv_cache()`（`mini_vllm/engine/model_runner.py:224-269`），
输入只有一个：`available_memory_bytes()`（`mini_vllm/platform.py:247-262`）。§7.168 的口径里写明
"`num_kvcache_blocks` 自动计算那条路（`-1` 分支）一次也没走"，本节把它走完，并把第一个函数在
伪造 cgroup 树上的 18 种输入逐一称重——这条路真正的风险不在公式，而在"以为没有限制"。

**第一件事实：CPU 上有两个输入，而第二个在这台机器上是 None。** `_mem_available_bytes()`
（`:140-152`）读 `/proc/meminfo` 的 `MemAvailable` 行乘 1024（`:145-146`），读不到才回落
`os.sysconf`（`:150`），再不行给 8 GiB（`:152`）；`cgroup_memory_headroom_bytes()`
（`:192-244`）给出 container/scope 还剩下的字节数。本机读数：

| 输入 | 读数 |
| --- | --- |
| cgroup v2 自身路径（`/proc/self/cgroup` 的 `0::` 行） | `/user.slice/user-241002.slice/user@241002.service/app.slice/dsh-subprocess-137919-0eb5d6b5a33c.scope`（每个进程不同） |
| 该路径与它的 6 层祖先上的 `memory.max` / `memory.high` | 全部缺失，读成 None |
| `/proc/meminfo` 的 `MemAvailable` | 41977360 kB |
| `_mem_available_bytes()` | 42984816640 字节（40.033 GiB） |
| `cgroup_memory_headroom_bytes()` | None |
| `available_memory_bytes()` | 42984816640 字节（与上一行相同） |

最后一列等于"主机全量"不是巧合：`memory.current` 在祖先链上是读得到的（自身 276508672、
app.slice 26394509312、user@.service 26413187072、user-241002.slice 41253773312、
user.slice 41362591744 字节），但**没有任何一层设了数值天花板**，于是六层全部被
`:221-222` 的 `continue` 跳过，`tightest` 停在 None，`:260-261` 直接把 `MemAvailable` 返回。
换句话说"容器里跑"这件事本身不缩小预算，只有真设了上限才缩小。

**第二件事实：头寸是"自身加上每一层祖先逐层算、取最紧"。** `:210-211` 的
`range(len(parts), -1, -1)` 从自身一直走到挂载点根（depth 为 0 时 `directory` 就是 root），
`:212-213` 读两种天花板，`:238` 定夺——`memory.max` 是数值就用它，否则退到 `memory.high`。
18 种输入的实测结果（伪造树，`memory.current` 除注明外都写 0）：

| 场景 | 自身路径 | 树里的文件 | 返回 |
| --- | --- | --- | --- |
| 没有 cgroup v2 | `""` | 根上限 1000、用量 400 | None |
| 只有自身有限制 | `/a/b` | `a/b` 上限 1000、用量 400 | 600 |
| 限制只在祖先上 | `/a/b` | `a` 上限 2000、用量 500；`a/b` 上限 `max`、用量 100 | 1500 |
| 自身与祖先都有限制，取最紧 | `/a` | 根上限 2000、用量 100；`a` 上限 1000、用量 900 | 100 |
| `memory.high` 单独存在，未超 | `/a` | `a` high 800、用量 300 | 500 |
| `memory.high` 单独存在，已超 | `/a` | `a` high 800、用量 900 | None |
| `memory.high` 单独存在，用量正好等于它 | `/a` | `a` high 800、用量 800 | 0 |
| high 已超，但祖先有硬上限 | `/a` | 根上限 5000、用量 1000；`a` high 800、用量 900 | 4000 |
| 用量读不到（文件缺失） | `/a` | `a` 上限 1000 | 0 |
| 用量读不到（是目录，open 报 OSError） | `/a` | `a` 上限 1000、`memory.current` 是目录 | 0 |
| 用量写成 `max` | `/a` | `a` 上限 1000、用量 `max` | 0 |
| 上限写坏（`12x`） | `/a` | `a` 上限 `12x`、用量 5 | None |
| 用量超过上限 | `/a` | `a` 上限 100、用量 200 | 0 |
| 只差一个字节 | `/a` | `a` 上限 1000、用量 999 | 1 |
| 自身路径就是根 | `/` | 根上限 4096、用量 96 | 4000 |
| 三层深，只有叶子有限制 | `/a/b/c` | `a/b/c` 上限 300、用量 100 | 200 |
| 上限为 0、用量为 0 | `/a` | `a` 上限 0、用量 0 | 0 |
| 所有天花板都是 `max` | `/a` | 两层 max/high 全 `max`、用量 7 | None |

**第三件事实：`memory.high` 单独超限时，那一层被整个跳过，而不是报零。** 上面第 6 行与第 8 行
是同一棵树加一个祖先：自身 high 800、用量 900 已经越过节流线，返回值却从 None 变成 4000
（祖先 5000 减 1000）。`:230-237` 的注释解释了取舍——high 是强制回收而不是杀进程，报 0 会把
"正在被节流的活进程"变成"启动即拒绝"；所以这里只让 `memory.max` 决定。代价是**"我们正被节流"
这个事实在返回值里彻底消失**：只要祖先有一个宽松的硬上限，预算就按祖先算。另外这条跳过是
严格大于（`:236` 的 `usage > high`），用量正好等于 high 时返回 0（第 7 行），节流线踩线即满额。

**第四件事实：读不到用量按零头寸，坏掉的天花板按不存在——两者方向相反。** `_cgroup_int`
（`:177-189`）把"文件缺失""读失败""内容是 `max`""内容不是整数"统一成 None，而 None 在两种位置上
含义不同：作为 `memory.current` 时 `:239` 给 `headroom = 0`（缺用量 → 零头寸，fail closed，
第 9/10/11 行），作为 `memory.max` 时该层被 `:221` 跳过（坏上限 → 当作没限制，第 12 行 → None）。
`:187` 的 `max(0, int(raw))` 还把负的天花板钳成 0。`memory.current` 写成 `max` 也走"缺用量"这一支，
因为 `:184-185` 先把它判成 None。

**第五件事实：`available_memory_bytes()` 就是取较小值，头寸为 None 时退化成 `MemAvailable`。**
`:258-262` 只有三行真逻辑。把 `MemAvailable` 固定成 10 亿字节再量：

| 头寸 | `available_memory_bytes()` |
| --- | --- |
| None（无任何数值上限） | 1000000000 |
| 4000000000（大于 MemAvailable） | 1000000000 |
| 1000 | 1000 |
| 0 | 0 |

所以下限是 0 而不是负数：`:262` 的 `max(0, min(...))` 同时挡住了"头寸为负"和"MemAvailable 比头寸小"
两种情形，块数公式里不会出现负预算。

**第六件事实：块数取 `min(worst_case, budget // block_bytes)`，`budget` 里还有一道 0.5 上限。**
`mini_vllm/engine/model_runner.py:248-252` 三行：`worst_case` 是"一条满长序列的块数乘
`max_num_seqs`"，`budget` 是 `int(available * min(0.5, gpu_memory_utilization))`，
块数是两者的较小者。`block_bytes` 由 `_kv_block_bytes()`（`:209-224`）现算，本节用的小模型
（2 层、kv 头 2、头维 16、块长 256、fp32）得到 131072 字节，即 `2 * 2 * 256 * 2 * 16 * 4`。
把伪造上限设成 12 个块大小（12B = 1572864 字节），`max_model_len=512`、`max_num_seqs=2`
（`worst_case` = 2 块 × 2 = 4）：

| 场景 | 可用字节 | util | `budget // block_bytes` | `worst_case` | 块数 | 结果 |
| --- | --- | --- | --- | --- | --- | --- |
| 上限 64 GiB | 42012208 KiB | 0.9 | 164110 | 4 | 4 | 正常，池 4 块 |
| 12B | 1572864 | 0.9 | 6 | 4 | 4 | 正常，池 4 块 |
| 12B | 1572864 | 0.5 | 6 | 4 | 4 | 正常，池 4 块 |
| 12B | 1572864 | 0.2 | 2 | 4 | 2 | 正常，池 2 块 |
| 12B | 1572864 | 0.1 | 1 | 4 | — | RuntimeError：1 块 × 256 token 装不下 `max_model_len=512`（至少要 2 块） |
| 12B | 1572864 | 0.06 | 0 | 4 | — | RuntimeError：连一个 KV 块都不够 |
| 2B | 262144 | 0.9 | 1 | 4 | — | RuntimeError：同上，至少要 2 块 |
| B/2 | 65536 | 0.9 | 0 | 4 | — | RuntimeError：连一个 KV 块都不够 |

0.5 那道上限在 util 0.9 与 0.5 两行上看得最清楚：两者 `budget // block_bytes` 都是 6，
若不封顶，0.9 应给 10（`12B × 0.9` 是 10.8 个块）——封顶之后"出厂默认 0.9"与显式 0.5 逐位同预算，
这正是 `:245-246` 注释说的"保住默认行为"。两条报错来自两处：`0` 块走 `:253-257`，
"有块但装不下一条满长序列"走 `:261-269`；两者都不向上钳块数（`:258-260` 的注释强调钳上去会
静默超预算）。另外 `-1` 与 `0` 都进自动分支（`:232` 判的是 `<= 0`），实测两者都得到 4 块；
显式正数照抄（传 8 得 8）；`-2` 与"显式 1 块但需要 2 块"在更早的 `Config.__post_init__`
（`mini_vllm/config.py:94-108`）就以 ValueError 拒掉，是另一层的两种错误。

最后，这个预算**只算一次**：在 64 GiB 下建好的引擎是 4 块，之后把伪造上限压到 2B，
`config.num_kvcache_blocks` 与 `block_manager.num_total_blocks` 都还是 4，
`generate()` 照常出两个 token（`[123, 1]`）。`available_memory_bytes()` 不是"每次分配问一次"，
把它当运行期水位会读错。

**口径**：(1) cgroup 树全部是伪造的：`MINI_VLLM_CGROUP_ROOT`（`mini_vllm/platform.py:155-157`）
指向 `mkdtemp` 出来的临时目录，自身路径用猴补替换 `_cgroup_self_path`，内核完全不读这些文件；
(2) `memory.current` 一律写 0（表里另行注明的除外），所以头寸等于天花板本身，不是"真实剩余"；
(3) 块数实验用的模型是 tiny 的副本，`max_position_embeddings` 由 256 改成 1024 才能让
`min_blocks` 到 2，`block_bytes` 因此只有 131072 字节；(4) `block_bytes` 与块长都是运行时打印的，
没有从代码抄常量；(5) 每一行都是新建一次引擎，块数在 `allocate_kv_cache()` 那一刻定下；
(6) 12B 那组的"可用字节"是 `min(MemAvailable, 头寸)` 之后的值，本机 `MemAvailable` 远大于它，
所以那一列就是头寸本身。

**这条口径抓不到什么**：(1) 这台机器上没有任何真实 cgroup 数值上限（本节实测自身与 6 层祖先
全空），"被限住会让预算变小"只在伪造树上成立，真实 `MemoryMax`/`MemoryHigh` 下的行为没量；
(2) 没走 GPU 分支（`:255-257` 的 `torch.cuda.mem_get_info`），也没触发 meminfo 失败回落到
`sysconf` 或 8 GiB（`:149-152`）；(3) `_cgroup_self_path` 只认 `0::` 那一行（`:170`），
cgroup v1 或 hybrid 下返回空串、整段被跳过，本机没有 v1 环境可验证；(4) high 跳过那一层只证明了
返回值，没有证明一个真被节流的进程随后能跑完；(5) 没测 `tensor_parallel_size > 1` 时每个 worker
各算一遍预算（`world_size` 只改 kv 头除数，不改 `available`），也没验证算出的块数与真实 KV 张量
（`:271-280`）的占用是否逐字节相符；(6) 没测 `max_num_batched_tokens` 与块数的关系，
"池子够不够跑满一个批"不在本节范围内。

### 7.170 三个平台环境变量是三种解析规则：`MINI_VLLM_DEVICE` 原样透传、`MINI_VLLM_ATTN` 小写后白名单、`MINI_VLLM_COMPILE` 按词表当布尔

`mini_vllm/platform.py` 只读三个环境变量，却用了三种互不相同的解析方式：设备字符串原样返回、
attention 后端先小写再对白名单、compile 开关把小写后的字符串当词表查布尔。差别不是风格问题——
前两个的返回值会一路传到 torch 和张量分支上，所以"写错了"在这三层里的表现完全不同。

**第一件事实：设备解析是三层优先级，前两层都不做任何校验。** `resolve_device()`
（`mini_vllm/platform.py:12-19`）先看显式参数（`:14-15`，只把 `AUTO` 这一种取值当"没指定"，其余原样返回），
再看 `MINI_VLLM_DEVICE`（`:16-18`，有值就原样返回），最后才问 `torch.cuda.is_available()`（`:19`）。
`Config.__post_init__` 在 `mini_vllm/config.py:74` 无条件调它，所以引擎里的 `config.device` 就是这里的返回值：

| 传入 `device` | `MINI_VLLM_DEVICE` | 返回 |
| --- | --- | --- |
| `auto` | 未设 | `cpu` |
| `auto` | `cpu` | `cpu` |
| `auto` | `CUDA` | `CUDA` |
| `AUTO` | `cuda` | `cuda` |
| `cpu` | `cuda` | `cpu` |
| 空串 | `xpu` | `xpu` |
| 空串 | 未设 | `cpu` |
| `cuda:1` | `cpu` | `cuda:1` |
| `cuda` | `cpu` | `cuda` |

表里第三、四行是同一件事的两面：`AUTO` 被当成"没指定"（`:14` 先小写再比），而 `CUDA` 被原样透传，
大小写在返回值里保留。第六行说明空串也算"没指定"（`device and ...` 的短路），于是落到环境变量。

**第二件事实：原样透传的后果是错误发生在很远的地方，而且大写和小写报的不是同一个错。** 在只有 CPU 的
机器上把 `MINI_VLLM_DEVICE` 设成 `cuda`，引擎构造到 `ModelRunner` 里才炸，报
`AssertionError: Torch not compiled with CUDA enabled`；设成 `CUDA` 则更早一点，torch 解析设备字符串时
报 `RuntimeError: Expected one of cpu, cuda, ipu, ...`。列成表（同一台 CPU 机器，tiny 模型）：

| 场景 | 结果 |
| --- | --- |
| 默认设备、环境变量未设 | `config.device=cpu`、`backend=naive`、`generate` 出 `[123, 1]` |
| 默认设备、`MINI_VLLM_DEVICE=cpu` | 同上 |
| 默认设备、`MINI_VLLM_DEVICE=cuda` | 构造期 `AssertionError: Torch not compiled with CUDA enabled` |
| 默认设备、`MINI_VLLM_DEVICE=CUDA` | 构造期 `RuntimeError: Expected one of cpu, cuda, ...` |
| `device="cpu"`、`MINI_VLLM_DEVICE=cuda` | `config.device=cpu`，正常出 `[123, 1]` |
| `device="auto"`、`MINI_VLLM_DEVICE=cuda` | 与"默认设备"同一条 `AssertionError` |

所以"显式参数赢环境变量"只对显式非 `auto` 成立：传 `auto` 等于没传。

**第三件事实：`is_cuda()` 是大小写敏感的 `startswith`，不是设备相等判断。**
`:22-23` 只有一行 `str(device).startswith("cuda")`，于是 `cudafoo` 算 CUDA、`CUDA` 不算：

| 输入 | `is_cuda()` |
| --- | --- |
| `cuda` | True |
| `cuda:0` | True |
| `cudafoo` | True |
| `CUDA` | False |
| `cpu` | False |
| 空串 | False |
| `xpu` | False |

把它和第一件事实连起来看：`MINI_VLLM_DEVICE=CUDA` 既让 `is_cuda()` 为假（不会走任何 CUDA 分支），
又把 `CUDA` 这个字符串交给了 torch（torch 不认），两层判断的不一致就是这么来的。

**第四件事实：attention 后端先小写再查白名单，白名单内不检查可用性，名单外一律抛错（空串也算名单外）。**
`attention_backend()`（`:50-59`）读 `MINI_VLLM_ATTN`（默认 `auto`）后立刻 `.lower()`（`:52`），
`flash`/`naive` 直接返回（`:53-54`），其余非 `auto` 抛 `ValueError`（`:55-56`），只有 `auto` 才会去看
设备与 `flash_attn` 能不能导入（`:57-59`）。本机 `flash_attn_available()` 是 False：

| `MINI_VLLM_ATTN` | 传 `device` | 返回 |
| --- | --- | --- |
| 未设 | `cpu` | `naive` |
| 未设 | `cuda` | `naive`（导入不到 flash_attn，`auto` 也退朴素） |
| `auto` | `cuda` | `naive` |
| `FLASH` | `cpu` | `flash`（小写后命中白名单，不检查设备也不检查可用性） |
| `Naive` | `cuda` | `naive` |
| `bogus` | `cpu` | `ValueError: unknown MINI_VLLM_ATTN='bogus'` |
| 空串 | `cpu` | `ValueError: unknown MINI_VLLM_ATTN=''` |
| ` flash`（前导空格） | `cpu` | `ValueError: unknown MINI_VLLM_ATTN=' flash'` |

**第五件事实：强制 `flash` 在 CPU 上对输出没有任何影响，却能在构造期拦下一个块长约束。** 拿到
`backend="flash"` 之后，真正走不走 flash 是 `mini_vllm/layers/attention.py:414` 一句话决定的：
`self.backend == "flash" and q.is_cuda and (cache_ready or context.is_prefill)`——CPU 上 `q.is_cuda` 为假，
于是即使 `backend` 是 `flash` 也仍然走 `:416-419` 的朴素路径。实测块长 256 时
`MINI_VLLM_ATTN=flash` 与不设它出**完全相同的两个 token**（`[123, 1]`）。但同一件事在
`mini_vllm/engine/model_runner.py:102-104` 有一个与设备无关的前置检查：只要 `backend == "flash"`
就要求 `kvcache_block_size % 256 == 0`，否则构造期直接
`ValueError: the flash-attn paged backend requires kvcache_block_size % 256 == 0`：

| `MINI_VLLM_ATTN` | 块长 | 构造 | 输出 |
| --- | --- | --- | --- |
| 未设 | 256 | `naive` | `[123, 1]` |
| 未设 | 4 | `naive` | `[123, 1]` |
| `flash` | 256 | `flash` | `[123, 1]`（与不设逐 token 相同） |
| `flash` | 4 | `ValueError`：块长必须是 256 的倍数 | — |
| `naive` | 256 | `naive` | `[123, 1]` |

也就是说"这个开关只在 GPU 上影响计算"这句话对**运行时**成立，对**构造期**不成立：它还能让一台
CPU 机器因为块长 4 而启动失败。

**第六件事实：compile 开关把字符串当词表查布尔，未设时才回落到 GPU 探测。**
`compile_enabled()`（`:116-121`）对 `MINI_VLLM_COMPILE` 做 `.lower()` 后比四个词（`:118`），
未设才返回 `torch.cuda.is_available()`（`:121`）：

| `MINI_VLLM_COMPILE` | 返回 |
| --- | --- |
| 未设 | False（本机 `cuda.is_available()` 为 False） |
| `1` / `true` / `TRUE` / `yes` / `on` | True |
| `0` / `false` / `no` / `off` / 空串 / ` yes `（带空格） / `2` | False |

注意空串与带空格的值都落进 False 而不是"未设"，所以 `MINI_VLLM_COMPILE=` 与不设它不是同一条路径
（前者跳过 GPU 探测）。这个函数唯一的消费者是 `maybe_compile()`（`:124-137`）：关闭时返回**原函数
本体**（实测 `maybe_compile(f) is f` 为 True），开启时返回包装对象（`is f` 变 False，类型仍是
`function`）。所以"关掉编译"没有额外包装层，热路径上不会多一次函数调用。

**口径**：(1) 全部在 CPU 机器上测，`torch.cuda.is_available()` 为 False、`flash_attn_available()` 为 False，
"flash 真能跑"的那条路径没有环境可验证；(2) 引擎实验固定 tiny 模型、`num_kvcache_blocks=4`
（块长 4 的那组是 8）、`max_model_len=16`、`max_tokens=2`，因此"输出相同"只等于两个 token 相同；
(3) 环境变量在每个场景前清空再按需设置，同一进程内先 `importlib.reload` 平台模块再读；
(4) `is_cuda` 的输入是手写字符串，不是从 torch 设备对象转出来的；(5) 每个引擎实验之间都调用了
`exit()`，块池与后台线程不会跨场景复用；(6) 词表测试逐值独立设置，没有并发修改环境变量。

**这条口径抓不到什么**：(1) 没有 GPU，也没有 `flash_attn`，"`auto` 在真 CUDA 机器上给 `flash`"只按代码
引用、未实测；(2) `flash` 后端在 CPU 上被 `q.is_cuda` 挡住只验证了块长 256 的一例，其它块长组合与
decode 步的分支没有逐项对照；(3) 没有测 `MINI_VLLM_DEVICE` 指向 `xpu`/`mps` 等真实存在但本机没有的
后端时 torch 会不会接受（表里 `xpu` 只测到 `resolve_device` 的返回值，没建引擎）；(4) compile 开启后
`torch.compile` 是否真的编译成功、会不会静默回落，`maybe_compile` 的 `except Exception`（`:132-133`）
没有被触发；(5) 没测这些环境变量在 `AsyncLLMEngine` 与 API server 多进程路径下的读取时机（是否每个
worker 各读一次）；(6) `prefill_threads()` 的 `MINI_VLLM_PREFILL_THREADS` 不在本节，它属于线程池口径。

### 7.171 `usage` 的三个数是准入时定下的提示长度加已生成 token 数：`completion_tokens` 含 eos，前缀缓存命中不减免，异步 `stats()` 反而少了 `preemptions`

`UsageInfo`（`mini_vllm/engine/outputs.py:32-36`）只有三个字段，构造它的只有一处
`AsyncLLMEngine._usage()`（`mini_vllm/engine/async_engine.py:511-519`）：`prompt_tokens` 取
`seq.num_prompt_tokens`（`:513`）、`completion_tokens` 取 `seq.num_completion_tokens`（`:514`）、
`total_tokens` 是两者相加（`:518`）。三个字段都来自 `Sequence` 的计数器，而不是"这一步算了多少"，
所以它们与流式分片、分块预填、前缀缓存的关系都需要单独称重。

**第一件事实：每一片都带一份累计快照，`total_tokens` 恒等于前两者之和。**
正常贪婪跑一条 8 token 提示、`max_tokens=4`，流里共 4 片，每片的 `usage` 都满足恒等式：

| 分片 | `prompt_tokens` | `completion_tokens` | `total_tokens` | 该片 `token_ids` 长度 |
| --- | --- | --- | --- | --- |
| 0 | 8 | 1 | 9 | 1 |
| 1 | 8 | 2 | 10 | 2 |
| 2 | 8 | 3 | 11 | 3 |
| 3 | 8 | 4 | 12 | 4 |

所以它既不是"这一片的增量"也不是"只在最后一片出现的汇总"：`async_engine.py:475` 在每个
非终片上也构造 `_usage(seq)`，`total_tokens` 于是随分片单调增。客户端若要算增量，得自己相减。

**第二件事实：分块预填不会把 `prompt_tokens` 拆成小块，它从第一片起就是完整长度。**
把 `max_num_batched_tokens` 压到 4、提示仍是 8 个 token，同一条请求被分块预填，流里第一片的
`completion_tokens` 是 0、`prompt_tokens` 直接是 8：

| 分片 | `prompt_tokens` | `completion_tokens` | `total_tokens` |
| --- | --- | --- | --- |
| 0（预填未完成） | 8 | 0 | 8 |
| 1 | 8 | 1 | 9 |
| 2 | 8 | 2 | 10 |
| 3 | 8 | 3 | 11 |

对照第一张表可以看出差别只落在 `completion_tokens` 的起跳位置上。原因在 `:513`：它读的是
`num_prompt_tokens`（准入时已经确定），不是"本次已预填的 token 数"。

**第三件事实：`completion_tokens` 把 eos 算进去，而正文把它剥掉，计数与文本长度因此不对应。**
贪婪跑到 eos 的一条请求：`token_ids` 是 `[6, 80, 26, 115, 67, 58, 105, 1]`（8 个，末尾 1 是 eos），
`completion_tokens` 报 8，而 `text` 是 `w6 w80 w26 w115 w67 w58 w105`——7 个词，少了末位那个 eos。
`skip_special_tokens` 默认 True（§7.167 量过它只改文本不改 token），所以"`completion_tokens`
等于正文词数"这种读法在 eos 收尾时必然差一个；要算"计费 token"应当用 `token_ids` 的长度。

**第四件事实：前缀缓存命中不减免 `prompt_tokens`。** 打开 `enable_prefix_caching`，同一条
8 token 提示连续跑两次（贪婪、`max_tokens=2`）：

| 轮次 | `prompt_tokens` | `completion_tokens` | `total_tokens` | 结束时空闲块 | 块表哈希索引 |
| --- | --- | --- | --- | --- | --- |
| 第一次 | 8 | 2 | 10 | 64 | 2 |
| 第二次 | 8 | 2 | 10 | 64 | 2 |

两轮的 `token_ids` 逐位相同。缓存确实被写下了（32 个块全空但留下 2 条哈希索引，与 §7.168 末尾
同一现象，§7.166 也已量到命中时预填 token 从 7 降到 3），但 `prompt_tokens` 一次都没变。
这个字段是"提示有多少 token"，不是"这次真正算了多少 token"；想看省下来的算力只能看预填步，
`usage` 里没有对应字段。

**第五件事实：异步 `stats()` 是 9 个键，比 `Scheduler.stats()` 少了 `preemptions`。**
`stats()`（`:83-84`）把三部分拼起来：`_refresh_stats()`（`:390-397`）从 `self.engine.stats()`
只抄 5 个键（`waiting`、`running`、`kv_cache_usage`、`num_kvcache_blocks`、
`num_free_kvcache_blocks`），`_totals`（`:56`）给 `requests`/`prompt_tokens`/`generation_tokens`，
最后加 `active_requests`。实测两次请求跑完后的快照：

| 键 | 值 | 来源 |
| --- | --- | --- |
| `waiting` / `running` | 0 / 0 | 调度器快照 |
| `kv_cache_usage` | 0.0 | 调度器快照 |
| `num_kvcache_blocks` / `num_free_kvcache_blocks` | 64 / 64 | 调度器快照 |
| `requests` | 2 | 准入时 `:364` 加一 |
| `prompt_tokens` | 4 | 正常完成时 `:483` 累加 |
| `generation_tokens` | 16 | 正常完成时 `:484` 累加 |
| `active_requests` | 0 | `len(self._requests)` |

两次请求各 2 个提示 token、各 8 个生成 token，累计值与单请求 `usage` 之和逐项相等。
`preemptions` 不在 `_refresh_stats` 抄的 5 个键里，所以在异步接口上**读不到抢占次数**——
§7.168 量的那个计数器只存在于同步 `Scheduler.stats()`，这也解释了为什么 §7.147 记录 abort 时
只能从 `num_free_kvcache_blocks` 与 `running` 推断状态。另外 `requests` 在准入时加一、
`prompt_tokens`/`generation_tokens` 只在正常完成时加（`:483-484` 在终片分支里），
所以中途 abort 的请求会计入 `requests` 却贡献 0 token（§7.147 已记录该现象）。

**口径**：(1) 全部经 `AsyncLLMEngine` 的流式接口测，tiny 模型、`device=cpu`、`dtype=float32`、
`max_model_len=128`、`kvcache_block_size=4`、`num_kvcache_blocks=64`，除第二件事实那组把
`max_num_batched_tokens` 压到 4；(2) 采样一律 `temperature=0`（贪婪），所以同一提示的
`token_ids` 可以逐位比较，默认温度下不是这样；(3) "8 token 提示"是 `w1 w2 w3 w4 w5 w6 w7 w8`，
词表把 `wN` 映射成 `N`，实际 `prompt_token_ids` 是 `[2, 2, 3, 4, 5, 6, 7, 8]`；(4) 前缀缓存那组
的"哈希索引"读的是 `block_manager.hash_to_block_id` 的长度，不是命中次数；(5) 每个场景都是新建
引擎、跑完 `await shutdown()`，`_totals` 不会跨场景累积；(6) "正文词数"按空格切分统计，
不是 tokenizer 的字符长度。

**这条口径抓不到什么**：(1) 没有验证 `num_prompt_tokens` 在"提示里带特殊 token"或"以 token id
列表直接入队"时是否仍等于 `len(prompt_token_ids)`，两种入参都只用文本提示测过；(2) 前缀缓存只跑了
受控的重复提示，命中率对 `prompt_tokens` 的影响因此在只有 8 token 的一档上成立，更长提示与
部分命中的组合没扫；(3) `completion_tokens` 含 eos 只验证了"eos 收尾"这一种终止方式，
`stop` 字符串截断、`stop_token_ids`、`min_tokens` 与 abort 三种终态下的计数没有逐一对照
（§7.147 只记了 abort 的 0 token）；(4) 异步 `stats()` 缺 `preemptions` 是静态读出的，
本节没有构造真实抢占去验证"异步侧确实读不到这个数"；(5) `_totals` 与 `/metrics` 端点、
`RequestOutput.usage` 在多并发请求交错时的累加次序没有测，只测了两条串行请求；(6) 没有量
`usage` 与真实显存/时间的关系，"计费口径"之外的成本归 §7.169 的块预算与门禁口径。

### 7.172 四种并行线性层在 `world_size=1` 下退化成同一条矩阵乘：切分算术只活在 `weight_loader` 的窄拷贝里，`tp_size>1` 的列并行**不** gather

`mini_vllm/layers/linear.py` 有五个可构造的层：`ReplicatedLinear:141`、`ColumnParallelLinear:152`、
`MergedColumnParallelLinear:167`、`QKVParallelLinear:183`、`RowParallelLinear:219`，共用
`LinearBase:112` 的构造：先读一次模块级的 rank/size（`:125-126`），再按
`torch.empty(output_size, input_size)` 分配（`:127`）。真正决定形状的是 `divide:11-13`
（`assert numerator % denominator == 0`，`:12`），它在列并行里除输出维（`:154`）、在行并行里除
输入维（`:221`）、在 QKV 里除 Q 头数和 KV 头数（`:196-198`）。而 `mini_vllm/utils/parallel.py`
`init_parallel_state:14-18` 只是往两个模块级整数里写值，`get_tp_rank:21`/`get_tp_size:24`
读出来——**单进程里把 size 设成 2 就能把所有切分算术执行一遍，不需要任何进程组**。

**第一件事实：`tp_size=1` 时五种层退化成两种形状。** `ReplicatedLinear`、`ColumnParallelLinear`、
`RowParallelLinear` 都是完整的 `(6, 8)`；`MergedColumnParallelLinear(4, [6, 4])` 是两块拼起来的
`(10, 4)`；`QKVParallelLinear(8, 2, 4, 2)` 是 `(4 + 2×2)×2 = 16` 行。把 size 设成 2：

| 层（同样入参） | `tp_size=1` | `tp_size=2` | 被除的那一维 |
| --- | --- | --- | --- |
| `ReplicatedLinear(8, 6)` | `(6, 8)` | `(6, 8)` | 不切 |
| `ColumnParallelLinear(8, 6)` | `(6, 8)` | `(3, 8)` | 输出行，`divide(6, 2)` |
| `MergedColumnParallelLinear(4, [6, 4])` | `(10, 4)` | `(5, 4)` | 总和 10 行 |
| `QKVParallelLinear(8, 2, 4, 2)` | `(16, 8)`，Q/KV 头 4/2 | `(8, 8)`，Q/KV 头 2/1 | 每块各除一次 |
| `RowParallelLinear(8, 6)` | `(6, 8)` | `(6, 4)` | 输入列，`divide(8, 2)` |

**第二件事实：除不尽在构造期就炸，而且四种层的炸点各不相同。** 把 size 设成 4：

| 层 | 结果 |
| --- | --- |
| `ColumnParallelLinear(8, 6)` | `AssertionError: 6 not divisible by 4` |
| `MergedColumnParallelLinear(4, [6, 4])` | `AssertionError: 10 not divisible by 4`（除的是总和，不是单块） |
| `QKVParallelLinear(8, 2, 4, 2)` | `AssertionError: 2 not divisible by 4`（先炸在 KV 头数 `:198`） |
| `RowParallelLinear(8, 6)` | 能构造，`(6, 2)`（8 列正好除尽） |

`divide(6, 4)` 单独调用抛的是同一句；`divide(0, 2)` 返回 0（0 是可除的，形状退化成空行）。
所以 `MergedColumnParallelLinear` 的 `[6, 4]` 在 `tp_size=4` 下连"每块 1.5 行"都拼不出来——
它先要求总和能被整除，再要求每块能被整除，两层约束叠在一起。

**第三件事实：`weight_loader` 收到的是完整权重块，本 rank 的片由它自己窄拷贝出来。**
`ColumnParallelLinear.weight_loader:156-161` 取 `shard_size = param.data.size(0)`（`:158`）、
`start_idx = tp_rank * shard_size`（`:159`），再从完整块上 `narrow`（`:160`）。
给一个 `(6, 8)` 的 `arange` 源张量，size=2：

| rank | 得到的片 | 首行前 4 个值 | 等于源块的行区间 |
| --- | --- | --- | --- |
| 0 | `(3, 8)` | `0, 1, 2, 3` | `src[0:3]`，逐位相等 |
| 1 | `(3, 8)` | `24, 25, 26, 27` | `src[3:6]`，逐位相等 |

偏置走同一条 loader（`tp_dim=0`，1 维也按第 0 维窄）：`ColumnParallelLinear(8, 6, bias=True)`
的 `bias` 形状是 `(3,)`，rank 0 装 `[0, 1, 2]`、rank 1 装 `[3, 4, 5]`——和权重行是同一种切法。

**第四件事实：`MergedColumnParallelLinear` 的偏移用"未切分的前缀和再除"，两块之间的接缝在
切分后仍然对齐。** `:174-181`：`shard_offset = sum(output_sizes[:shard_id]) // tp_size`（`:176`）、
`shard_size = output_sizes[shard_id] // tp_size`（`:177`）。size=2、`[6, 4]` 时，gate 占
offset 0 的 3 行、up 占 offset 3 的 2 行：

| rank | gate 段落 | up 段落 | 校验 |
| --- | --- | --- | --- |
| 0 | 第 0-2 行 | 第 3-4 行 | 分别等于 `gate[0:3]`、`up[0:2]` |
| 1 | 第 0-2 行 | 第 3-4 行 | 分别等于 `gate[3:6]`、`up[2:4]` |

**第五件事实：QKV 的 loader 按 q/k/v 三段各自窄拷贝，偏置按同样的 4/2/2 比例切。**
`:202-217` 里 q 段 `shard_size = num_heads * head_size`（`:207`）、k/v 段是
`num_kv_heads * head_size`（`:210`、`:214`），偏移依次是 0、`q` 段长度、`q+k` 段长度（`:208-215`）。
size=2、`hidden=8`、`head_size=2`、`total_num_heads=4`、`total_num_kv_heads=2` 时，每 rank 的
权重是 `(8, 8)`：q 占 4 行、k 占 2 行、v 占 2 行。给 k 段喂 `arange(400, 432)` 的 `(4, 8)`
完整块，rank 0 拿到第 0 行 `400`、rank 1 拿到第 2 行 `416`，各自与 `chunk(2)[rank]` 逐位相等。
偏置同理：q/k/v 分别喂常量 1/2/3 的 `(8,)`、`(4,)`、`(4,)`，装出来的偏置是
`[1, 1, 1, 1, 2, 2, 3, 3]`。两条错法各炸一种异常：`loaded_shard_id` 不在 q/k/v 里抛
`AssertionError`（无消息，`:203`）；k 段喂短块（`(2, 8)` 而不是 `(4, 8)`）抛
`RuntimeError: The size of tensor a (4) must match the size of tensor b (2)`——**loader 的契约是
"完整块 + 段名"，喂本 rank 的片反而会因形状不匹配而炸**。

**第六件事实：`RowParallelLinear` 的偏置是复制的，权重按列窄拷贝，`tp_size>1` 时 `forward`
依赖进程组。** `:223-231`：1 维参数直接整块 `copy_`（`:226-228`，注释写明 bias is replicated），
2 维按 `param.size(1)` 取列起点。size=2 时两个 rank 的权重都是 `(6, 4)`，分别等于源张量的
`[:, 0:4]` 与 `[:, 4:8]`，而 `bias` 两个 rank 都是完整的 `(6,)`。
`forward:233-236` 在 `tp_size > 1` 时调 `dist.all_reduce(y)`（`:235`）；单进程没有进程组，
实测直接抛 `ValueError: Default process group has not been initialized, please make sure to call
init_process_group`。`tp_size=1` 时这一分支不执行，输出与 `F.linear` 逐位相同。

**第七件事实：`ColumnParallelLinear` 的 `forward` 不做 gather。** `:163-164` 只有一行
`_linear(...)`，没有 `all_gather`。size=2、rank 0 的权重是完整块前 3 行时，`(2, 8)` 输入得到
`(2, 3)` 的输出，且逐位等于 `F.linear(x, src[0:3])`；完整权重下的输出是 `(2, 6)`。
也就是说列并行的输出宽度就是本 rank 的头数/行数，下游必须按本地宽度切分——`models/qwen3.py:31-37`
正是这么做的：`num_heads = total_num_heads // tp_size`（`:33`）、`num_kv_heads = ...`（`:36`），
`_split_sizes`（`:41`）用本地宽度。**如果哪天在 `ColumnParallelLinear` 后面接一个按全局宽度
reshape 的算子，`world_size>1` 会静默错位**；这也是 `world_size=1` 下这条差异永远测不出来的原因。

**第八件事实：切分后的行数决定 decode 面板分支是否生效。** `_panel_plan:32-45` 要求
`weight.size(0) % _BMM_PANELS == 0`（`_BMM_PANELS = 8`，`:20`）。同一个
`QKVParallelLinear(8, 2, 4, 2)`：

| `tp_size` | 权重行数 | `_panel_plan` |
| --- | --- | --- |
| 1 | 16 | `(8, 16)`，8 个面板各 2 行 |
| 2 | 8 | `(8, 8)`，8 个面板各 1 行 |
| 4 | 构造期就抛 `AssertionError` | 到不了这一步 |

反过来，`ColumnParallelLinear(8, 6)` 在 size=2 下只有 3 行，`% 8 != 0`，`_panel_plan` 返回
`None`（走普通 `F.linear`）；带 `bias` 时一律返回 `None`（`:33-34` 的 `bias is not None` 分支），
所以 **QKV 加偏置就等于关掉面板路径**——Qwen3 的 `qkv_bias=True` 正好落在这条上。
面板路径与普通路径的数值差实测 `2.4e-07`（单行输出），`_linear_cache` 的条目数则是
1（首次 forward）→ 1（`weight_loader` 用 `copy_`，`data_ptr` 不变，命中旧计划）→ 2（把
`weight` 整体重绑成新 `nn.Parameter`，`data_ptr` 变了，重新规划），与 `:88-96` 的
`key = (weight.data_ptr(), bias is None)` 一致。

**第九件事实：`tensor_parallel_size` 的合法面是 1 到 8，而 CPU 上 `world_size>1` 在
`ModelRunner` 里被明确拒绝。** `config.py:40` 默认 1，`:57-58` 校验 `1 <= tp <= 8`：
`tp=1/2/8` 构造成功，`tp=0/9/-1` 都是 `ValueError: tensor_parallel_size must be in [1, 8]`。
`model_runner.py:81-86`：`world_size > 1` 且设备不是 CUDA 时抛
`NotImplementedError("tensor parallelism requires a CUDA device")`（`:82-83`），否则
`dist.init_process_group("nccl", "tcp://localhost:2333", ...)`（`:84-86`）。
所以本仓所有 CPU 周期里 `init_parallel_state(rank, self.world_size)`（`:88`）收到的永远是
`(0, 1)`——本节前面八件事实全部是用手工 `init_parallel_state` 把 size 拨到 2 之后测的，
真实引擎从未走过这些分支。

**口径**：(1) 全程单进程、CPU、fp32，`torch.distributed` 从未初始化；"tp_size=2" 指
`mini_vllm.utils.parallel.init_parallel_state(rank, 2)` 之后构造层，不是真的两个 rank；
(2) 尺寸都是玩具级：`input=8`、`output=6`、`head_size=2`、Q 头 4、KV 头 2，这样行数能同时
覆盖"能被 8 整除"和"不能"两种面板资格；(3) `weight_loader` 的源张量一律用 `arange` 或常量填充，
逐位比较用的是 `torch.equal`，不是 `allclose`；(4) "首行前 4 个值"这类读数取自
`weight.detach()[0, :4]`；(5) `weight_loader` 直接调用，绕过 `mini_vllm/utils/loader.py` 的
两阶段规划（§7.151），所以这里量的是层自身的窄拷贝算术，不是权重准入；(6) `_linear_cache`
的条目数用 `len(module._linear_cache)` 读出，它按模块计、不跨模块共享。

**这条口径抓不到什么**：(1) 没有真的起两个进程，`RowParallelLinear.forward` 的
`all_reduce` 只测到"没有进程组时报什么错"，求和正确性、`tp_rank == 0` 才传偏置（`:234`）
这些语义都没被执行；(2) `ColumnParallelLinear` 的"不 gather"是从源码与单 rank 输出宽度读出的，
没有和"如果 gather 会是什么样"做同批对照；(3) QKV 的 `weight_loader` 没经过真实 HF checkpoint，
q/k/v 三块的段名由 `models/qwen3.py` 的加载表决定，那张表到 `weight_loader` 的映射没验证；
(4) 没有触发 `qwen3.py:31-37` 的头数整除断言，TP 下"Q 头除尽但 KV 头除不尽"的组合只验证了
构造 `QKVParallelLinear` 这一层，没验证整模型的报错路径；(5) 面板路径只验了单行输入的数值等价，
没有重跑 §7.153 里 M=1/M=8 的吞吐对照，"面板数随 tp 变化"对性能的影响未测；
(6) `model_runner.py:139-152` 的共享内存广播、`:170-187` 的 rank 0 专属路径完全没碰，
CPU 上这些代码永远不可达。

### 7.173 896 份 `no_gate` 记录长出 199 个键：16 个骨架键占 97% 的槽位，88 个只出现过一次，`decision` 有 12 种写法

`benchmarks/results/gates/` 下有两种记录：`no_gate.json` 896 份、`comparison.json` 69 份，
所以归档里 92.9% 的门禁目录是"没跑门禁"的记录（与 §7.136 量到的"86.7% 没有测量数据"是两个
口径，后者数的是目录里的测量文件，这里数的是 `no_gate.json` 本身）。门禁记录没有 schema 文件，
也没有写入器校验键面——`record_ledger.py` 读它、`check_evidence.py` 抽查它、每个周期手写它。
把 896 份全解出来数顶层键：**199 个不同的键，平均每份 23.03 个、中位数 20 个、最少 10 个、
最多 35 个**。这说明"一份 `no_gate` 记录"不是一个固定结构，而是一段被反复手抄的散文。

**第一件事实：16 个键构成骨架，占全部键槽的 97.0%，`kind` 是唯一 896/896 都在的键。**

| 键 | 出现份数 | 覆盖率 |
| --- | --- | --- |
| `kind` | 896 | 100% |
| `reason` | 887 | 99.0% |
| `base_sha` | 884 | 98.7% |
| `decision` | 882 | 98.4% |
| `branch` | 879 | 98.1% |
| `perf_index` | 873 | 97.4% |
| `passed` | 867 | 96.8% |
| `approved_proposal` | 865 | 96.5% |
| `changed_files` | 864 | 96.4% |
| `cycle` | 864 | 96.4% |
| `test_suite` | 864 | 96.4% |
| `timed_path_untouched` | 864 | 96.4% |
| `timed_path_proof` | 860 | 96.0% |
| `b8_basis` | 851 | 95.0% |
| `b8_tok_s` | 851 | 95.0% |
| `one_variable` | 850 | 94.9% |

16 个键只占 199 个键名的 8.0%，却占了 896×23.03 个键槽里的 97.0%；剩下 183 个键分享 3%。
`passed` 的取值只有 `False` 一种（867 份全是 `False`），`timed_path_untouched` 只有 6 份是
`False`——这两个字段在 `no_gate` 记录里几乎不携带信息，它们是"证明没跑门禁"的固定印章。

**第二件事实：记录长度分三档，中位数那档只有 20 个键，34 键那套是本仓自己的历史习惯。**
键数分布：≤20 个的有 539 份（60.2%）、恰好 34 个的有 152 份（17.0%）、≥34 个的有 166 份。
34 键的记录集中在 `000007` 到 `235006` 之间，而归档最后 6 份分别是 20、34、20、23、21、21 个键
（`235003`、`235006`、`235057`、`235159`、`235754`、`235932`）——**34 键的模板到 `235006`
就断了，之后回到 20 出头**。所以 §7.171/§7.172 两轮照抄的 34 键 `no_gate.json` 是照抄了一份
已经停用的模板，而不是当前归档的形状。

**第三件事实：88 个键只在一份记录里出现过，最长的一次性注释是整段复盘。** 199 个键里有 110 个
（55.3%）出现不超过 5 次、88 个（44.2%）只出现 1 次。这些键名本身就是每轮的临时议题：

| 键 | 唯一出现的目录 | 类型 |
| --- | --- | --- |
| `question` / `answer` / `mechanism_tests` / `real_defect` | `024007` | 一问一答式复盘 |
| `audit` | `034002` | 审计结论 |
| `variance_decomposition` | `074047` | 方差拆解 |
| `worktree_note` | `233439` | 工作树状态说明 |
| `orphan_inventory` | `234625` | 孤儿分支清点 |

也就是说"往记录里加一个新键"是这个仓表达"本轮和以前不一样"的默认手段，而没有任何东西阻止
下一个键名同义不同拼（`note` 与 `notes` 两个键就同时存在：前者 544 份、后者 118 份）。

**第四件事实：`decision` 不是枚举，12 种写法里有 11 种是自由散文。** 精确等于 `"rejected"`
的有 866 份（96.7%），其余 25 份（2.8%）读不出枚举值：

| `decision` 取值 | 份数 |
| --- | --- |
| `rejected` | 866 |
| `null` | 14 |
| `rejected (gate-inert correctness landing, no gate burned)` | 7 |
| 其余 9 种各自 1 份（`gate-inert tooling landing`、`correctness/guard landing`、`API error-envelope defect fix`、`kv-mirror row-identity correctness fix` 等） | 9 |

按 `d["decision"] == "rejected"` 过滤会漏掉这 25 份；按前缀匹配 `startswith("rejected")`
才等于 891 份、仍漏 14 份 `null`。`schema_version` 本可以救这一点，但它只写在 184 份记录里
（20.5%），其中 `1` 有 168 份、`2` 有 16 份——**同一个 `2` 版号下归档里同时存在 20 键和 34 键
两种记录**，版本号没有把键面锁住。

**第五件事实：`reason` 是 711 种不同文本，最长的一条 5323 字符；只有 78 份共用同一句话。**
887 份带 `reason` 的记录里，711 个不同取值（80.2%），695 份（78.4%）超过 200 字符，
最长 5323 字符（`104001` 那轮的整段复盘被写进了 `reason`）。出现最多的完整句子是
`release-safety record: no perf lane is open`，78 份（8.8%）——这正是最近几轮 release-safety
周期共用的那句。所以 `reason` 既当"失败原因枚举"用、又当"本轮复盘正文"用；要按原因归类，
只能按前 40 个字符切。

**第六件事实：真正的机器可读字段是 `failure_reasons`，但它只写了 614 份、14 种取值。**
614 份带 `failure_reasons` 的记录全是 JSON 数组，去重后只有 14 种组合——因为绝大多数就是
`["no_perf_variable: 本轮为 release-safety 文件记录，未构建可跑门禁的性能变量"]` 一句。
同一件事在归档里有三个字段在写：`reason`（887 份的散文）、`failure_reasons`（614 份的数组）、
`note`/`notes`（544 份与 118 份的补充说明），三者没有主从关系，也没有一份记录声明哪个是权威。

**第七件事实：键面在 896 轮里两头漂移，旧键从不退休。** 按目录名排序取三段，平均键数是
22.9（首 100）、21.8（中 100）、25.3（末 100）；只在末 50 份出现的键有 6 个
（`approval_note`、`min_perf_index`、`orphan_inventory`、`other_lane_results`、
`proposals_received`、`worktree_note`），只在首 400 份出现的键有 74 个（`timeout`、
`loadavg`、`question`、`audit` 等）。新键只加不删、旧键只停不删，这就是 199 这个数字的来历：
它是 896 轮里所有临时议题的并集，不是一份设计过的记录格式。附带一个副作用：`changed_files`
有 11 份是空数组（`000002`、`101136`、`120335`、`234625`、`235159` 等），而最长的一份列了
15 个文件——同一个字段既可以是"什么都没改"也可以是"改了十五个文件"。

**口径**：(1) 统计对象是磁盘上 `benchmarks/results/gates/*/no_gate.json` 的 896 份文件，
不含 69 份 `comparison.json`，也不含 `benchmarks/ledger/` 的行；(2) "键"只数 JSON 顶层键，
`test_suite.artifact`、`accuracy.expected` 这类嵌套键不计；(3) 覆盖率的分母固定是 896，
"34 键记录"按 `len(d) == 34` 精确匹配；(4) "首 100/中 100/末 100"按目录名的字典序切，
带 `-r2`/`-r3` 后缀的目录紧挨着它的主目录；(5) 字符长度取 JSON 解析后的 `str` 长度，
不是文件字节数；(6) `decision` 的"12 种写法"按字符串精确去重，`null` 算一种。

**这条口径抓不到什么**：(1) 只数了 `no_gate.json`，`comparison.json` 那 69 份被排除在外，
所以"归档整体键面"并没有量到；(2) 只数键名与取值形态，没有验证任何一份记录的内容是否与它
引用的产物一致——键在不在与值对不对是两件事；(3) `schema_version` 只核了取值分布，
没有把它与实际键集做交叉表，"v1 是否真的没有某个键"没有逐键验；(4) 没有按 agent 或 branch
细分，`agent1` 与 `lead` 写的记录是否键面不同未测；(5) 同一轮的多份记录（`-r2`/`-r3`）被
当成独立样本计数，重复写同一件事会不会让"共用句子"的份数虚高没有排除；(6) 没有读
`docs/` 里是否有"记录格式"的成文约定——本节只描述磁盘上发生了什么，不判断哪一种写法是
规范。

### 7.174 69 次真跑门禁的 `perf_index` 中位数是 1.008：19 次过 1.03，其中 15 次被噪声判据否掉，只有 4 次落地成版本

`benchmarks/results/gates/` 下 896 份是 `no_gate.json`（§7.173），另外 69 份是
`comparison.json`——**只有这 69 份记录了一次真跑的门禁**：每份都有 `perf_index`、4 轮的
逐轮数据、`failure_reasons`、`accuracy` 与 `duration_s`，69 个目录对应 69 个互不相同的
周期（没有 `-r2`/`-r3` 重跑）。这 69 份是本仓唯一"决策有测量支撑"的部分，所以它们的分布
比任何一轮单独的读数都更能说明门禁实际卡在哪里。

**第一件事实：`perf_index` 的分布是一个窄峰，中位数 1.0076，四分之一的门禁低于 1.0。**
把 69 个值排序：最小 0.8996、最大 1.1659、中位数 1.0076，十分位是
0.990 / 0.994 / 0.997 / 1.002 / 1.008 / 1.014 / 1.028 / 1.053 / 1.079。

| 区间 | 份数 | 占比 |
| --- | --- | --- |
| `perf_index < 1.0` | 25 | 36.2% |
| `[1.0, 1.03)` | 25 | 36.2% |
| `>= 1.03` | 19 | 27.5% |

也就是说门禁跑下来的典型结果是"跟基线打平"：44 份（63.8%）至少 1.0，但只有 19 份越过
1.03 的线；中位数离 1.03 还差 0.022。

**第二件事实：`passed: true` 只有 4 份，而且这 4 份正是 `failure_reasons` 为空的那 4 份。**
69 份里 `passed` 为 `False` 的 65 份、`True` 的 4 份；`failure_reasons` 为空数组的目录恰好
也是 `033005`、`082254`、`091641`、`172002` 四个。与 ledger 用 `run_id` 对接：
`accepted` 4 份、`rejected` 63 份、`inconclusive` 2 份——**`passed` 与 `accepted` 完全一一对应**，
门禁的"过"没有第三种解释。

**第三件事实：19 次越过 1.03 的记录里 15 次被拒，拒绝理由几乎全是时序噪声，不是性能不够。**

| 周期 | `perf_index` | 首个判据 |
| --- | --- | --- |
| `001005` | 1.0594 | `decode_b1.baseline.ttft_cv=0.098>0.08` |
| `002004` | 1.0629 | `decode_b8.candidate.ttft_cv=0.126>0.08` |
| `003246` | 1.0507 | `decode_b8_regressed:0.975` |
| `004224` | 1.0672 | `decode_b8.candidate.ttft_cv=0.118>0.08` |
| `010202` | 1.0529 | `decode_b8.candidate.ttft_cv=0.092>0.08` |
| `011837` | 1.1006 | `decode_b8.baseline.ttft_cv=0.082>0.08` |
| `013045` | 1.0694 | `decode_b8.candidate.ttft_cv=0.091>0.08` |
| `014232` | 1.0717 | `decode_b1.candidate.primary_tok_s_cv=0.101>0.08` |
| `015313` | 1.0935 | `decode_b8.baseline.ttft_cv=0.095>0.08` |
| `021313` | 1.0813 | `decode_b8.candidate.ttft_cv=0.085>0.08` |
| `030001` | 1.0795 | `decode_b8.baseline.ttft_cv=0.082>0.08` |
| `031012` | 1.0994 | `decode_b1.baseline.primary_tok_s_cv=0.080>0.08` |
| `111224` | 1.0316 | `decode_b1.baseline.ttft_cv=0.090>0.08` |
| `210135` | 1.0311 | `prefill_512.baseline.primary_tok_s_cv=0.084>0.08` |
| `215701` | 1.0609 | `decode_b8.baseline.ttft_cv=0.083>0.08` |

15 条里有 14 条的第一判据是 `*_cv > 0.08`（抖动超界），只有 1 条是 decode 吞吐回退
（`003246`；`215701` 也带一条 `decode_b8_regressed`，但它不是首条判据）。所以"过 1.03 就能合"在这 69 轮里
从未成立：**性能过线的 15 轮全部死在同一类判据上，而这 15 轮里有 5 轮的首条判据属于
baseline 侧**（`001005`、`011837`、`015313`、`030001`、`111224`）——门禁拒绝的其实是它
自己那一轮的基线噪声。

**第四件事实：判据语料一共 9 族，`perf_index` 不够是最常见的一条，抖动判据合计更多。**
按 `failure_reasons` 的字符串归类，一条记录可以命中多族：

| 判据族 | 命中份数 |
| --- | --- |
| `perf_index=<x><1.03` | 50 |
| `*.baseline.ttft_cv=...>0.08` | 25 |
| `rounds_not_consistent` | 23 |
| `decode_b1_regressed:<x>` | 15 |
| `*.candidate.ttft_cv=...>0.08` | 13 |
| `*.baseline.primary_tok_s_cv=...>0.08` | 12 |
| `*.candidate.primary_tok_s_cv=...>0.08` | 9 |
| `decode_b8_regressed:<x>` | 8 |
| `candidate_worktree_dirty` | 3 |

`rounds_not_consistent` 记的是 4 轮 `perf_index` 互相不一致，例如 `022341` 的
`1.064,0.949,1.006,0.953`——同一个候选在四轮里横跨 1.064 到 0.949，中位 1.006，比
单轮读数更接近真实。抖动类判据（ttft_cv 两族 + tok_s_cv 两族 + rounds_not_consistent）
合计 82 次命中，远多于 `perf_index` 不够的 50 次。

**第五件事实：有 3 份记录的唯一失败原因是 baseline 自己抖动。** 把只含 baseline 侧 `_cv`
判据的记录挑出来，正好 3 份：`011837`（1.1006，`decode_b8.baseline.ttft_cv=0.082>0.08`）、
`031012`（1.0994，`decode_b1.baseline.primary_tok_s_cv=0.080>0.08`）、`111224`（1.0316，
`decode_b1.baseline.ttft_cv=0.090>0.08`）。三份的候选侧没有任何一条判据。按门禁的规则它们
不该合（基线不合格，读数不可信），但把它们读成"候选被性能否掉"是错的：这里被否的是这一轮
的测量有效性。

**第六件事实：`accuracy` 在这 69 轮里一次都没当过失败原因。** 67 份的 `accuracy.cases` 是
`(12, 12)`（`exact` 与 `total` 都是 12），另 2 份没有 `accuracy` 字段；4 份 accepted 全是
12/12。所以"精度 12/12 是准入前提"在归档里成立的方式是**从未触发**——拦住候选的是
`perf_index` 与时序抖动，不是精度。这也是 12 题门禁的一个盲点：69 轮里没有一次因为它而
拒掉某个改动，说明它没有区分度，而不是它一定没问题。

**第七件事实：每轮门禁固定 4 轮、约 228 秒，11 个版本里只有 4 个来自这 69 份记录。**
69 份的 `rounds` 长度全是 4；`duration_s` 中位数 227.7 秒（最短 177.5、最长 248.3）。
`benchmarks/results/versions/index.json` 的 11 个快照按 `run_id` 对接：`v008`=`172002`、
`v009`=`082254`、`v010`=`091641`、`v011`=`033005` 这 4 个在 69 份里，`v001`–`v007` 的
`run_id`（`20261130-004831`、`011820`、`031005`、`040006`、`042006`、`044012`、`081008`）
**没有 `comparison.json`**——它们来自另一种门禁记录形态。这两批数字不可直接比：旧形态的
`perf_index` 里 `v003` 是 1.2776、`v002` 是 1.1308，都高于这 69 份的最高值 1.1659。

**口径**：(1) 统计对象是 `benchmarks/results/gates/*/comparison.json` 的 69 份文件，不含
896 份 `no_gate.json`；(2) "过线"指顶层 `perf_index >= 1.03`，不取整、不四舍五入；
(3) `failure_reasons` 是字符串数组，按子串归类，一条记录命中多族时分别计数，所以第四件
事实的合计数大于 69；(4) 与 ledger 的对接用目录名 = `run_id`，69 个目录全部能对上；
(5) "baseline 侧判据"指字符串同时含 `baseline` 与 `_cv=`；(6) 版本映射取自
`benchmarks/results/versions/index.json` 的 `run_id` 字段。

**这条口径抓不到什么**：(1) 只看了 69 份真跑记录，896 份 `no_gate` 里的"没跑"没有参与，
所以"门禁通过率"不是 4/69 而是 4/965 那种口径，本节没有算；(2) 没有重跑任何一轮去验证
`perf_index` 可复现，也没验证 `rounds_not_consistent` 的 4 轮读数是否真在同一天气下取的；
(3) 0.08 这个抖动阈值本身是否合理没有评估，只数了它拦下多少轮；(4) 只用了记录顶层的
`perf_index`、`failure_reasons`、`accuracy`、`duration_s`、`rounds`，`metrics` 与逐轮
`cases` 明细没有拆；(5) `passed` 与 `accepted` 的一一对应只按这 69 份核对，`v001`–`v007`
那种没有 `comparison.json` 的接受路径是怎么判的没有查；(6) `inconclusive` 那 2 份的
判据语料没有单独展开，它们混在 rejected 的统计里。

### 7.175 `raw.json` 的 12 个字段里只有 3 个进 `metrics`：中位数能逐位还原，真正的尾部藏在永远不会归档的 `itl` 里

§7.108 第 4 条留了一个没验的问题：「`raw.json` 单份大小几乎恒定（22901 到 23044 字节）说明它的
结构固定，但我没有验证 65 份的数组长度是否都相等」。本节把这个洞补上，并回答一个更值钱的问题：
**这层原始读数里到底有多少信息活到了判据那一侧。**

**1）形状：65 份 × 2 侧 × 3 案 × 8 样本 = 3120 份样本，只有一种字段签名。**
`raw.json` 由 `scripts/run_gate.py:716` 在门禁收尾时一次写出，顶层只有 `baseline` 与 `candidate`
两个键（§7.108 已记），每个键下是 `decode_b8`/`decode_b1`/`prefill_512` 三条负载，每条负载是
**8 个样本的列表**——65 份里**没有一份**不是 8，`samples: 6` 那种旧口径（§7.27 里的 `010008`、
`20261130-004831`）在这层里一份都没有：前者的测量写在 `010008/comparison_attempt1.json` 与
`comparison_attempt2.json` 里、那个目录没有 `raw.json`，后者不在 `gates/` 下。逐份数下来 3120 份样本的
键签名**只有一种**，就是 `benchmarks/bench_gate.py:188-200` 返回的 12 个字段：
`wall_s`、`out_tokens`、`out_tok_s`、`decode_tok_s`、`ttft_p50_ms`、`ttft_p99_ms`、`itl_p50_ms`、
`itl_p99_ms`、`tpot_p50_ms`、`e2e_p50_ms`、`cpu_util`、`peak_rss_mb`。

这条形状本来就是被钉住的：`scripts/check_evidence.py:12767` 的 `A146_SAMPLE_FIELDS` 要求每份样本
正好这 12 个字段，`:12772` 的 `A146_PREFILL_NULLS` 要求 `prefill_512` 恰好空 4 个。实测这两个集合
在 3120 份样本上全绿：`null` 只出现 4160 次，全部是 `prefill_512` 的 4 个字段各 1040 次
（`decode_tok_s`/`itl_p50_ms`/`itl_p99_ms`/`tpot_p50_ms`），`decode_b1` 与 `decode_b8` 的 2080 份
样本里 **0 个 null**。`decode_tok_s` 那 1040 个 null 是结构性的，不是缺测：`prefill_512` 的
`max_tokens` 是 1（`benchmarks/bench_gate.py:245`），而解码吞吐算的是
`decode_tokens = n_out - len(seqs)`（`:186`），1 条请求 1 个 token 就是 0，`:192` 于是给 `None`。
换句话说：**`null` 在这层里表达"这个用例没有解码段"，不是"这次没测到"。**

**2）`metrics` 是 `raw` 的纯派生，能让中位数逐位还原。**
`scripts/run_gate.py:708-714` 把每条负载的**全部**样本交给 `collect()`（`:298-321`），后者取
`median(out_tok_s)`、`median(decode_tok_s)`、`median(ttft_p50_ms)`，`primary_tok_s` 优先取
`decode_tok_s`（`:310`），`samples` 是 `len(primary)`（`:320`）。逐份回读的结论是：65 份的
390 个（案, 侧）块里，`out_tok_s`、`primary_tok_s`、`primary_tok_s_cv`、`samples` **全部与
`comparison.json` 里的值逐位相等**——`390/390` 命中，`0` 个差一浮点末位。这里用的是 `==` 而不是
容差比较：同一批 8 个读数、同一个 `statistics.median`，没有第二次采样，所以本来就是同一个数。
因此**原始层不携带额外判据**：凡是从 `metrics` 能读到的，`raw` 只多给了样本个体，不多给结论。

**3）12 个字段里只有 3 个活到 `comparison.json`，8 个在判据侧一次都没出现。**
进 `metrics` 的只有 `out_tok_s`、`decode_tok_s`、`ttft_p50_ms` 三个（其余 5 个键是派生量或计数）。
剩下 8 个字段——`wall_s`、`out_tokens`、`itl_p50_ms`、`itl_p99_ms`、`tpot_p50_ms`、`e2e_p50_ms`、
`cpu_util`、`peak_rss_mb`——在 69 份 `comparison.json` 里检索**各 0 次**，在 `benchmarks/ledger/`
的 1000 余行里也只有 3 行文本提到过它们（`034003` 的 `reason` 在讲 A146 的字段表、`110009` 的
`notes` 在讲 gemm 墙、`120046` 的 `reason` 在讲 A194 的利用率区间），**没有一行把它们当判据**。
门禁的判定只看三个比值：`case_ratio()` 对 decode 两例用 `cand/base` 的 `primary_tok_s`、对
`prefill_512` 用 `base/cand` 的 `ttft_p50_ms`（`scripts/run_gate.py:451-454`），然后三者的几何平均
（`:416-422`）。也就是说：**一个样本里 12 个数，只有 2 个数（`primary_tok_s`/`ttft_p50_ms`）
会被判据看见，而这 2 个数又只以中位数的形式被看见。**

**4）被丢掉的那 8 个字段里，有一个是结构性地无效，有一批是真的信息。**
- `ttft_p99_ms` 在 **3120/3120** 份样本里**恰好等于** `ttft_p50_ms`。原因不是"没有尾延迟"，而是
  `bench_gate.py:171` 的 `ttfts` 是"每条序列首个 token 的时间减去 `start`"，而一个批的预填在同一步
  里完成（§7.155/§7.156 的批内合并），8 条序列的首 token 落在同一个 `time.perf_counter()` 读数上，
  于是 `:193` 的中位数与 `:194` 的 `max` 是同一个数。**在 batch ≤ 8 这个量级上，`ttft` 的"尾部"
  这个字段没有信息量**，它既不能当噪声指标也不能当体感指标——真正区分快慢的是跨轮次的中位数漂移。
- 真正的尾部在 `itl` 里，而它 100% 不进归档：2080 份解码样本（`decode_b1` 与 `decode_b8` 各 1040）
  的 `itl_p99_ms/itl_p50_ms` 中位数 **1.026**，其中 **198 份超过 1.1**，最大 **1.421**——最坏的一步
  停顿比中位数慢四成。这些样本全部躺在 `gates/<run>/raw.json` 里，而门禁否掉一轮时能引用的只有
  `failure_reasons` 的字符串。
- `cpu_util` 的中位数在三个用例上**恒为 0.25**（`bench_gate.py:199` 的分母是 `os.cpu_count()`，
  这台机 32 核、引擎 8 线程，`0.25` 就是"8/32 核跑满"），只有 `prefill_512` 冲到过 **0.751**。
  所以这个字段能证明"线程数用满了"，却不能证明利用率；它 0 次进归档，也就没人能从归档里复核这一点。
- `peak_rss_mb` 区间 **4279.6–7191.0 MB**（中位 4654.3–4780.1），跨度接近 1.7 倍，全部不在判据侧。

**5）字节账与 §7.108 对得上。** 65 份 `raw.json` 合计 **1493245** 字节，单份 22901 到 23044 字节，
与 §7.108 记的数字一致——而这一层占 `gates/` 全量的一成以上（§7.108 的字节账），却只覆盖 69 个
目录里的 65 个：**证据最密的那一层，恰好是最没有判据权的那一层。**

**口径。** ①文件数口径是"目录里存在 `raw.json`"（65 份），不是"跑过门禁的轮次"（69 份 comparison）；
差额 4 个目录（`021313`、`022341`、`023149`、`045005`）只有 `comparison.json` 与 `accuracy.json`
（`045005` 另有 `gate.json`/`pytest.json`），四份全部 `passed: false`，本节不解释它们为什么没写 `raw`。
②样本数口径是每（案, 侧）8 个，等于 `config.reps=1` × `config.rounds=4` × 每轮 2 次通过（ABBA 两次
采样），与 §7.108 记的排布一致；3120 = 65 × 2 × 3 × 8。③"中位数还原"用的是**全 8 个样本**的中位数，
不是逐轮中位数的中位数（§7.53 已证这两者不是一回事）。④`null` 口径只数字段值为 `None`，不把 `0`
或 `0.0` 算进去（本层里没有 0 值样本：`collect()` 只收 `finite(v) and v > 0`，`run_gate.py:307-309`）。
⑤`itl` 尾部口径只覆盖 `decode_b1`/`decode_b8` 的 2080 份样本，`prefill_512` 的 1040 份没有 `itl`。
⑥`cpu_util` 的分母是 `os.cpu_count()`（宿主机核数），不是 cgroup 配额，所以"0.25"不等于"用了四分之一的
配额"。

**这条口径抓不到什么。**

1. 我没有把 4 个"有 comparison 无 raw"的目录打开解释原因（§7.108 的第 1 条同样留白），也没有核对
   它们的 `metrics` 是不是从别的路径写出来的——虽然它们 `samples` 同样是 8。
2. 我没有建立 `raw` 的 8 个样本与 `rounds` 四行之间的**行级对应**：哪两个样本进了第 1 轮、哪两个进了
   第 4 轮，只能从 `run_gate.py:696-697` 的 `[-2 * args.reps:]` 窗口推，没法从产物直接读出。
3. `cpu_util` 我没有和 cgroup 的 `cpu.max` 对账（§7.169 才对的是内存头寸），所以"8/32 核"只是
   `os.cpu_count()` 口径下的读数，不是配额口径下的利用率。
4. `itl` 尾部我没有和任何判据关联：198 份超 1.1 的样本里有多少落在被否掉的轮次里、有多少落在通过的
   4 次里，本节没查——`itl` 根本不进 `comparison.json`，要做这个对照得先回到 `raw`。
5. 只有 `metrics` 没有 `comparison.json` 的那 2 个目录（§7.108 第 5 条）我没有查，它们的 `raw` 是否
   存在、样本数是否也是 8，本节的口径覆盖不到。
6. A146 我只验了"当前 65 份全绿"，没有验它在 `samples: 6` 的旧口径下会怎么判——那两行没有 `raw.json`，
   所以这条 arm 在历史上是否曾经红过，从产物里看不出来。

一句话：写 `raw.json` 就说"原始样本层，每（案, 侧）8 个读数、12 个字段、`prefill_512` 空 4 个"；
写 `metrics` 就说"它是 `raw` 的纯派生，中位数与 cv 能逐位还原"；写"尾延迟"必须说清是 `ttft` 还是
`itl`——`ttft` 的 p99 在这层里恒等于 p50，而 `itl` 的尾部 100% 不进归档。

### 7.176 11 个版本快照各装 6 个文件，91.3% 的体积是一份会重算的看板；`ledger.jsonl` 其实是单个 pretty JSON 的逐字节拷贝

`benchmarks/results/versions/v001`–`v011` 是"发版了"这件事在树里留下的唯一实体（§7.141 读的是
`PERF_TREND.md` 那一层，§7.53 用的是快照里的 `cases`）。本节把 11 个目录逐份打开，问三个问题：
**每个快照装了什么、它能不能自己证明自己、以及这些字节里有多少是可复算的派生物。**

**1）形状：11 个目录、6 个文件、文件名集合完全一致。**
逐份 `listdir` 的结果是 **11/11 都是同一组 6 个名字**：`manifest.json`、`ledger.jsonl`、`metrics.csv`、
`trend.json`、`dashboard.html`、`README.md`。11 个目录合计 **3259755** 字节，最大的 v011 是 961032，
最小的 v001 是 38906。体积构成极不均匀：`dashboard.html` 合计 2975202 字节，占 **91.3%**；
`trend.json` 合计 163257 字节，占 5.0%；两样加起来 96.3%，剩下 6 个键里真正的记录只有几千字节。
单份看更极端：v011 的 dashboard 是 891611，占该目录的 **92.8%**。而这份看板是派生物——它由
`prelease_publish.py` 从 ledger 与 trend 重算（§7.132 记过每轮重写 2.39 MB 的看板），
**不是一手证据**。

**2）`ledger.jsonl` 名字叫 jsonl，内容是单个 pretty JSON 的逐字节拷贝。**
第一次按行解析会直接炸：文件第 1 行是 `{`，第 2 行是 `  "schema_version": 1,`——它是
`json.dumps(indent=2)` 的形状，不是"每行一条记录"。所以按行数得到的 204（v001）、228（v002–v007）、
327（v008）、331（v009–v010）、343（v011）**不是记录数，是同一份 dict 的排版行数**；每份文件里
**只有 1 条记录**。这条能判死：11 份的 `sha256` 与 `benchmarks/ledger/<run_id>.json` **11/11 完全相同**，
一个字节都没改——README 里写的"逐字节拷贝，未加工"是真的，只是文件名会诱导人按行读。
把这份文件当"当时的账本全量"也是错的：v011 的 `cycle` 是 316，而今天的 `benchmarks/ledger/` 已有
1005 行——快照存的是**那一轮的那一行**，不是那一天的账本。

**3）自证链是闭合的：`index.json` ↔ `manifest.json` ↔ `metrics.csv` ↔ `cumulative`。**
- `manifest.json` 有 22 个键，11 份的 `run_id`/`cycle`/`perf_index`/`cumulative` 与
  `index.json` 的对应条目 **11/11 逐位相等**（用 `==` 比 float，不是容差）。
- `metrics.csv` 是 3 行数据（`decode_b1`/`decode_b8`/`prefill_512`）+ 表头
  `case,label,unit,baseline,candidate,ratio_vs_baseline,note`，比率列是 4 位小数舍入。把这 3 个舍入值
  取几何平均，与 `manifest.perf_index` 的相对差在 **1e-4 以内**，11 份全部通过——即"看板上的三个数
  能反推出这一个数"，但只能到 4 位小数。
- **`cumulative` 是 11 个 `perf_index` 的连乘，不是端到端实测**：我把 11 个数按顺序连乘，与 v011 存的
  `cumulative` **逐位相同**（`==` 成立）；再从 v001 开始逐版累积，每一版的中间值与它自己 manifest 里
  存的值 **11/11 相等**。所以"累计 2.837×"这条链在算术上是自洽的——它是 11 次同轮 ABBA 比值的乘积，
  README 自己也写明"非端到端 A/B；端点实测 2.01×"，两者不是同一件事。

**4）两处该被追的措辞：`8 版` 与 `cv_max` 的单位。**
- README 的 27 行是模板：v001 与 v011 逐行 diff 只有 **26 行**不同（几乎全在数字与路径上）。
  但模板句在 v009 换了：v001–v008 写"累计加速：**X×**"（1.097、1.240、1.585、1.675、1.753、1.955、
  2.024、2.112），v009–v011 改写成"累计 accepted 轮几何链乘（非端到端）：**2.837×**——**8 版**逐轮
  同轮 ABBA 比值连乘"。**"8 版"是写死在模板里的**：v009 那一版已经有 9 个版本、v011 有 11 个，
  而 2.837 这个数恰好等于 **11** 个数连乘（上一段验过）。引用这句话时不能把"8 版"当事实。
- `manifest.cv_max` 的单位是**百分数**（v001 2.56 … v011 7.58），而门禁的阈值是 `max_cv: 0.08`
  这个**小数**。同一个量两种单位并存，读者极易把它读成"7.58 < 0.08 所以很稳"或反之。更要紧的是
  v002（`011820`）的 `cv_max` 是 **12.8**，按今天的 8% 判据这一轮该被否——而它的账本行
  `decision: accepted`、`failure_reasons: []`、`rounds: null`。这不是坏账，是**时代差**：
  那一轮的一致性判据还没生效（§7.26 记过 `rounds` 为空的那些行），所以 `cv_max` 必须与同一行的
  `rounds`/`failure_reasons` 一起读，不能跨时代比较。

**5）增长曲线。** `dashboard.html` 从 30117（v001）长到 891611（v011），**29.6 倍**；`trend.json`
从 314 长到 56428；`ledger.jsonl` 从 5841 长到 10218（这条只是 ledger 行本身变长：v001 的
`reason` 短、v011 的 `notes` 长）。也就是说：**快照体积的增长几乎全部来自"把历史重画一遍"，
而不是来自新增证据**——11 个目录里有 10 个在重复存一份更早版本的看板。

**口径。** ①文件数口径是 `listdir` 到的普通文件，6 个名字；不含目录，也不含 `index.json`（它在上一级）。
②"逐字节"用 `sha256` 比对 11 份 `ledger.jsonl` 与 `benchmarks/ledger/<run_id>.json`，不是比大小。
③`cumulative` 的算术核验用 Python `float` 连乘（从左到右），与存档值用 `==` 比较；这不是"端到端
加速"，README 明写端点实测 2.01×。
④`cv_max` 口径是百分数，来源是 manifest 字段原值；阈值 0.08 是 `config.max_cv` 的小数口径。
⑤`metrics.csv` 的几何平均只到 4 位小数舍入，容差取相对 `1e-4`。
⑥体积口径是 `os.path.getsize` 求和，只算快照目录内的 6 个文件，不含 git 对象与压缩。

**这条口径抓不到什么。**

1. `dashboard.html` 内嵌的数据是否与同目录的 `trend.json`/`ledger.jsonl` 一致，我没有解包比对——
   本节只说它是派生物、占 92.8%，没说它抄对了。
2. 11 份 README 我只比了行数（都是 27）与逐行 diff 的条数（26），**没有判断哪一份的正文与当期事实
   相符**；"8 版"这条是模板句，但我没有回溯它在 v009 之前是否也曾写对过。
3. v002 的 `cv_max: 12.8` 为什么能 accepted，我只凭同一行 `rounds: null`、`failure_reasons: []`
   推断是"判据尚未生效"，没有去读当时的 `run_gate.py` 版本确认。
4. 我没有验证 `prelease_publish.py` 重算看板是否**幂等**：同一份 ledger+trend 跑两次是否出同一字节，
   所以"91.3% 是派生物"不等于"91.3% 可丢弃"。
5. 快照与 `benchmarks/results/gates/<run>/` 的归档之间没有做对照：同一次 accepted 轮的
   `comparison.json` 是否被快照引用，本节没查。
6. `index.json` 的 `updated_at` 与 v011 的 `created_at` 相差 2 秒，我没有验证这是同一个发布动作的
   两个时间戳，还是两次写盘。

一句话：写"某个版本"就引 `versions/vNNN/manifest.json`（22 键、自洽）；写"累计加速"必须说明是
**11 个同轮比值的连乘**、不是端到端；写"账本"别引用快照里的 `ledger.jsonl`——它是**一行**的
逐字节拷贝，不是那一天的账本，而且它虽名 `jsonl` 却是单个 pretty JSON。

### 7.177 30 份早期 `gate.json` 是唯一带"裁决散文"的一层：65 个键里 28 个在 `no_gate` 里彻底消失，18.2% 的字节是理由

§7.173 数的是 `no_gate.json` 那一代的键面（896 份、199 键），§7.108 数的是三种产物的**文件数**。
夹在中间的还有一代更长、更啰嗦、也更没人读的记录：`gate.json`。它只存在 30 份，
**是这三种记录里唯一把"为什么没通过"写成句子的那一层**。

**1）形状：30 份、65 个键、只有 14 个全勤。**
`benchmarks/results/gates/*/gate.json` 共 **30 份**，最早的目录是 `045005`，最晚的是 `231304`——
此后再没出现过这种文件（`231304` 之后的门禁一律写 `no_gate.json`/`comparison.json`）。30 份合计
**65 个不同的顶层键**（对照：896 份 `no_gate` 是 199 个键），但**只有 14 个键 30 份全有**；
单份的键数从 **24** 到 **36**，中位数 27。也就是说：**这一代连"键面"都没统一**，读者必须先看
是哪几份、哪一年写的，才知道某个键在不在。键数最少的 `060435`（24 键）与最多的 `210135`/
`212458`/`215701`（各 36 键）之间差 12 个键——它们描述同一个门禁动作。

**2）28 个键在 `no_gate` 里彻底消失，消失的正好是"理由"那一半。**
把 65 个键与 199 个 `no_gate` 键求差，有 **28 个键只在这 30 份里出现过**，其中最要紧的是：
`why_not_accepted`（12 份）、`b1_basis`（7）、`prefill_basis`（9）、`defect_measured`（6）、
`round_details`（6）、`errata`（10）、`harness_finding`（10）、`cycle_notes`（10）、`deferred_next`（9）、
`repo_state`（5）、`perf`/`pytest`/`commit`/`timed_path_evidence`（各 17）。
换句话说：**`no_gate` 那一代保留了"判了什么"，丢掉了"为什么这么判"**。想读一段"这一轮其实测到了
什么、为什么按 1.03 的线还是不过、下一轮该动哪"，只能回这 30 份里找——而它们只覆盖了 30 个门禁轮次。

**3）散文的体量可以量：18.2% 的字节是解释，不是数据。**
30 份合计 273852 个字符，其中 8 个"写句子"的字段占 **49794 个字符（18.2%）**：
`reason` 16782、`one_variable` 12122、`why_not_accepted` 7162、`base_sha_note` 4379、
`b8_basis` 3762、`prefill_basis` 2714、`b1_basis` 2075、`defect_measured` 798。单条最长的
`one_variable` 是 `231304` 的那条"把 226 个散落的匿名映射并成一块 2 MiB 大页支撑的连续映射"——
它不是一句变量声明，是一段实验设计说明。**这层的价值不在数值，而在这些句子里**；而 `no_gate`
结构里没有它们的位置。

**4）数值侧则完全对得上：30/30 与同目录的 `comparison.json` 一致。**
这 30 个目录**全部**也有 `comparison.json`（不是"有 gate 没 comparison"的那种），逐份对照的结果是：
- `gate.json.perf_index` 与 `comparison.json.perf_index` 的差**全部小于 5e-7**（30/30；唯一的"差"
  是 `045005` 自己把值四舍五入到 6 位小数，而 `comparison.json` 存的是全精度）。
- `decision`/`passed` 两个字段与 `comparison.passed` 的语义**30/30 一致**：28 份 `rejected`（`passed: false`）、
  2 份 `passed`（`082254`、`091641`）——而这 2 份恰好就是 `versions/v009` 与 `v010` 的来源轮次
  （§7.176 的 index 里 `run_id` 一一对应）。**也就是说：这一代 30 轮里只落地了 2 个版本，通过率 6.7%。**
- 13 份带 `b8_tok_s` 的，与 `comparison.metrics.decode_b8.candidate.primary_tok_s` 的相对差
  **13/13 都小于 1e-4**（最大约 6e-07），即这个手写字段不是估的，是从同一批样本抄的。

**5）口径要跟着代际走。** 同一件事在三个文件里叫三个名字：`gate.json` 的 `perf_index`、
`comparison.json` 的 `perf_index`、`no_gate.json` 的 `perf_index`——前两者是实测，后者基本是占位：
896 份 `no_gate` 里 **866 份写 `1.0`、9 份 `null`、23 份根本没有这个键**，剩下的 2 份是 `0.99999`
级别的近似值（不是真跑的比值）。所以"某轮 perf_index 是多少"这句话，先要问是哪一代的记录：
`gate.json`/`comparison.json` 能给真值，`no_gate.json` 只能给占位。

**口径。** ①文件数口径是 `gates/*/gate.json` 的普通文件计数（30），不含同目录的
`comparison.json`（30 份，一一对应）；②键面口径是"该文件顶层键的并集"（65），不是"每份都有的键"（14）；
③"只在 gate 里出现"是与 896 份 `no_gate.json` 的顶层键求差，**不含 `comparison.json` 的 18 个键**；
④字符数用 `len(json.dumps(..., ensure_ascii=False))`，中文按 1 字符算，不是字节；⑤散文占比的分母是
30 份文件序列化后的总字符数（273852），分子是 8 个指定字段的字符串长度之和；
⑥`b8_tok_s` 的相对差用 `|手写值 - comparison 值| / comparison 值`，不是绝对差。

**这条口径抓不到什么。**

1. 我没有读那 28 个"消失的键"的**内容**做主题归类——只能说它们消失了、体量多大，不能说
   `errata`/`harness_finding` 具体记了哪几类问题。
2. `gate.json` 的 `why_not_accepted` 只有 12 份有（不是 30 份都有），所以"散文层"本身也不均匀；
   哪 18 份没写理由、是漏写还是当时不需要写，本节没查。
3. 30 份与 `comparison.json` 的一致性只比了 `perf_index`/`decision`/`passed`/`b8_tok_s` 四个量，
   `round_details` 与 `rounds` 的逐轮比值没有逐项对账（§7.108 已验过 `comparison.rounds` 的排布）。
4. `231304` 之后为什么不再写 `gate.json`，我只能从"最晚一份是它"推断是代际切换，没有在
   `scripts/` 里找到删除该写法的提交点。
5. 通过率 6.7% 只是这 30 轮的比值，不能外推到 896 份 `no_gate` 那一代（那一代的 `passed` 多为
   `false` 或缺失，§7.173 记过 `decision` 有 12 种写法）。
6. 我没有核对这些手写字段里提到的数字（如 `226` 个匿名映射、`2 MiB` 大页）是否与引擎实测一致——
   本节只验了 `perf_index`/`b8_tok_s` 两处抄写，其余散文中的数值一律未复核。

一句话：写"某轮的 perf_index/通过与否"引 `comparison.json` 或 `gate.json`（两者 30/30 一致）；
写"为什么没通过、下一轮动什么"只能引这 30 份 `gate.json` 的散文字段；写 `no_gate.json` 的
`perf_index` 必须说明它是占位值（866/896 是 `1.0`），不是实测。

### 7.178 `summary.csv` 的 20 行里 14 行不是任何一轮跑出来的行：`median_row` 在双轮点上逐列取大

§7.175 数的是门禁目录里的 `raw.json`（每个门禁轮次的采样表），§7.177 数的是门禁目录里的
`gate.json` 散文层。这两节都在 `benchmarks/results/gates/` 之下。`benchmarks/results/raw/` 是另一层：
它不归门禁管，是 `bench_cpu.py` 手工跑一次核心场景留下的 34 份 trace，再由 `summary.csv` 汇总、
`make_report.py` 渲染成 `RESULTS.md`——**README 里那几个"实测上限"数字的源头在这里**。
这层的原始记录是干净的，问题出在"从 34 份 trace 到 20 行表格"的那一步。

**1）形状：34 份 trace、20 个点、14 个点跑了两轮。**
`benchmarks/results/raw/*.jsonl` 共 **34 份**，合计 **349144 字节**。每份文件的行结构在 **34/34** 上一致：
第 1 行是 `type: summary`，中间 `batch` 行是 `type: request`（一行一个请求），最后 1 行是
`type: steps`；于是"行数 = `batch` + 2"在 34/34 上成立。summary 的键并集是 **28 个**，其中
**27 个 34 份全有**，唯一的例外是 `reps`：**32 份有**（28 份写 2、4 份写 1），`S9_C1`/`S9_C8` 两份没有。
文件名按 `S<场景>_B<批>_L<输入长>_out<输出长>_T<线程>_r<轮次>` 编码，`S9` 两份只有 `_C<并发>`，
得从载荷里的 `batch` 补出批大小。

`summary.csv` 是 **20 行**（不含表头）× 26 列。按"场景 + 批 + 输入长 + 输出长 + 线程"五元组归并，
34 份 trace 恰好落成 **20 个点**：**14 个点有两轮**（`r0`/`r1` 各一份），**6 个点只有一轮**
（`S6on`、`S6off`、`S8_B8`、`S8_B32` 各一份，加上 `S9` 的两份）。

**2）代码：每一轮各写一份 trace，表格拿的是 `median_row` 的返回值。**
`_point()` 里 `for rep in range(reps)`（`benchmarks/bench_cpu.py:661`）每跑完一轮就
`write_raw(...)`（`:683`），文件名由 `_slug(row, rep)` 拼（`:638-640`）——**所以一份 trace 就是一轮的数字，
不是多轮的中位数**；`reps` 只是被当标签抄进每一行（`:683` 的 `dict(row, reps=reps)`）。
循环结束后才 `median = median_row(rows)`（`:684`）并 `write_summary(..., [median], append=True)`（`:685`）。
`--reps` 的帮助串写的是"repetitions per point (median reported)"（`:1242`），这句话对**表格**成立，
对**trace** 不成立。

而 `median_row` 取的是 `values[len(values) // 2]`（`:634`）——排序后取**下标为 `n // 2` 的那一个**。
两轮时 `n // 2 == 1`，即**两轮里较大的那个**：这不是中位数（两轮的中位数是两点均值），
是逐列的**最大值**。再叠加 `LABEL_COLUMNS`（`:616-621`）跳过标签列、`round(..., 3)`（`:634`）
把值写成 3 位小数，而 `summarize()` 里逐字段是 `_round`（`:438-439`，默认 2 位）。

**3）实测：20 行 × 26 列，每一个非空数值格都能在它那一对 trace 里找到原值。**
按五元组把每行 csv 对回它的 trace，逐格比对：**0 处对不上**——每个数字都等于某一轮的同一个字段
（没有一格是跨轮平均出来的）。再只看 14 个双轮点的 13 个数值列（`peak_rss_mb` 与 `kv_usage_peak`
两轮相等，计 tie）：**182/182 全部等于两轮中的较大值，一次也不是较小值、一次也不是均值**。

单看每一列的"赢家"是哪一轮，方向非常整齐：

| 列 | 取 r0 | 取 r1 | 两轮相等 |
| --- | --- | --- | --- |
| `ttft_p50_ms` / `ttft_p99_ms` | 13 | 1 | 0 |
| `itl_p50_ms` | 7 | 7 | 0 |
| `itl_p99_ms` | 6 | 8 | 0 |
| `tpot_p50_ms` | 8 | 6 | 0 |
| `e2e_p50_ms` / `e2e_p99_ms` | 12 | 2 | 0 |
| `out_tok_s` / `total_tok_s` | 2 | 12 | 0 |
| `req_s` | 2 | 9 | 3 |
| `cpu_util` | 8 | 4 | 2 |
| `peak_rss_mb` / `kv_usage_peak` | 0 | 0 | 14 |

**延迟列 14 次里 13 次取的是慢的那一轮，吞吐列 14 次里 12 次取的是快的那一轮。**
两者在同一次取大里同时发生，于是**14 个双轮点没有一行对应任何一次真实运行**：14/14 的点都至少
有一列来自 `r0`、另一列来自 `r1`（混合 14/14）。表上那一行既比真实运行悲观（延迟），
又比真实运行乐观（吞吐）。

**4）后果可以直接算：这一行自己的 `wall_s` 撑不起它自己的 `out_tok_s`。**
一次运行的输出 token 数是 `batch × output_len`，`out_tok_s` 又是"输出 token / `wall_s`"
（`benchmarks/bench_cpu.py:486`）。所以 `out_tok_s × wall_s` 必须回到 `batch × output_len`。
拿 20 行逐一乘：**14 行偏离超过 0.5%**，而且**恰好就是那 14 个双轮点**；6 个单轮点全部
偏在 0.1% 以内。偏得最狠的几行：

- `S3 / B=1 / L=2048`：`4.04 × 11.649 = 47.06` 个 token，而实际只有 **32** 个 → **+47.1%**；
- `S1 / B=8 / T=8`：`32.54 × 9.697 = 315.54`，实际 256 → **+23.3%**；
- `S2 / B=16`：`42.28 × 13.718 = 580.00`，实际 512 → **+13.3%**；
- `S1 / B=1 / T=32`：`4.10 × 8.817 = 36.15`，实际 32 → **+13.0%**。

`RESULTS.md` 的结论摘要第一条"decode 吞吐上限（实测）`42.3 tok/s`"（`benchmarks/results/RESULTS.md:8`）
取的正是 `S2 / B=16` 那一行；`make_report.py` 按 `out_tok_s` 取最大值（`benchmarks/make_report.py:585-589`）。
**也就是说：被当作"实测上限"的那个数，来自一行比它自己的墙钟时间多出 13.3% token 的记录。**
单流那条 `5.5 tok/s`（`:9`，同一行的 `5.52`）与 `ITL p50 181.28 ms`（`:11`）也都出自双轮点的合成行；
只有前缀缓存那组 `3,849 → 467 ms`（`:12`）来自 `S6off`/`S6on` 两个单轮点，是真实运行。

**5）同一代记录里，"有没有证人"是可以逐列数的。**
26 列里，**14 列**被门禁臂逐字段比过：`scenario`/`batch`/`prompt_len`/`output_len`/`threads`
（A189 从文件名反解，`scripts/check_evidence.py:16572`）、`model`/`dtype`/`device`（A190 对版本清单的
`contract` 块，`:16656`）、`n_requests`/`prompt_len`/`output_len`/`out_tok_s`/`total_tok_s`/`req_s`
（A185 从 trace 自己的 request 行重算，`:16145`）。`ttft_p50_ms`/`e2e_p50_ms` 也在 A185 里，但只是
"落在 min..max 之间"的夹逼，不是等值。`wall_s` 只被当分母用，另有一个上界（A186 要求
Σ`step_ms` ≤ `wall_s`×1000，`:16254`）。**剩下 11 列没有任何重算**：`ttft_p99_ms`、`itl_p50_ms`、
`itl_p99_ms`、`tpot_p50_ms`、`e2e_p99_ms` 五个百分位，加上 `cpu_util`、`peak_rss_mb`、
`kv_usage_peak`、`preemptions` 四个资源/计数列，以及 `tier`、`status` 两个标签列。

更关键的是**这六条臂每条只读单份 trace 的内部**（A185 摘要对请求、A186 步对步、A187 请求对
inter-token、A188 时间线对请求、A189 名字对摘要、A190 摘要对环境）。**`raw → summary.csv` 这一步
没有臂**：A88 只做 `summary.csv → RESULTS.md` 的重渲染（`:9182`；读取入口
`benchmarks/make_report.py:54`）。所以"表格里这一行是不是某一轮跑出来的"这件事，
在 26 列里有 11 列连"有没有人看"都是否，而"这一行整体是否真实存在过"这件事没有任何臂在问。

顺带一个结构性观察：18 行有 `ttft` 值，其中 **17 行 `ttft_p50_ms == ttft_p99_ms`**——同批请求共享
同一个 prefill 步，每个请求的首 token 延迟本就相同；唯一不等的是 `S8 / B=32`（37630.01 对 69443.43），
那是唯一一个准入分波次到达的点。所以这两个百分位在这份表里不是两个统计量，多数时候是同一个数印了两遍。

**口径。** ①文件数口径是 `benchmarks/results/raw/*.jsonl` 的普通文件计数（34），合计字节用
`os.path.getsize` 求和；②表格行数是 `csv.DictReader` 读出的数据行（20，不含表头）；
③"点"是 `(scenario, batch, prompt_len, output_len, threads)` 五元组，`S9` 两份按载荷里的 `batch`
补成 `C1`/`C8` 两个点；④"逐列取大"只在 13 个数值列上比，`peak_rss_mb`/`kv_usage_peak` 两轮相等
故计入 tie；⑤"偏离"是 `(out_tok_s × wall_s − batch × output_len) / (batch × output_len)`，
阈值 0.5%（避开两位小数的舍入）；⑥"被复算的列"只数真的从 trace 自身记录重算并比较的键，
不含臂里出现过的字符串、也不含只被当分母的 `wall_s`。

**这条口径抓不到什么。**

1. 我**没有**独立重算那 5 个百分位（`ttft_p99_ms`、`itl_p50_ms`、`itl_p99_ms`、`tpot_p50_ms`、
   `e2e_p99_ms`）是否等于 nearest-rank 的真实值——本节只证明没有臂在看它们，不证明它们算错了。
2. `peak_rss_mb`/`kv_usage_peak` 两轮 14/14 相等，可能是采样峰值本身粗糙（进程峰值不随重复变化），
   也可能是抄写；我没有回 `/proc` 采样器那边确认这两个数是每轮实测还是复用了同一个值。
3. `summary.csv` 是 `append=True` 累积的，只在 `--fresh` 时截断。盘上这份有 20 行，历史上被覆盖过
   多少轮、丢了多少行，本节没查（34 份 trace 与 20 行之间只差在"双轮点合并"，没有孤儿 trace，
   但这只能说明当前这一代是自洽的）。
4. `S9` 两行的 `ttft`/`itl`/`tpot` 五列为空，所以 182 次比较里不含它们；HTTP 路径为什么没有
   per-request 首 token 延迟、是没采还是没写，本节没进 `api_server.py` 追。
5. "`raw → csv` 没有臂"是通读 `scripts/check_evidence.py` 里那六条臂的结论，不排除仓库外的脚本
   或人工对过账；也不能推出"这 20 行一定错"——单轮那 6 行就是真实运行。
6. 我没有验证 `RESULTS.md` 里其余表格（第 47 行的线程扫描表、第 77 行的长 prompt 表）分别引的是哪一行，
   只核了结论摘要里点名的三个数；表内其余数字是否同样来自合成行未逐格追。

一句话：引 `summary.csv` 的双轮行（`S1`/`S2`/`S3` 三组）时必须说明它是**两轮逐列取大拼出来的一行**，
与它自己的 `wall_s` 不一致（最多 +47.1%），不是任何一次运行的结果；引 `S6on`/`S6off`/`S8`/`S9`
这 6 个单轮行可以直接当实测。要"某一轮的原始数字"，去 `benchmarks/results/raw/` 拿带 `_r0`/`_r1`
的那份 trace，那里才有逐轮的 `request` 与 `steps`。

### 7.179 11 个版本快照的账往下数四层全对，第五层只剩 4 份：`gates/<run_id>/` 只覆盖 v008–v011

§7.176 量的是 11 个版本快照**内部**的 6 个文件（`manifest.json`、`ledger.jsonl`、`metrics.csv`、
`trend.json`、`README.md`、`dashboard.html`），比的是"快照与 `index.json` 对不对得上"。本届问题更外一层：
**一个版本号往下追，追到"哪一轮门禁、哪一份产物"时，链还在不在。**

**1）前四层：11/11 全部对得上。**
`benchmarks/results/versions/index.json` 的 `versions` 数组有 11 条，每条 **9 个键**
（`version`/`run_id`/`created_at`/`cycle`/`perf_index`/`cumulative`/`candidate_sha`/`proposal_id`/`cases`），
11 条一个不缺。每个版本目录里的 `manifest.json` 与 `ledger.jsonl`（单条记录）都写同一个 `run_id`，
`perf_index` 三处（index / manifest / ledger.jsonl）**11/11 逐位相同**，`created_at` 也 11/11 相同；
再往下到归档台账 `benchmarks/ledger/<run_id>.json`，`run_id` 与 `perf_index` 仍然 **11/11 相同**。
`candidate_sha` 是 8 位短 sha，与台账行里 `candidate.sha` 的**前 8 位 11/11 相同**，
且这 11 个提交**全部是 `prerelease` 的祖先**（`merge-base --is-ancestor` 11/11 成立）。
台账行的 `accuracy` 块是 `{passed, exact, total, token_agreement}`，**11/11 都是 12/12、`passed: true`**。
换句话说：**"这个版本号对应哪次提交、精度多少、累积倍数多少"这四层，一层都没断。**

**2）第五层断在 `gates/<run_id>/`：11 个里只有 4 个还有门禁目录。**
把 11 个 `run_id` 挨个拼成 `benchmarks/results/gates/<run_id>/`，只有 **4 个目录存在**：
`172002`（v008）、`082254`（v009）、`091641`（v010）、`033005`（v011）。剩下 **7 个**
（v001 `20261130-004831`、v002 `011820`、v003 `031005`、v004 `040006`、v005 `042006`、
v006 `044012`、v007 `081008`）在 `gates/` 下**没有同名目录**。
而这 4 个恰好就是 §7.174 数出的那 4 份 `comparison.passed` 记录——**通过率 4/11 与门禁目录留存率 4/11
是同一件事，不是两件事。**

对这 4 个能做第三重对账，结果仍然干净：`comparison.perf_index` 与 index 的 `perf_index`
**4/4 逐位相同**，`comparison.metrics` 的 3 个 case × 2 侧共 **24/24 个 `primary_tok_s` 与台账行内联值
逐位相同**，4 个目录里的 `accuracy.json` 也都是 12/12。

**3）台账行的键面把"代际"写在了结构里。**
11 行台账的顶层键并集是 **26 个**，其中 **20 个 11 行全勤**；只有 **6 个键**出现在 **4 行**里：
`kind`、`config`、`provenance`、`rounds`、`model`、`gate_artifact`——**正好是 v008–v011 那 4 行**。
`gate_artifact` 是整份记录里**唯一指向门禁目录的指针**，值形如
`benchmarks/results/gates/033005/comparison.json`，**4/4 指向的路径都真的存在**；
`provenance` 里还留着当时的 `argv` 与 `gate_script_sha256`。所以不是"路径写错了"，而是
**前 7 行根本没有这个字段**——那一代写台账时，没打算把门禁目录当作记录的一部分。

同一层的另外两个指针也不齐：`branch` 字段 11 行都在，但 v001 那一行写的是 **`prerelease` 本身**
（不是任何一轮的工作分支），v002 那一行写的 `bench-dev-improved-011820-lead` **在仓库里已经不存在**
（校验器已有一条 A313 警告指着它），其余 9 个分支都还在。

**4）断链之后，证据仍然在行里，只是更薄。**
7 个没有门禁目录的版本，数值证据**内联在台账行的 `metrics` 里**：3 个 case × 2 侧，每侧一个
`primary_tok_s`、一组 `primary_tok_s_values`（逐轮样本）、一个 `primary_tok_s_cv` 和一个
`ttft_p50_ms`。样本数上能看出早晚：**v001 的 6 个 case 侧各只有 6 个样本**，其余 30 个 case 侧各 **8 个**。
也就是说：**从 v001 到 v011，"一次门禁留下多少可复核的东西"从 6 个数×6 样本，变成了目录里的一整套
`comparison.json` + `accuracy.json` + `pytest.json` + `raw.json`。**

**5）同一个 case 上的两个中位数，11/11 对不齐。**
`prefill_512` 这个 case 的"速度"其实是 `out_tok_s`（`scripts/run_gate.py:310`，
`primary = decode_values or out_values`），而它的"延迟"是另一个量：`ttft_p50_ms` 是各轮 `ttft_p50_ms`
的中位数（`:317`），`primary_tok_s` 是各轮 `out_tok_s` 的中位数（`:314`）。
`prefill_512` 每轮 `out_tokens` 恒为 1（`raw.json` 里 8 个样本全是 1），所以 `out_tok_s = 1 / wall_s`，
而 `ttft_p50_ms` 与 `wall_s × 1000` 只差约 0.004 ms（一次 prefill 的整段墙钟就是一个首 token 延迟），
于是 `out_tok_s` 应当等于 `1000 / ttft_p50_ms`。实际逐版本逐侧算这两个量：
**22 个 case 侧里有 21 个不相等**（只有 v002 的 baseline 侧相对差 7.4e-07 落在 1e-6 以内），
相对差从 **1e-6 到 7.5e-05**（最大是 v010 的 candidate 侧）——因为"倒数的中位数"不等于
"中位数的倒数"，两个中位数本来就不是一个东西。

更有意思的是比值：`prefill_512` 的 `ratio_ttft_base_over_candidate` 是拿**两侧的 `ttft_p50_ms`** 算的
（`:453`），与 index 里那条 `cases.prefill_512.ratio` **11/11 逐位相同**；而如果读者用行内
`primary_tok_s` 自己重算同一个比值，会得到与存储值相差 **1e-6 到 7e-05** 的另一个数（最大 v010）。
`decode_b1`/`decode_b8` 没有这个问题：行内 `ratio_tok_s` 与 `candidate.primary_tok_s / baseline.primary_tok_s`
**逐位相同（22/22）**。所以"同一个 case 的比值有两个算法"这件事，只发生在 `prefill_512` 上。

**6）这一层的规模。**
11 个版本的 `created_at` 从 `2026-11-30T00:55:53+0800` 到 `2026-12-03T03:37:06+0800`，跨 **74.7 小时**；
对应的 cycle 是 `1,3,8,11,12,13,29,76,216,218,316`——跨度到第 316 轮，而归档台账已经有 **1008 行**。
**11/1008，就是这套记录里"成为版本"的比例。**

**口径。** ①"版本"指 `versions/index.json` 的 `versions` 数组元素（11 个），不是版本目录数（11，两者相同）；
②"门禁目录存在"是 `os.path.isdir("benchmarks/results/gates/" + run_id)`，不看目录里有没有文件；
③"逐位相同"是 `==` 比较浮点，不做容差；④`primary` 相等只比 `primary_tok_s` 一个字段，
`out_tok_s`/`decode_tok_s`/`ttft_p50_ms` 未逐个比（§7.176 已验过 manifest 侧）；
⑤`candidate_sha` 的匹配是"index 的 8 位 == 台账行 40 位的前 8 位"，不是提交消息里的引用；
⑥`1000 / primary_tok_s` 这个换算是本节的推导（8 请求 × 1 token ⇒ 墙钟 ≈ 8 倍首 token 延迟），
不是记录里写着的字段。

**这条口径抓不到什么。**

1. 我**没有**去找那 7 个 `run_id` 的门禁产物是否以别的名字留在盘上（例如被 `--out` 到 `/tmp`、
   或被后来的同名目录覆盖）——只能说 `gates/<run_id>/` 这个约定路径下没有。
2. 第 5 条的"倒数的中位数"解释是从 `collect()`（`scripts/run_gate.py:298-321`）读出来的推导，
   我没有回原始样本逐轮复算那 0.03–0.07 ms 的差到底来自哪一轮。
3. `provenance.argv` 里 4 条命令行只核了"路径存在"和 `gate_script_sha256` 有值，
   **没有核 `gate_script_sha256` 是否等于当时那版 `run_gate.py` 的哈希**（脚本此后已改过多次）。
4. 11 行的 `proposal_id` 我只知道 11 个都非空，没把它们对回 `proposals.json`/`proposals_decision.json`
   里的提案号（§7.128 已说早年那批提案记录多数已被覆盖）。
5. "11/1008"是把版本数除以台账行数，**不是**"每轮都有机会成为版本"的比例：
   1008 行里绝大多数是 release-safety 的 `no_gate` 记录，分母不等于"跑过门禁的轮次"。
6. 我只看了 11 个**成为版本**的 `run_id`；`gates/` 下另外那几百个目录（含 §7.174 的 69 份 `comparison.json`）
   里有多少同样没有版本号，本节没做反向统计。

一句话：写"某个版本对应哪次提交、哪套数字"可以引 `index.json` 的四层（11/11 对得上）；
写"它的门禁产物在哪"**只有 v008–v011 能给出路径**，前 7 个版本只能引台账行内联的 `metrics`，
并说明 v001 每侧只有 6 个样本；写 `prefill_512` 的比值要说明它来自 `ttft_p50_ms`
（不是行内 `primary_tok_s` 的比值，两者差 1e-6 到 7e-5）。

### 7.180 同一份 1009 行台账在看板里有四个投影：每行 1 / 10 / 14 / 0 个字段，字节数差 194 倍

`benchmarks/results/dashboard/` 下 6 个文件里，有 4 个是**同一份台账**的不同写法。把它们的行集、字段数、
空值和自述的提交号逐个对一遍，能看出"看板"其实是四份互不相同的投影，而不是一份数据换个皮。

| 产物 | 字节 | 每行字段数 | 有数值的行 |
| --- | --- | --- | --- |
| `ledger-index.json` | 12744 | 1（裸 `run_id` 字符串） | 0 |
| `dashboard.json` | 259262 | 10 | 88 |
| `live-cycles-data.js` | 835608 | 14 | 88 |
| `index.html` | 2473122 | 0（已渲染成 9137 个 `<circle>`） | 88 |

**1）行集是同一批，顺序也相同。**
`benchmarks/ledger/` 下 **1009** 个 `.json`；`dashboard.json` 的 `cycles` 是 **1009** 条；
`ledger-index.json` 的 `runs` 是 **1009** 个字符串（不是对象）；三者的 `run_id` 集合**互相相等**
（`set(dash) == set(ledger) == set(runs)`，两次判定都为真），且 `dashboard.json` 的 `run_id` 序列与
`ledger-index.json` 的 `runs` 序列**逐位相同**。

**2）字段数 1 / 10 / 14 / 0。**
`ledger-index.json` 只留 `run_id`，外加三个头部键（`generated_at`、`gate` 1.03、`count` 1009）——
**把 1009 行压成 1009 个字符串**，12744 字节，是"只够回答'跑过哪几轮'"的那一份。
`dashboard.json` 的 `cycles` 每条 10 个键（`n`、`run_id`、`created_at`、`decision`、`perf_index`、
`cumulative`、`b1`、`b8`、`prefill_ms`、`perf_ok`），10 个键在 1009 行里**全勤**。
`live-cycles-data.js` 的 `window.__CYCLES__.cycles` 每条 **14** 个键，多出来的 4 个是
`stamp`（`11-30 00:55` 这种短时间）、`accepted`（布尔）、`cv_max`、`cases`（3 个 case × 6 个字段）、
`accuracy`、`proposal_id`、`sha`、`reason`；文件 835608 字节里 **827040 字符**是那段 JSON 本身（98.9%）。
`index.html` 里**没有内联 JSON、也没有 `fetch(`**（各出现 0 次），数据已经展开成 9137 个 `<circle>`、
1015 个 `<tr>`、11259 个 `<td>`——它是"渲染结果"这一份，不是数据这一份。
最大一份比最小一份大 **194 倍**（2473122 / 12744）。

**3）"没有测量"这件事，三份投影有三种写法。**
`dashboard.json` 里 `b1`、`b8`、`prefill_ms` 各有 **921 行是 `null`**，只有 **88 行**有数；
`perf_index` 是 **51 行 `null`**。
`live-cycles-data.js` 把同样的 921 行写成 `cv_max: null`（非空行数也是 **88**，且这 88 个 `n`
与 `dashboard.json` 的 88 个**完全同一批**），但它的 `cases` 在 **1009 行里全部非空**——
921 行是"结构在、数字空"：3 个 case × 4 个数值字段（`baseline`、`candidate`、`ratio`、`cv`）
**共 12 个 null**，一样是 921 行。
`ledger-index.json` 压根没有可空的字段：**它只剩一个字符串**。
也就是说，从 `ledger-index.json` 到 `index.html`，"这一轮没跑出数"从"无法表达"变成"12 个字段的空壳"，
再变成"空值"，最后变成"图表上一个不画出来的点"。

**4）`n` 是位次，不是轮次号。**
`dashboard.json` 里 1009 条 `n` 恰好是 `1..1009` 的密排整数（**逐位相同**），而 `run_id` 是轮次戳。
最能说明问题的是那个"最新"的一行：`summary.latest_cycle` 写的是 **`130001`**，它在数组里的
`n` 却是 **373**——因为 `130001` 是**最后一个还带着数字的行**，不是最后一行。
`benchmarks/results/versions/index.json` 里 11 个版本的 `cycle` 值是
`1, 3, 8, 11, 12, 13, 29, 76, 216, 218, 316`，而 `dashboard.json` 里 11 条 `decision == "accepted"`
的位次也是 `1, 3, 8, 11, 12, 13, 29, 76, 216, 218, 316`——**11/11 相同**，说明那个字段记的是**位次**，
不是分支名里的时刻。88 个"有数"的位次从 1 排到 **373**，中间最大空档 **76**；**373 之后还有 636 行**
（1009 里 63.0%）一个数字都没进 `summary`。

**5）`summary` 那一块只描述这一个行。**
`summary.b1` 是 16.44、`b8` 是 82.38、`prefill_ms` 是 901.73，三个数在 1009 条 `cycles` 里
**各只命中 1 行**（`n=373`，`run_id=130001`），并且与 `benchmarks/ledger/130001.json` 里
`decode_b1.candidate.primary_tok_s` **逐位相同**——`b1`/`b8`/`prefill_ms` 取的都是 **candidate 侧绝对值**，
不是 `perf_index`（那是两侧之比）。所以"看板顶部的三个数"与"图表上的点"是同一行的两种读法，
但**顶部只有一行**：它把 1009 行里最后一行有数的那个，当成了"现在"。
`b1_delta` 的 `+198.9% vs #1` 也是拿这一行除以**位次 1**（`5.5011` → `16.44`，16.44 / 5.5011 = 2.9886，
即 +198.9%，与页面写的一致）。

**6）自述的提交号总是慢一拍。**
`dashboard.json` 和 `live-cycles-data.js` 都带 `git.head_sha`；当前这份写的是 `30902fff`，
而**装它的那次提交是 `c72314f3`**（`30902fff` 正是它的父提交）。这不是个案：
取最近 **40** 次改动 `dashboard.json` 的提交，逐个 `git show` 出来比对，`head_sha`
**40/40 都等于该提交的父提交**，一次都没等于自己。机制很简单：`prelease_publish.py` 在
`git add -A && git commit` **之前**跑，它读到的 HEAD 是"还没提交这次产物"的那个 HEAD。
所以"这份看板是在哪次提交上生成的"这个字段，**永远指向上一轮**。

**7）另外三个计数。**
`decision` 四种值：`rejected` 972、`timeout` 17、`accepted` 11、`inconclusive` 9；
`perf_ok` 为真 **28** 行（比 `accepted` 多 17——`perf_ok` 只看 `perf_index >= 1.03`，不看精度与终审）。
`reason` 在 **100 行**是空字符串。`proposal_id` 只有 **2 行**还是旧的 `P-` 式编号（`P-0001` 起），
其余 1007 行都已经是 slug。

**口径。** ①"投影"指 `dashboard/` 下这 4 个文件，`live-cycles.html`/`live.html` 两个页面骨架不计；
②"字段数"是每行**顶层键**个数，不看嵌套（`cases` 算 1 个）；③`set` 相等用 `run_id` 字符串比，
1009 个值去重后仍是 1009；④`null` 统计只数值恰为 `None` 的，不数缺失键（10 个键全勤，故两者相同）；
⑤"命中 1 行"是浮点 `abs(diff) < 1e-9`；⑥`head_sha` 比对用 `git rev-parse --short=8 <commit>^`，
40 次采样取"最近 40 次改 `dashboard.json` 的提交"。

**这条口径抓不到什么。**

1. 我没读 `index.html` 的 `<script>`（只有 1 段）到底做了什么，只确认它**不含数据**、不发 `fetch`；
   "9137 个 `<circle>`"是标签计数，不是"9137 个数据点"（其中含图例与网格）。
2. 第 3 条把 921 解释成"没跑出数"，但 `null` 也可能来自生成脚本的取值规则（比如只取
   `decision == accepted` 或只取某几轮），**我没有读 `make_live_cycles.py` 的取数条件**。
3. 第 4 条的"位次"结论只靠"11 个 accepted 位次 == 11 个 index cycle 值"这一个 11/11 的巧合支撑，
   没有在生成脚本里找到 `n = enumerate` 那一行。
4. 第 5 条的 `#1` 是**位次 1**，不是版本 `v001`；两者在本仓库恰好同一行，但我没核生成脚本里这个端点是
   怎么取的，也没核 `b1_delta` 在"位次 1 无数据"时会不会变成 `null`。
5. 第 6 条只证明"`head_sha` == 父提交"，**没证明**每一份历史 `dashboard.json` 都是在 `prelease_publish`
   那一步生成的（也可能有人手工改过；40/40 只是没有被抓到的反例）。
6. 1009 行是**当前**盘上的行数；`ledger-index.json` 的 `count` 也是 1009，但两份是同一时刻生成的，
   不能互相独立证明"没有丢行"。

一句话：引用"这一轮在看板上是什么样"要指明是**哪一份投影**——`ledger-index.json` 只证明这轮存在过，
`dashboard.json` 给 10 个字段（921 行里 3 个是空），`live-cycles-data.js` 给 14 个字段（数字同样空，
但 case 骨架在），`index.html` 是渲染结果不能当数据读；而看板自述的 `head_sha` **永远是上一轮**。

### 7.182 `perf_trend.svg` 的 959 个点能逐个反算回台账：残差 ≤0.072 px，而其中 869 个的 y 坐标完全相同

§7.9 讲的是这张图的**轴语义**（横轴是台账行号、两条线按 decision 分、`perf_index` 为空的行不进图）。
本届换一个方向：把整份 SVG 当数据读，**从像素反算回台账**，再看这 959 个点在图面上是怎么分布的。

**1）图里到底有多少个点，和折线是什么关系。**
63 KB 的文件里：1 个背景 `rect`、7 条 `line`（3 条水平网格 + x 轴 + y 轴 + 2 条图例短横线）、
10 个 `text`、2 条 `polyline`、**959 个 `circle`**。按 `fill` 分两组：`#2a9d8f` **11** 个、
`#c8553d` **948** 个。两条折线的顶点数分别是 **11** 和 **948**——**每条折线的顶点数恰好等于
该颜色的圆点数**，说明折线就是同一组点连出来的，没有额外的插值点或省略点。

**2）坐标可以整份反算，误差只在取整量级。**
用 3 条水平网格线定纵向比例：`0` 在 y=316.0、`0.5` 在 213.8、`1` 在 111.6，即
**1 个 `perf_index` 单位 = 204.4 px**，`y = 316 − 204.4 × perf_index`；上边界取 y 轴线段的起点 **34**。
横向用轴两端：`x = 62 + 542 × (n − 1) / 1009`（`n` 是台账行位次）。
把 959 个圆点按颜色、按文件内顺序与"`perf_index` 非空的行"逐一配对后反算全部 `cx`/`cy`：
**最大偏差 0.05 px（横）、0.072 px（纵）**——正好是"坐标只写到 0.1 px"的取整幅度。
换句话说，**每个点都能还原出它来自哪一行、哪个数**，图上没有手工微调的痕迹。

**3）y 值域没有越界，密度可以换算。**
959 个点的 `perf_index` 从 **0.8996** 到 **1.2776**，反算的 y 是 **132.1** 到 **54.9**，
都在画框 34–316 之内，**没有点被裁掉**。按比例，**1 个像素 = 0.0049 个 `perf_index`**：
图上 1 px 的抖动等于 0.5% 的比值差，所以"看着贴在一起"的两个点可能差 1 个百分点。

**4）869 个点的 y 坐标完全相同。**
按数值分类：**恰好等于 1.0 的有 869 个（90.6%）**，大于 1.0 的 **58** 个，小于 1.0 的 **32** 个。
这 869 个点的 `cy` 全部是 **111.6**（正压在 `1` 那条网格线上），一个像素都不差。
它们的 `decision` 分布是 `rejected` **850**、`timeout` **17**、`inconclusive` **2**，
且 `perf_ok` **全为 false**——即这 869 个"正好等于基线"的点，**没有一个是"测出来恰好 1.0"，
而是"按约定写成 1.0"**。所以这张图的九成不是趋势，是一摞叠在同一条线上的"未测"标记；
真正的信息只在剩下 **90 个**离开过这条线的点里（58 上、32 下）。

**5）空缺不画点，但折线照连。**
`perf_index` 为 `null` 的 **51** 行一个圆点都没有（959 = 1010 − 51）；但它们**没有把折线断开**：
959 个点按位次排开后有 **9 处不连续**，最大一处跨过 **26** 行，折线在那一段仍是直的。
所以"图上没有空缺"这件事，看点是看不出来的，只能数点。

**6）绿线绕了一圈又回到起点，而且止于第 316 行。**
11 个绿点就是 11 次 `accepted`，最右位次是 **316**（`v011`），而横轴画到 **1010**：
**最后 694 个位置上一个绿点都没有**。绿线之所以还能连成一条，是因为它只连那 11 个点、
跨过中间所有红点。这 11 个点的 y 依次是
`91.8, 84.9, 54.9, 99.9, 102.2, 88.1, 104.4, 102.7, 101.8, 77.7, 91.3`——
**最高 54.9（v003，1.2774）、最低 104.4（v007，1.0352），摆动 49.5 px；首末两点的 y 只差 0.5 px**。
也就是说，11 次合入的"当轮增益"在图上画出一个大弧又落回同一高度：**首末几乎同高，
不是因为 11 轮没有收益，而是每轮的 `perf_index` 都对着各自当轮的基线算**（§7.9 的纵轴口径）。
红折线相邻两点的最大纵向落差是 **21.3 px**，即 **0.104** 个 `perf_index`。

**口径。** ①"点"只数 `<circle>` 元素（959），折线顶点数单独数（11+948）；②纵向/横向变换是从网格与刻度
反推的拟合式，不是从生成脚本读的原式；③配对按文件内顺序与"非空行"顺序一一对应，未做最近邻；
④`1.0` 用浮点 `==` 判定（该值由约定写入）；⑤"绿/红"按 `fill` 属性分，不按图例文字；
⑥画框上下界 34/316 取自 y 轴线段的两个端点。

**这条口径抓不到什么。**

1. 我**没有读画图脚本**，第 2 条那两个变换是反推的；残差 ≤0.072 px 只说明拟合极好，
   不能证明代码里就是这两行式子（真实式子可能带不同的取整顺序）。
2. 第 4 条把 869 个 1.0 归因为"按约定写成 1.0"，依据是这些行 `perf_ok` 全为 false、
   `decision` 全是非 accepted；我**没有逐行核它们的 `failure_reasons` 或 `gate` 字段**，
   也没有核"恰好 1.0"是否可能来自某次真实的 1.0000 测量（浮点相等无法区分）。
3. 第 6 条的"首末几乎同高"我只做了**像素与数值的对照**，**没有**把 11 轮的基线绝对值一并取出——
   首末同高与 `cumulative` 2.837 能同时成立，靠的是"每轮各自基线"这个机制，而那个机制我是照
   §7.9 的说法用的，本轮没有独立验算基线。
4. 我只反算了 `perf_trend.svg`；同目录 `perf_abs.svg`（24 KB）与 3 张 `s*_*.svg` **没有反算**，
   不知道它们是否用同一套变换。
5. 第 5 条的"9 处不连续"是与"51 行为空"配合数的，但我**没有**把每处不连续对应到具体的
   `run_id` 区间上。
6. 图的 10 个 `text` 我只引了 5 个（3 个 y 刻度、2 个 x 刻度）；标题与轴标题的文字我照抄了，
   **没核它们是否随数据变化**。

一句话：这张图可以当数据用——959 个点逐个能反算回台账行（残差 ≤0.072 px，1 px = 0.0049）；
但要看清它画的是什么：**90.6% 的点叠在 `1.0` 这条线上且 `perf_ok` 全为 false**，
51 个空值行连点都不画、折线却照连，绿线到第 316 行就断了、之后 694 个位置没有一次 `accepted`。

### 7.183 `mini-vllm` 的 27 个开关：`--top-p` 在 40 份文档里一次都没提，而 3 个 Config 字段根本没有开关

`mini_vllm/server/cli.py` 只有 139 行，但它是整个仓库唯一面向人的入口。把一个一个开关数清楚，
能看到三件平时看不出来的事：**同一个开关注册了几次、有几个开关其实进不了 `Config`、
以及默认值意味着什么**。

**1）28 次注册 → 27 个开关名。**
文件里 `add_argument` 调用 **28** 次，但 `--model` 在 `serve`（`:53`）与 `generate`（`:68`）
里各注册一次，所以去重后是 **27** 个开关名。这 27 个里面有 **26** 个在代码里被 `args.<名字>` 读到；
唯一没被读的是 `--version`（`:49`）——它由 argparse 自己的 `action="version"` 消费，读不到才正常。

**2）12 个引擎开关被注册了两遍。**
`_add_engine_args`（`:14-27`）一次性加 12 个开关，然后被 `serve`（`:65`）与 `generate`（`:76`）
各调用一次。于是 `serve --help` 列 **19** 项、`generate --help` 列 **20** 项，
中间那 12 项是**同一段代码**、同一个默认值、同一句帮助文本。改一个默认值等于同时改两个子命令，
这一点从 `--help` 上看不出来。

**3）12 个开关 → 12 个引擎参数，其中 1 个反号。**
`_engine_kwargs`（`:30-44`）把 12 个开关映射成 12 个关键字：
**11 个同名直传**，1 个**取反**——`--no-prefix-caching`（`store_true`，`:26`）变成
`enable_prefix_caching = not args.no_prefix_caching`（`:42`）。所以命令行上是"关掉前缀缓存"这个**负向**开关，
引擎配置里却是 `enable_prefix_caching` 这个**正向**字段；默认（不写这个开关）等于**开启**前缀缓存。

**4）`Config` 有 16 个字段，命令行只够得着 12 个。**
`mini_vllm/config.py` 的 `Config` 是 16 个字段；`_engine_kwargs` 覆盖 **12** 个（`:32-43`）。
`model` 走位置参数（`:53`/`:68` 的 `required=True`）也算得着，于是真正**没有开关**的是 **3** 个：
`eos`、`hf_config`、以及 `served_model_name`。
最后这个是本节最别扭的一处：命令行**有**一个 `--served-model-name`（`:56`），但它**不进 `Config`**，
而是直接传给 `create_app(..., served_model_name=... )`（`:92-98`）；`engine.config.served_model_name`
只在没给这个开关时当兜底（`:91`）。也就是说**同名的开关和字段是两条路**：
写了开关，改的是 app 层对外报的名字；不写，用的才是 `Config` 里那个值。

**5）40 份文档里，`--top-p` 一次都没出现。**
把 `docs/` 下 **39** 份 `.md` 加 `README.md` 一起数开关名的出现次数：
**出现 0 次的有 1 个**——`--top-p`；**只出现 1 次的有 9 个**（`--max-num-seqs`、`--gpu-memory-utilization`、
`--tensor-parallel-size`、`--host`、`--port`、`--served-model-name`、`--top-k`、`--repetition-penalty`、
`--version`）；其余 **17** 个出现 2 次以上（`--model` 20 次、`--seed` 9 次）。
最常用的采样开关之一 `--top-p` 默认 1.0（`:72`），而它在整个文档集里**一个字都没有**。

**6）同一个 256 写在两个地方，协议层不设默认。**
`--default-max-tokens` 的默认是 **256**（`:61`），`create_app` 的形参默认也是 **256**
（`mini_vllm/server/api_server.py:231`），而它的帮助文本自己写着"OpenAI 默认是 16"（`:62`）。
协议层的 `max_tokens` 字段默认是 `None`（`mini_vllm/server/protocol.py:15` 与 `:58` 两处），
所以"省略 `max_tokens` 时用多少"这个数**只活在 CLI 与 app 两层**，协议模型里查不到。
对比 `--max-tokens` 的 128（`:70`）：**同一个概念，三个数**（256 服务端、16 OpenAI、128 离线批量）。

**7）默认值是"监听所有网卡 + 不校验"。**
`--host` 默认 `0.0.0.0`（`:54`），`--api-key` 默认 `None`（`:57`），而 `None` 在 `create_app` 里
是**唯一合法的"关掉鉴权"写法**：`:243-253` 明确拒绝空串与首尾带空白的 key（两种情况都
`raise ValueError`，注释说得很清楚——padded key "could never authenticate any request"）。
于是**忘了设 key** 和**故意不设 key** 在命令行上没有任何区别：不写 `--api-key` 就是
对全网卡开放且不校验。空的 `$MINI_VLLM_API_KEY`（展开成 `""`）倒是会在启动时直接报错，
这条路被堵住了。

**8）其它默认值。**
`--top-k` 是 `-1`（`:73`，即关闭 top-k 截断）、`--temperature` 0.6（`:71`）、
`--repetition-penalty` 1.0（`:74`，即不惩罚）、`--num-kvcache-blocks` -1（`:25`，按显存推导）、
`--log-level` `info`（`:64`）、`--port` 8000（`:55`）。

**口径。** ①"开关"按 `add_argument` 的 `--名字` 去重，`--model` 两次算一个；②"被读到"是正则
`args\.名字` 在 `cli.py` 里出现至少一次，不区分读的是哪一层；③"文档出现次数"是 40 份文件里
**字符串出现次数**（含在表格、命令示例、散文里的），不是"有解释的次数"；④`Config` 字段数用
`ast` 数 `AnnAssign`，不含 `df` 之类的类属性；⑤"没有开关"指 `_engine_kwargs` 的 12 个键与位置参数
`model` 之外无法从命令行设置的字段；⑥`--help` 项数按"子命令自己的 12 项 + 专属项"手算，
没有真的跑 `--help`。

**这条口径抓不到什么。**

1. 我**没有试着启动** `mini-vllm serve` 或 `generate`；第 1、2 条的"注册了几次"是读源码数的，
   不是跑 `--help` 数出来的。
2. 第 4 条的"3 个字段没有开关"只针对 `Config`；`AsyncLLMEngine` 与 `LLM` 是否还有别的构造参数
   （比如直接吃 `**kwargs`）我没核，所以"没有开关"不等于"无法设置"。
3. 第 3 条的"反号"只核了 `--no-prefix-caching` 这一处；其它 11 个我按"开关名与键名相同"判定的
   **直传**，没有逐个追它们进了 `Config` 之后的语义（比如 `dtype="auto"` 会被解析成什么）。
4. 第 5 条的"0 次/1 次"是全文子串计数：像 `--top-p` 这样的短名字**可能被别的词的子串蹭到**
   （反之也可能因为写成 `--top_p` 而漏数）；我没有做词边界匹配。
5. 第 7 条只读了 `create_app` 里的两处 `raise ValueError`，**没有**实际启动服务、也没有发一个不带
   `Authorization` 的请求去验证默认 `None` 时 `/v1` 真的放行。
6. `--default-max-tokens` 的 256 是否真的覆盖到请求路径（协议字段为 `None` 时谁补、
   `effective_max_tokens` 怎么用），我只对到了两个默认值，**没有走一遍请求构造**。

一句话：引用"命令行怎么开"要区分三件事——**27 个开关里 26 个被读到**、
**12 个引擎开关在 `Config` 16 个字段里只覆盖 12 个且 `--served-model-name` 走的是另一条路**、
**默认值是 `0.0.0.0` 且不写 `--api-key` 就等于不鉴权**；而 `--top-p` 在 40 份文档里**一次都没被提到**。

### 7.184 runbook 自己的 456 处 `文件:行`：0 处越界，但 45 个名字是同一个文件的别名，`gates/` 里 91 份归档探针一份都没被指到行

`docs/CYCLE_RUNBOOK.md` 已经长到 9841 行、182 节。它通篇靠 `文件:行` 这种写法把结论钉在源码上，
于是这个写法本身值得单独量一次：**指到了多少文件、有没有指到不存在的行、以及哪些文件从来没被指到过**。

**1）规模。**
全文 **456** 处 `名字:行号`（也含 `名字:起-止`），均值 **2.45** 处/节；
但有 **57 节（31.3%）一处都没有**——这 57 节里既有纯表格节，也有只写结论不引源码的节。

**2）124 个名字只对应 79 个文件。**
把每个名字先按"原样路径存在"、再按"文件名唯一匹配"解析，124 个名字全都落到了真实文件上（0 个解析不到），
但落到**只有 79 个文件**：**37 个文件同时以"带路径"和"裸文件名"两种写法出现过**，多出来 **45** 个名字。
最典型的一份是 `scripts/check_evidence.py`：它既是 `scripts/check_evidence.py`（26 处）又是
`check_evidence.py`（33 处），合并后 **59** 处，是全篇被指得最多的文件；
只按名字数会把它读成"33 处的第一名"，而真正的第一名是 59 处。

**3）合并别名后的前六名。**
`scripts/check_evidence.py` 59、`scripts/run_gate.py` 33（22 + 11）、
`mini_vllm/engine/model_runner.py` 19、`scripts/prelease_publish.py` 18（14 + 4）、
`benchmarks/bench_gate.py` 16、`mini_vllm/config.py` 16。

**4）按目录分：`scripts/` 与引擎代码各占三分之一。**
456 处按合并后的文件归属：`scripts/` **163**（35.7%）、`mini_vllm/` **155**（34.0%）、
`benchmarks/` 75、`tests/` 27、`docs/` 15、`.github/` 15、仓库根 5、`gates/` 1。
也就是说这个仓库的"证据密度"是**检查脚本与引擎源码对称的两半**，测试与文档加起来不到 10%。

**5）0 处越界。**
对 79 个文件逐个比"被指的最大行号"与"文件实际行数"：**456 处里没有一处指到文件末尾之外**
（含 `起-止` 区间的右端）。这一条是本次普查里唯一的"零缺陷"结论，也是它值得写下来的原因——
以后改短一个文件，第一个会坏的就是这些引用。

**6）但被指到的行只占 3.32%。**
把 `起-止` 展开后，去重得到 **2202** 行被指过；这 79 个文件合计 **66279** 行，密度 **3.32%**。
分布极不均匀：`mini_vllm/layers/sampler.py` 208 行被指 **119** 行（**57.2%**，全篇最高），
而 `benchmarks/make_live_dashboard.py` 782 行只被指 **1** 行（0.13%）。
换句话说：runbook 是把少数几个文件读透了，而不是均匀覆盖。

**7）`gates/` 底下的 91 份探针脚本，一份都没被指到行。**
`benchmarks/results/gates/` 下 **977** 个目录里躺着 **91** 份 `.py`——历次轮次留下的探针。
runbook 对这 91 份只做了 **3** 次"提到文件名"、**1** 次"指到行"
（`benchmarks/results/gates/190244/repro_floor_overshoot.py:34`）。
这些脚本是每轮结论的**原始计算过程**，但它们既不是源码也不是产物，于是成了整个证据链里
唯一"写过、跑过、存档了、但正文从不回指"的一层。

**8）从没被指到行的源码。**
`mini_vllm/` 的 34 个 `.py` 里有 **27** 个被指到行，剩下 **7** 个没有：4 个 `__init__.py`、
`mini_vllm/layers/activation.py`（20 行）、`mini_vllm/utils/parallel.py`（26 行）、
以及 **`mini_vllm/llm.py`（8 行）**——它整份文件就是一个
`class LLM(LLMEngine): pass`，即**离线入口本身**。`scripts/` 的 10 个 `.py` 里 8 个被指到行，
缺席的是 `__init__.py` 与 `scripts/ledger_integrity.py`（68 行）。
`docs/` 的 39 份里只有 **6** 份被指到行，其中 runbook 自己只出现 **1** 次（它第 **150** 行）。

**口径。** ①"一处引用"是正则 `名字:数字` 的匹配次数，`名字` 必须带 `py/md/json/svg/toml/txt/yml/cfg` 后缀；
②名字解析顺序是"原样路径 → 文件名唯一匹配 → 后缀匹配"，解析失败算 0 个（本次为 0）；
③"被指到的行"把 `起-止` 整段展开并去重，**同一行被指两次只算一行**；
④"文件实际行数"按 `split("\n")` 计，末尾换行会多算 1 行；
⑤第 5 条的越界判定只看右端是否超过总行数，不看该行内容是否与正文说的一致；
⑥第 8 条的"源码"取 `mini_vllm/**/*.py` 与 `scripts/*.py`，不含 `tests/` 与 `benchmarks/`。

**这条口径抓不到什么。**

1. **最容易误读的一条**：行号没越界不等于指对了行。本节完全**没有**校验"第 N 行是不是正文说的那句"，
   163 处指向 `scripts/` 的引用一句都没逐条核对过。
2. 正则只认 `名字:数字` 这一种写法；像"见上文第 3 段"、"§7.139 里那段"这类**没有行号**的回指不算引用，
   所以 57 节"零引用"只说明它们没有 `文件:行`，不说明它们没有出处。
3. 别名合并靠"文件名唯一匹配"，**同名的多个文件会合错**；本仓库里没有重名文件，但这条规则搬不走。
4. 第 7 条的 91 份是当前树上还在的探针；被删掉的、或被 `.gitignore` 挡掉的（`.orchestrator/` 下就不在
   `gates/` 里）都没算，所以"归档探针从不被回指"只对 `gates/` 这一层成立。
5. 第 6 条的 3.32% 是**行覆盖率**，不是信息量：一个 800 行的生成器被指 1 行可能正好是它唯一要紧的那行。
6. 所有数字都随 runbook 增删而变；本节插入自己之后就已经过期了（它自己给 `cli.py` 又添了若干处引用）。

一句话：182 节 456 处引用指到 **79** 个文件、**0** 处越界，但**同一个文件平均有 1.57 个名字**
（`check_evidence.py` 更是 33 + 26 两处），**`gates/` 里的 91 份探针只有 1 处被指到行**，
而**离线入口 `mini_vllm/llm.py` 的 8 行从来没有被引用过**。

### 7.185 台账行"可读"只由 3 个条件判定：15 种篡改里放过 5 种，而 9 个提到台账的模块只有 3 个真的调它

`scripts/ledger_integrity.py`（68 行）是全仓库唯一决定"一行台账还能不能用"的地方。
它的文档串把动机写得很重——每个下游产物都从 `benchmarks/ledger/*.json` 重建，
行被截断或手改就是**损坏**，而每个读者曾经都 `continue` 掉坏行，于是坏一行就让所有产物静默缩水。
这一节量的是这条规则**边界到底在哪**：拿一行真台账复制到临时目录，做 15 种篡改，
看哪些被拒、哪些被放过；再数一遍"谁真的在用这个模块"。

**1）规则本身只有 3 条。**
`_check`（`:32-49`）依次只问三件事：**能不能按 UTF-8 读出**（`:34`）、
**`json.loads` 能不能解**（`:38`）、**解出来是不是 dict**（`:41`）
且 **`run_id` 是非空字符串**（`:46`）。其它一概不看——不看字段完整、不看类型、不看数值。

**2）15 种篡改：10 种被拒，5 种照样通过。**
把最新一行（`235932`）复制成单文件目录，逐个改：

被拒的 10 种：截断一半、尾部多一个逗号、顶层是 list（`[{...}]`）、`null`、
缺 `run_id`、`run_id` 为空串、`run_id` 是整数 `123`、带 BOM、空文件、行尾多一段垃圾。

通过的 5 种：**`run_id` 全是空格**（`"   "` 是非空字符串）、**文件名与 `run_id` 不一致**
（`zzz.json` 里装 `235932`）、**两份文件同一个 `run_id`**（返回 2 行，不报错也不去重）、
**多带任意键**（含行里自带的 `_path`）、以及**数值字段写成 `NaN`**。
最后一条值得单独说：`json.loads` 默认接受 `NaN`/`Infinity` 这种非标准 JSON 字面量，
所以 `"perf_index": NaN` 一路穿过 `_check`（`:46` 只查 `run_id`），到下游就是一个 `float('nan')`。

**3）`_path` 会被行里的同名字段挤掉。**
`load_entries`（`:51-62`）在每行上写 `entry["_path"] = path.name`（`:60`）。
我构造的那一行自带 `"_path": "HACK"`，读回来是 `1.json`——**行里写的东西被静默覆盖**，
方向是"文件路径赢"，不是"报冲突"。这本身没错，但它意味着 `_path` 不是可以信任的行字段。

**4）文件名与 `run_id` 的对应关系是约定，不是检查。**
真实台账 **1013** 行，`文件名 == run_id` **1013/1013** 全部成立。
但第 2 条已经量过：把 `zzz.json` 里塞进 `235932` 也照样读得出来。
也就是说这条对应关系**今天靠纪律维持、没有任何代码在守**，而 `_check` 手里明明有关键信息
（`:32` 的 `path` 与 `:46` 的 `entry.get("run_id")` 同时可见），却没有比对过。

**5）9 个模块提到台账，只有 3 个真的调用 `load_entries`。**
按"提到 `benchmarks/ledger` 或 `ledger_dir`"数，非测试模块有 **9** 个：
`gate_registry`、`make_dashboard`、`make_trend`、`check_release_state`、`prelease_publish`、
`check_evidence`、`version_snapshot`、`record_ledger`、`make_live_cycles`。
其中真正 `load_entries` 的只有 **3** 个：`scripts/gate_registry.py:172`、
`benchmarks/make_dashboard.py:164`、`benchmarks/make_trend.py:33`。
另外 6 个只在注释/文档串里点名它——最扎眼的是 `scripts/check_evidence.py`：
它 **7** 处提到 `ledger_integrity`，其中 **6** 处是 `continue  # ledger_integrity.py owns unreadable rows`
（`:694`、`:847`、`:1600`、`:1843`、`:1992`、`:2097`），
而它**一次都没有 import 那个模块**。于是"不可读行由别人负责"这句话在 `check_evidence.py`
单跑时是空的：没有别人。

**6）`assert_intact` 有 0 个调用者。**
它（`:65-68`）的文档串写着"Read-only preflight：返回行数，或在发布开始前抛错"，
但全仓库 `grep assert_intact` 只命中它自己的定义。**一个专门为"发布前预检"写的函数，没有任何发布脚本调它**。

**口径。** ①"篡改"是在临时目录里对**一行真台账的副本**做文本级修改，不改仓库里的任何文件；
②"通过"指 `load_entries` 正常返回、不抛 `LedgerIntegrityError`，不代表下游能处理；
③这 15 种是我手挑的，不是穷举，也不含竞态/半写场景；
④"提到台账的模块"按 `benchmarks/ledger` 或 `ledger_dir` 的正则命中算，档本文档串也算；
⑤"调用 `load_entries`"按源码里出现该函数名算，不追运行期是否被条件分支跳过；
⑥`1013` 是本节跑探针时的台账行数，随每轮增长。

**这条口径抓不到什么。**

1. 第 2 条的 5 种"通过"我没有继续往下跑：`NaN` 的 `perf_index` 会不会被 `check_evidence.py`
   或 `make_trend.py` 拒掉，本节**没测**。`ledger_integrity` 放过不等于整条链放过。
2. 没有测**半写**（进程在 `write` 中途被杀）这种真实故障；我只复制了成品再改文本。
3. 第 5 条的"9 个"是静态正则计数，`make_live_cycles.py` 其实只在文档串里描述台账、
   真正读它的是浏览器里的 JS——把两者混在同一栏里数，是我这个口径的粗糙处。
4. `assert_intact` 0 调用者只说明"没有 `.py` 调它"，`docs/` 里有没有让人手动跑它，本节没查。
5. 第 4 条只核了"文件名 == `run_id`"这一种对应；`run_id` 与行内 `branch`/`gate_artifact` 的
   一致性完全没碰（那是 `check_evidence.py` 的地盘）。
6. 我没读 `tests/test_ledger_integrity.py` 的断言，所以"测试覆盖了哪些篡改"与本节这 15 种的重合度未知。

一句话：这条规则只守"读得出来 + `run_id` 非空"两件事，**15 种篡改放过 5 种**
（空格 id、文件名不符、重复 id、多余键、`NaN`），**9 个模块只有 3 个真在用它**，
而 `check_evidence.py` 一边 6 次说"坏行归 `ledger_integrity` 管"、一边从没 import 过它。

### 7.186 两个 workflow 的 22 个 step：`ci.yml` 里一次都没调 `scripts/` 下的门禁，而手动的 `perf-gate` 把 rounds 的默认值降到了 2

`.github/workflows/` 下只有两份文件、共 **198** 行（`ci.yml` 136、`perf-gate.yml` 62）。
它们是这个仓库唯一的"别人也会跑"的入口，所以值得逐个 step 数一遍：
**跑的是哪几个程序、断言了哪些文件名、以及哪些门禁根本不在里面**。

**1）结构与触发。**
`ci.yml` 两个 job：`test`（7 个 step，其中 5 个 `run`）与 `harness`（10 个 step，7 个 `run`），
合计 **17** 个 step、**12** 个 shell step、**5** 个 `uses`。触发是 `push` 到 main / prerelease /
`bench-dev-*`，加 `pull_request`（只 main/prerelease）与手动；两个 job 的 `timeout-minutes` 都是 **25**。
`perf-gate.yml` 一个 job、5 个 step（3 个 `run`、2 个 `uses`），**只允许 `workflow_dispatch`**，
`timeout-minutes` **45**，`runs-on` 是自托管的 `[self-hosted, mini-vllm-perf]`。

**2）`test` job 跑三件事。**
Python 矩阵 **3.10 / 3.11 / 3.12** 三档（对应 `pyproject.toml:10` 的 `requires-python >=3.10`），
先装 CPU 版 torch，再 `pip install -e ".[dev]"`，然后：
`python -m compileall -q mini_vllm benchmarks tests`（3 棵树）、`pytest -v --durations=10`。
注意它**没有 `-W error`**，也没有任何警告基线参数——本仓库那 395 条检查器警告与它无关。

**3）`harness` job 走真实入口。**
`tests/tiny_model.py /tmp/tiny` 造一个极小 checkpoint，然后 `mini-vllm generate` 走一遍 CLI、
`bench_cpu.py --scenario smoke` 跑压测、`make_report.py --results /tmp/bench` 出报告，
最后断言 **7** 个产物名（`summary.csv`、`RESULTS.md`、`hw.json`、`env.json`、
`figs/s1_threads.svg`、`figs/s2_batch.svg`、`figs/s3_prompt.svg`）且每行 `out_tok_s > 0`。

**4）静态对账：这些断言目前全中。**
7 个产物名在 `benchmarks/make_report.py` 里全部出现（`summary.csv` 5 次、`env.json` 7 次、
三个 `figs/s*` 各 2 次）；CI 用的 `finish_reason=` 在 `mini_vllm/server/cli.py` 里出现 **2** 次；
`bench_cpu.py` 的 6 个入参与 `make_report.py` 的 1 个入参都在各自的 argparse 里。
换句话说 **CI 不会因为"断言的产物名/flag 不存在"而空转**——这一条我逐个查过，是本节唯一的"零缺陷"结论。

**5）但 22 个 step 里，`scripts/` 只被调了 1 个（`run_gate.py`），而且只在手动那个 workflow 里。**
把两份文件里出现的程序入口列全：`scripts/run_gate.py`、`tests/tiny_model.py`、
`benchmarks/bench_cpu.py`、`benchmarks/make_report.py`，再加 1 次 `mini-vllm` CLI——**共 5 个**。
`scripts/` 下 10 个 `.py` 里只有 `run_gate.py` 进了 CI。
`check_evidence.py`、`record_ledger.py`、`prelease_publish.py`、`check_release_state.py`、
`version_snapshot.py`、`gate_registry.py`、`cycle_guard.py` 这 **7** 个脚本在两份 workflow 里
**一次都没有出现**（`grep` 命中 0）。于是"`ERRORS: 0` 且 395 条警告一条不多"这件事
**只在本地、只在循环里被守**；任何绕过循环直接往 prerelease 推的人，CI 不会替他检查证据账本。

**6）手动的 `perf-gate` 把 rounds 默认值从 4 降到 2。**
`perf-gate.yml` 的 `inputs.rounds.default` 是 **"2"**，而它调的 run_gate 自己的参数默认值是 **4**，
本轮循环协议要求的也是 **4**。也就是说：**从 Actions 页面点一次"Run workflow"、什么都不改，
跑出来的是 2 轮 ABBA**，比协议少一半。同一份文件里还有 **2** 处硬编码的绝对路径
`/data/home/lucasbai/models/Qwen3-0.6B`（一处 `test -f` 探针、一处 `--model`）——
CI 配置里写进了某台机器的家目录。

**7）触发面的一个细节。**
`ci.yml` 的 `push` 分支过滤是 `bench-dev-*`，而本轮的分支名是
`bench-dev-improved-<HHMMSS>-agent1`——**前缀匹配得上**，所以每次循环推分支都会触发一次云端 CI
（跑在 `ubuntu-latest` 上，不是那台基准机）。这也正好说明为什么 perf 数字不能由它来判：
云端 runner 与基准机不是同一台。

**口径。** ①"step"按 YAML 里 `jobs.<id>.steps` 的条目数算，`uses` 与 `run` 分开计；
②"程序入口"按正则 `python\s+<路径>.py` 与行首 `mini-vllm` 提取，不含 `pip`/`compileall`/`pytest`；
③"出现 0 次"是对两份 workflow 全文做子串匹配，注释里提到也算出现；
④"静态对账"只对文件名与 flag 是否存在，**不判断断言语义是否成立**；
⑤矩阵与超时按 YAML 字面值读；⑥本节数字取自当前树上的两份文件，不含已删除的历史 workflow。

**这条口径抓不到什么。**

1. **我没有真的跑过 CI**，也没连 GitHub：`ubuntu-latest` 上 4490 个测试是否能在 25 分钟内跑完，
   我**不知道**。`perf-gate` 那台 `mini-vllm-perf` 自托管 runner 是否已注册、是否还在线，也不知道——
   如果没注册，那个 job 会**永久排队**，而这在文件里看不出来。
2. 第 4 条的"全中"只保证名字存在；`make_report.py` 在 smoke 场景下是否**真的写出**这三个 `figs/s*.svg`，
   取决于它内部的场景分支，我没跑。
3. 第 5 条说"CI 不检查证据账本"是相对两份 workflow 文件而言；`docs/` 里是否要求人工在合并前跑
   `check_evidence.py`，本节没查（那是文档与流程的问题，不是 CI 的问题）。
4. `uses: actions/checkout@v4` 这类版本我只抄了 tag，**没有核 pin 到 SHA**、也没核权限最小化
   （`permissions: contents: read` 是有的，但 `pull_request` 来自 fork 时的行为没验）。
5. 第 6 条的"默认 2 轮"是 `inputs` 的声明值；真正跑多少还取决于点按钮的人改不改它，
   本节只量"默认"。
6. 两份文件合计 198 行，我读了全部；但 workflow 的**实际执行顺序/失败语义**（`needs`、`if: always()`）
   只按字面理解，没有构造失败场景验证。

一句话：CI 有 **22** 个 step、静态断言全部对得上（7/7 产物名、`finish_reason=`、`perf-gate` 的 8/8 入参），
但它**从不跑 `scripts/` 里那 7 个门禁/发布脚本**，而唯一跑 `run_gate.py` 的那个手动 workflow
**默认只跑 2 轮**、并且把 `/data/home/lucasbai/models/Qwen3-0.6B` 写死在配置里。

### 7.187 `activation.py` 的 20 行：一个从未合入的原位优化，它的 12,256 次缺页在本机 9/9 次复现

`mini_vllm/layers/activation.py` 是引擎里最短的文件之一：**20 行**（`wc -l` 记 19，末行没有换行符），一个类 `SiluAndMul`、
一个 `forward`、两个模块级别名（`_chunk = torch.chunk`、`_silu = F.silu`）、
一个 `@maybe_compile` 装饰器。它也是 runbook 正文从没用 `文件:行` 指过的 7 个模块之一（§7.184）。
这一节把它读完，并且**复算一次没合入的提交里的数字**。

**1）现役实现就是 3 行。**
`forward`（`:17-19`）是 `x, y = _chunk(x, 2, -1)` 后 `_silu(x) * y`——即
`silu(前半) * 后半`，**分配两个 `[T, I]` 临时张量**。调用方只有一处：
`mini_vllm/models/qwen3.py:6` 导入、`:94` 使用，而 `:92` 用 `assert hidden_act == "silu"`
把契约钉死，所以这个类只可能服务 SiLU。

**2）`@maybe_compile` 在 CPU 上等于没装饰。**
`maybe_compile`（`mini_vllm/platform.py:124-137`）先问 `compile_enabled()`（`:116-121`），
后者在没有 `MINI_VLLM_COMPILE` 环境变量时返回 `torch.cuda.is_available()`。
本机 **CUDA 不可用、变量未设**，所以装饰器把原函数原样返回：实测 `forward` 的类型是普通
`function`、没有 `__wrapped__`。也就是说"本模块被 torch.compile 融合"这件事
**在这台机器上从来没发生过**。

**3）数值上无可挑剔：8/8 位精确。**
拿手写参照 `silu(x[..., :n/2]) * x[..., n/2:]` 逐个比：`float32` 与 `float64` 各 4 种形状
（`(2,8)`、`(3,16)`、`(1,2)`、`(5,64)`）共 **8** 组，`torch.equal` **8/8 为真**、
最大绝对差 **0.0**。输出末维减半、dtype 不变；转置来的非连续输入、以及 `(0,8)` 空张量都能正常返回。

**4）一个没被断言的前提：末维必须是偶数。**
`_chunk(x, 2, -1)` 在末维为奇数时切成 **4 + 3**，于是 `silu(4) * 3` 直接抛
`RuntimeError: The size of tensor a (4) must match the size of tensor b (3)`。
而类文档串写的是 `silu(x[:d]) * x[d:]`——奇数维下这两个式子本来就不一样
（`chunk` 取上整，切片取一半）。Qwen3 的 `gate_up_proj` 把 `intermediate_size` 乘 2 再切，
永远是偶数，所以这条路径在本仓库里触发不到，**代码里也没有任何 assert 在守它**。

**5）两个别名让 monkeypatch 失效。**
把 `torch.nn.functional.silu` 换成一个返回零的替身，`forward` 的输出**不变**
（`(0,0)` 仍是 `0.7311`）；把 `torch.chunk` 换成会抛异常的替身，`forward` 照样跑通。
原因是两个名字在 import 时就绑成了模块全局量（`_silu`/`_chunk` 与装饰后的函数同属一个 `__globals__`）。
对测试是好事（打桩打不到它），对"临时替换算子做实验"是坏事。

**6）有一次写过、测过、但没合入的原位版本。**
提交 `5da0d2eb`（2026-12-02，"perf(activation): activate the SwiGLU gate in place"）
把 `forward` 改成 `_silu(gate, inplace=True).mul_(up)`，并加了一份 **128 行**的测试
`tests/test_activation_inplace_silu.py`（合计 +22/−3 与 +128）。
但 `git merge-base --is-ancestor 5da0d2eb prerelease` 是 **NO**：它只挂在
`bench-dev-improved-210135-agent1` 上，**从来没有进过 prerelease**。
于是今天 prerelease 上跑的仍是分配式实现，而当前树里 **0** 个测试文件提到 `SiluAndMul` 或 `silu`。

**7）复算它的数字：缺页数一模一样，时间差 10 倍。**
那个提交的文档串写着"2048 token 预填时 2 × 25 MB/层、实测 **12,256** 次缺页、**11.97 ms** 对算术本身的 **1.42 ms**"。
我按同样规模（`T=2048`、`I=3072`，`[T, 2I]` = 2048×6144 fp32，单个临时张量 **25.17 MB**）在本机重跑：

- 分配式：**每次都是 12,256 次 minor fault**（9/9 次完全相同），耗时最小 **9.65 ms**、中位 **10.19 ms**；
- 原位式：minor fault **0** 次（9/9），耗时最小 **0.91 ms**、中位 **1.09 ms**；
- 两者输出 `torch.equal` 为 **真**（原位版确实 bit-exact），且 `.mul_` 把结果写回输入的 gate 半区。

**12,256 这个数一次不差地复现了**，时间量级也对（我这边是 9.65 对 0.91，约为 11 倍；它写的是 11.97 对 1.42）。
但把线程数降到 **1** 之后差距几乎消失：分配式 **11.25 ms** 对原位式 **9.94 ms**，
且两边 minor fault 都是 0——说明这 12,256 次缺页的代价是**多线程分配路径**的特征，不是算术本身。

**口径。** ①数值对照的参照式是手写切片乘法，不是另一份张量库实现；
②"位精确"用 `torch.equal`（逐元素全等），不是容差比较；
③计时是进程内 `perf_counter`，先做 3 轮预热再交替 A/B 各 9 次，取最小与中位数；
④缺页用 `resource.getrusage(RUSAGE_SELF).ru_minflt` 的差值，**只覆盖本进程**；
⑤预填规模取 `Qwen3-0.6B` 的 `intermediate_size=3072` 与 2048 token，是微基准，不是模型端到端；
⑥"未合入"用 `git merge-base --is-ancestor` 判定，不以分支名推断。

**这条口径抓不到什么。**

1. 第 7 条量的是**单个算子**在合成张量上的表现，不是它在模型里的贡献：一次 MLP 的
   端到端收益还要看 `down_proj`、注意力与调度，本节**没有**跑模型，也没有跑门禁。
2. 我的机器是 16 线程、负载不干净；9.65/0.91 这两个数与提交里的 11.97/1.42 **不是同一时刻的同一台机器**，
   只能比量级，不能当复现凭证。
3. 第 4 条只说明了奇数末维会抛错，**没有**验证真实模型里是否存在奇数维（我只看了 Qwen3 的写法）。
4. 第 6 条只说明那个提交不是 prerelease 的祖先，**没有**追它为什么没合入——是门禁没过、还是根本没人提，
   本节没有查 ledger 里 210135 那一轮。
5. `@maybe_compile` 在 GPU 上会做什么、以及 `dynamic` 参数的影响，本节只读了代码，**没有**条件实测。
6. 我没有读那份 128 行测试的内容，所以"它测了哪些边界"未知；第 3、4 条的 8 组形状是我自己挑的。

一句话：这个 20 行的算子**数值 8/8 位精确**、但**末维偶数这个前提没有任何断言**，
而一次曾写好（+22/−3 与 128 行测试）的原位优化**从未合入 prerelease**——
它文档串里的 **12,256 次缺页**在本机 9/9 次一字不差地复现，代价是 **9.65 ms 对 0.91 ms**，
且这个差在单线程下消失。

### 7.188 `bench_cpu` 的 tier 只砍得动 4 个族：归档的 20 行里 2 行 tier 是 `custom`，而 `env.json` 记的是另一次调用

`benchmarks/results/summary.csv` 那 20 行是所有 B1/B2/B3 论述的唯一原始数据，`RESULTS.md` 与
`figs/*.svg` 都是它的投影。但"这 20 行是怎么跑出来的"从来没有记在产物里：CSV 没有 `reps` 列，
`env.json` 只在**文件不存在时**写一次（`benchmarks/bench_cpu.py:1282-1285`，注释自己写着
"a later partial rerun must not clobber the first env"），而 `summary.csv` 默认是**追加**
（`:1276-1281`，只有 `--fresh` 才先 `reset_outputs`）。这一节把 tier 的映射、每个族的采样点数、
`reps` 的归属和这两份元数据的归属全部数出来。

**静态面：10 个族、3 个 tier，`all` 与 `full` 是同一个列表。** `SCENARIOS`（`:1141-1152`）
按 S0–S9 注册 10 个函数；`TIERS`（`:1154-1158`）只有 `smoke`（4 族）、`core`（7 族）、
`full`（10 族）三个键。实测 `resolve_scenarios`（`:1161-1170`）对 `all` 与 `full` 返回
**逐项相同**的 10 元素列表（`all` 走 `list(SCENARIOS)`，`:1168-1169`），所以文档里的
"`all`" 与 "`full`" 是同一个东西，而 `smoke`/`core` 都含 `S0`——`S0` 又 `return []`
（`:813`），只写 `hw.json` 不写 CSV 行。

| 族 | 位置 | smoke | core | full | reps 来自 |
| --- | --- | --- | --- | --- | --- |
| S0 hw 探针 | `:746` | 1 次调用 0 行 | 0 行 | 0 行 | 无 |
| S1 线程扫描 | `:834` | 2 点 | 6 点 | 6 点 | `ctx.reps`（`:851`） |
| S2 批大小扫描 | `:860` | 2 点 | 5 点 | 5 点 | `ctx.reps`（`:869`） |
| S3 提示长度 | `:875` | 1 点 | 3 点 | 3 点 | `ctx.reps`（`:890`） |
| S4 输出长度 | `:1007` | 不在 | 不在 | 4 点 | 硬编码 1（`:1017`） |
| S5 dtype | `:931` | 不在 | 不在 | 2 点 | 硬编码 1（`:950`） |
| S6 前缀缓存 | `:959` | 不在 | 2 点 | 2 点 | 硬编码 1（`:980`） |
| S7 chunk 预算 | `:987` | 不在 | 不在 | 3 点 | 硬编码 1（`:1000`） |
| S8 容量 | `:896` | 不在 | 2 点 | 2 点 | 硬编码 1（`:904`） |
| S9 HTTP 并发 | `:1049` | 不在 | 2 点 | 2 点 | 不走 `_point`（`:1101-1116`） |
| 合计 CSV 行 | | **5** | **20** | **29** | |

S5 的 2 点按本机 `hw.json` 记：`bf16_emulated` 为真（bf16 GEMM 0.6 GFLOPS 对 fp32 882.9 GFLOPS），
`scenario_dtype`（`:931-948`）因此只跑 `float32` 一个 dtype × B=1/8 两点；换一台有原生 bf16 的机器
`full` 会是 31 点。tier 只被 4 个族读到：S1（`:839-840`）、S2（`:863`）、S3（`:884`）、S9（`:1079`），
S4/S5/S6/S7/S8 的扫描点与 tier 无关。**S9 的 `smoke` 分支进不去**：`S9` 不在
`TIERS["smoke"]` 里，手工 `--scenario S9` 时 `ctx.tier` 是 `custom`，所以 `:1079` 那个
`(1,) if ctx.tier == "smoke"` 是死码。

**`reps` 只对 4 个族生效。** `--reps` 默认 2（`:1242`），只有 S1/S2/S3/S4 把它传给 `_point`
（`ctx.reps`），S5/S6/S7/S8 硬编码 `reps=1`，S9 自己拼 `summarize`、根本不经过 `_point`。
归档 `raw/` 实测 34 个 jsonl：14 个点各 2 份 + 6 个点各 1 份（S6 2 点、S8 2 点、S9 2 点各 1 份），
与静态表一致。而 `summary.csv` 的 26 列里（`SUMMARY_COLUMNS`，`:506-515` 的 `write_summary`）
**没有 `reps` 列**，`_point` 只把 `reps` 塞进 raw 行（`:683`）；S9 的 raw 连 `_r<下标>` 命名都不遵守，
文件是 `S9_C1.jsonl` / `S9_C8.jsonl`（`:1117`）。所以"这一行是 2 个样本的中位数还是 1 个样本"
只能靠数 raw 文件，CSV 里查不到。

**归档 20 行对不上任何一次 `core` 调用。** 现有 20 行依次是 S1×6、S2×5、S3×3、S8×2、S9×2、
S6on×1、S6off×1；`TIERS["core"]` 的顺序是 `S0,S1,S2,S3,S6,S8,S9`，所以一次 `core` 跑出来的
S6 两行应该落在 S8 之前（第 15-16 行），实际却在最后（第 19-20 行），且这两行的 `tier` 列是
`custom` 而其余 18 行是 `core`。`ctx.tier` 只在 `--scenario` 不属于 `TIERS` 时才等于 `custom`
（`:1207`），所以这两行来自另一次 `--scenario S6` 调用，是同一次追加写进同一份 CSV 的。
`env.json` 的 `extra` 正好记着那次调用：`tier=custom`、`scenarios=["S6"]`、`reps=2`——它既解释不了
那 18 行的 `core`，也用 `reps=2` 高估了 6 个单样本点。结论：**"20 行 = 一次 core 跑出来的快照"
这个读法不成立**，它们是至少两次调用的拼接，能证明的只是每一行自身的数值。

**失败行只填 3 个格子。** `main()` 捕获场景异常后写一行
`{"scenario": 名, "tier": ..., "status": "failed: ..."}`（`:1289-1294`）；实测这样一行在 26 列里
只有 `scenario`/`tier`/`status` 3 个非空，其余 23 个是空串，且不写 `reps`、不写 `out_tok_s`。
按 `out_tok_s` 排序或求均值的下游（`RESULTS.md` 由 `make_report.py` 生成）会把它当空值，
而不是当"这一族整体没跑成"。另外 `--fresh` 的清理列表里含 `RESULTS.md`（`:1178`），但
`bench_cpu.py` 全文再没有第二处提到它——它删一份自己从不生成的文件，`--fresh` 之后要等
`make_report.py` 重跑，报告才回来。

**口径。** ①"点数"是静态可数的：族函数里的扫描元组 + `smoke` 分支 + 单次调用，S5 按本机
`hw.json` 的 `bf16_emulated=true` 记 1 个 dtype；②"reps 生效"以 `raw/*.jsonl` 的文件数反推
（每点一个文件，文件名带 `_r<下标>`，`:638-683`），不以 CSV 为准；③"来自另一次调用"的判据只有
CSV 的 `tier` 列、行序和 `env.json` 的 `extra` 字段，都是产物里的字段，不是运行日志；④全部数值
来自读现有产物 + 读代码，本节没有启动一次 engine；⑤行序对照的是 `TIERS` 的列表顺序，不是文件
mtime（mtime 只用来确认 S6 的 raw 晚于 S9 的 raw）；⑥`custom` 的唯一来源是 `:1207` 的那个
条件表达式，没有别的赋值点。

**这条口径抓不到什么。** (1) 没有真跑 `smoke`/`core`/`full`，实际耗时与各族失败率都不知道；
(2) `bf16_emulated` 取的是 11-29 的 `hw.json` 快照而不是今天测的，`full` 的点数随机器变；
(3) "两次调用"是产物字段间的矛盾推出来的，没有运行日志佐证，也没解释 `env.json` 为什么归 S6 那次
（代码允许任一顺序）；(4) S9 的 `smoke` 分支是死码这一条是静态读出来的，没有把 `ctx.tier` 改成
`smoke` 去实测；(5) 失败行只直接调了一次 `write_summary` 合成，没有让真实场景抛异常；
(6) 没有核对 `RESULTS.md`/`figs/*.svg` 与这 20 行的逐行对应，也没有量化"CI 的 smoke 只覆盖 5 行
而归档是 20 行"对任何结论的影响。

### 7.189 tp>1 在 CPU 上第 83 行就被拒绝：nccl 装不出来、gloo 装着但不用，而两处 `all_reduce` 没有任何测试跑到

`mini_vllm/utils/parallel.py` 全文 26 行（`wc -l` 记 25）、3 个函数、2 个模块级全局
（`_TP_RANK`/`_TP_SIZE`，`:10-11`），runbook 里此前 0 处引用过这三个函数名。它是整个张量并行
（tp）的唯一状态源：`init_parallel_state`（`:14-17`）写，`get_tp_rank`/`get_tp_size`（`:20-21`、
`:24-25`）读，**没有复位函数**。这一节量它在本机（单进程、无 CUDA）能走到哪一步，以及分片
算术本身对不对。

**状态在构造时快照，不是每次调用现读。** `LinearBase.__init__` 把 `get_tp_rank()`/`get_tp_size()`
存进 `self.tp_rank`/`self.tp_size`（`mini_vllm/layers/linear.py:124-125`），`VocabParallelEmbedding`
同样（`mini_vllm/layers/embed_head.py:16-17`）。实测：先 `init_parallel_state(0, 1)` 建一个
`RowParallelLinear(8, 4)`，再把全局改成 tp=2——这个旧层的 `tp_size` 仍是 1、forward 照常返回
`(2, 4)`，而同一时刻全局 `get_tp_size()` 是 2、新建的层 `tp_size` 是 2。所以"改全局就能改已有层"
不成立，测试里必须自己 try/finally 复位（`tests/test_loader_refuses_shape_broadcast.py:145-156`
就是这么做的）。

**CPU 上 tp>1 是被显式拒绝的。** `ModelRunner` 把 `config.tensor_parallel_size` 记成
`world_size`（`mini_vllm/engine/model_runner.py:77`），然后在 `:81-83`
`if self.world_size > 1: if not is_cuda(self.device): raise NotImplementedError("tensor parallelism requires a CUDA device")`
——不是"跑起来才发现缺通信库"。再往下 `:84-86` 才 `init_process_group("nccl", "tcp://localhost:2333", ...)`：
后端硬编码 `nccl`、端口硬编码 2333，没有 `gloo` 分支。本机实测
`torch.distributed.is_nccl_available()` 是 `False`、`is_gloo_available()` 是 `True`、
`is_initialized()` 是 `False`——即"CPU 上 tp 只能走 gloo"，而这份代码既不选 gloo，也在更早的
`:83` 就把非 CUDA 设备挡掉了。

**分片算术离线可验，且是对的。** 不建引擎、不建进程组，只用手写张量调 `weight_loader` 与
`_linear`，tp=2 实测：

| 层 | 全量权重 | 两块 shard | 拼回全量 | 前向对照 |
| --- | --- | --- | --- | --- |
| `ColumnParallelLinear(8, 6)` | `(6, 8)` | `(3, 8)` + `(3, 8)` | `cat(dim=0)` 位等 | `cat(dim=-1)` 与全量 `maxdiff` 0.0 |
| `RowParallelLinear(8, 4)` | `(4, 8)` | `(4, 4)` + `(4, 4)` | `cat(dim=1)` 位等 | 两块部分积求和与全量 `maxdiff` 2.4e-07 |

`RowParallelLinear` 的每个 rank 吃输入的一个切片（`:221` 把 `input_size` 除以 tp），两块部分积
相加才等于全量——这正好说明为什么它的 `forward` 里需要集合通信（`:234-236`）。

**但两处 `all_reduce` 在本进程里一次都跑不到。** 全仓 `dist.*` 调用点只有 2 个：
`mini_vllm/layers/linear.py:236` 与 `mini_vllm/layers/embed_head.py:55`。实测 tp=2 直接调
`RowParallelLinear.forward` 抛 `ValueError: Default process group has not been initialized, please
make sure to call init_process_group.`——而 `tests/` 里引用 `init_parallel_state` 的只有
`test_loader_refuses_shape_broadcast.py` 与 `test_vocab_table_row_mismatch.py` 两个文件，`grep`
`all_reduce` 在 `tests/` 下 0 命中。所以测试覆盖的是"分片切片对不对"，不是"求和对不对"。

**约束面是一条整除断言。** `divide`（`mini_vllm/layers/linear.py:11-13`）只有一句
`assert numerator % denominator == 0`：`divide(100, 3)` 抛 `AssertionError: 100 not divisible by 3`。
QKV 用它除头数（`:194-196`），于是 tp=2 时 4 个 q 头 / 2 个 kv 头变成 2 / 1、权重 `(8, 8)`；
tp=4 配 2 个 kv 头直接 `AssertionError: 2 not divisible by 4`——**KV 头不做跨 rank 复制**，
tp 必须整除 `num_kv_heads`，这比"KV 头可以少于 tp"的常见约定更严。

**口径。** ①"分片算术"是手写张量 + `weight_loader`/`_linear`，不经过 `forward` 的集合通信，也不建
`ModelRunner`；②"位等"用 `torch.equal`，浮点求和的对照用 `maxdiff`，两者不混用；③tp 状态只在本
进程里改，探针结束时把全局复位回 `(0, 1)`（实测末行 `0 1`），不写仓库任何文件；④"测试没跑到"的
判据是 `tests/` 下 `all_reduce` 的 0 次文本命中，不是覆盖率工具；⑤`nccl`/`gloo` 可用性是
`torch.distributed` 自报的布尔值，不代表装上 GPU 后仍如此；⑥所有行号都指
`mini_vllm/utils/parallel.py`、`mini_vllm/layers/linear.py`、`mini_vllm/layers/embed_head.py`、
`mini_vllm/engine/model_runner.py` 这四个文件自身。

**这条口径抓不到什么。** (1) 没有真的起两个进程跑 tp=2，`init_process_group` 与集合通信一次都没
执行；(2) 没有 CUDA 机器，`:83` 那句 `NotImplementedError` 是用 `is_cuda` 的静态分支 + 本机
`nccl_available=False` 推的，不是跑出来的；(3) 手写形状是 `(6,8)`/`(4,8)` 这种玩具尺寸，真实
`[151936, 1024]` 的 LM head 与 `(16, 8)` 的 QKV 在 tp=2 下的数值没测；(4) 只验了 tp=2，tp=4/8
与 `MergedColumnParallelLinear` 的多 shard 偏移没验；(5) 没有量化"部分积求和"的浮点误差在长
上下文累积后对 logits 的影响，只报了一次 `maxdiff`；(6) 没有检查 `dist.all_reduce` 之外是否还有
隐式跨 rank 依赖（例如 `mask` 的构造），那部分只在 `embed_head` 的 tp>1 分支里。

### 7.190 CPU 上的 KV 池是 `min(最坏情况, 剩余内存×0.5/块字节)`：0.9 的利用率被砍成 0.5，本机 362 块 = 19.8 GiB

`Config.num_kvcache_blocks` 的默认值是 `-1`（`mini_vllm/config.py:46`），意思"按可用内存算"。
真算的地方只有一处：`mini_vllm/engine/model_runner.py:233-252`。这一段有两条路径，本机
（`is_cuda()` 为假、`cuda_device_count()` 为 0）只走 else 分支：

- CUDA：`torch.cuda.mem_get_info()` + `memory_stats()` 的 peak/current 反推（`:235-241`），
  利用率直接乘在 `total` 上；
- CPU：`worst_case = ceil(max_model_len / block_size) * max_num_seqs`，
  `budget = available_memory_bytes() * min(0.5, gpu_memory_utilization)`，
  取 `min(worst_case, budget // block_bytes)`（`:246-252`）。

`available_memory_bytes()`（`mini_vllm/platform.py:247-257`）在 CPU 上是
`min(MemAvailable, cgroup headroom)`：`MemAvailable` 来自 `/proc/meminfo`（`:140`），
headroom 来自 cgroup v2 的 `memory.max - memory.current`（`:155-245`）。块字节由
KV 张量的形状决定（`:270-280`：`2 × 层数 × 块数 × block_size × kv_heads × head_dim × dtype`）。

**本机实测（Qwen3-0.6B：28 层、8 个 KV 头、head_dim 128、`max_position_embeddings` 40960）。**
`MemAvailable` 39.7 GiB、cgroup headroom 为 `None`（这台机器没有 `MemoryMax`），
fp32 的块字节 58,720,256 B（56.0 MiB），bf16 一半（28.0 MiB）。按 `:246-252` 复算：

| dtype | 利用率 | max_model_len / max_num_seqs | worst_case | 预算块数 | 实得块数 | 占字节 |
| --- | --- | --- | --- | --- | --- | --- |
| fp32 | 0.9 | 40960 / 512 | 81,920 | 362 | **362** | 19.8 GiB |
| fp32 | 0.5 | 40960 / 512 | 81,920 | 362 | **362** | 19.8 GiB |
| fp32 | 0.4 | 40960 / 512 | 81,920 | 290 | **290** | 15.9 GiB |
| fp32 | 0.1 | 40960 / 512 | 81,920 | 72 | **72** | 3.9 GiB |
| fp32 | 0.9 | 4096 / 8 | 128 | 362 | **128** | 7.0 GiB |
| bf16 | 0.9 | 40960 / 512 | 81,920 | 725 | **725** | 19.8 GiB |

三条能直接读出来的结论：

1. **默认 0.9 与 0.5 完全同值**（都是 362 块），因为 CPU 分支写的是 `min(0.5, util)`：利用率
   这个旋钮在 CPU 上只在 **低于 0.5** 时才起作用（0.4→290、0.1→72）。代码注释里"0.5 的上限让
   出厂默认 0.9 与旧行为逐位相同"（`:243-245`）就是这个意思。
2. **`worst_case` 只在批小/上下文短时才当上界**：4096/8 的配置下最坏情况只要 128 块（7.0 GiB），
   于是池子按"最坏情况"给，而不是按 RAM 给；40960/512 时最坏情况 81,920 块远大于预算，
   起作用的变成 RAM。
3. **把利用率调低会先把启动变成失败**：fp32 + `util=0.1` + 40960/512 只得到 72 块，而
   `min_blocks = ceil(40960/256) = 160`（`:260-268`），于是 `:262-268` 那条
   "cannot hold a single sequence of max_model_len=... tokens" 会直接抛 `RuntimeError`——
   "调低利用率以防 OOM"在长上下文配置下不是变慢，是起不来。

另外两点：bf16 下块字节减半、块数翻倍（362→725），但**占用的字节预算不变**（都是 19.8 GiB），
所以池子大小由 RAM 决定、由 dtype 决定的是"能装多少 token 的倍数"；这台机器的
`cgroup_memory_headroom_bytes()` 返回 `None`，即容器限内存的兜底在本机是空转，
`available_memory_bytes()` 直接等于主机级的 `MemAvailable`。

**口径。** ① 块字节按 `:270-280` 的 `torch.empty` 形状手算（`2 × 28 × 256 × 8 × 128 × 元素字节`），
不是从进程 RSS 反推的；② 利用率/上下文档位是按 `:246-252` 的公式**复算**，没有启动引擎；
③ `MemAvailable` 与 headroom 通过 `mini_vllm.platform` 的公开函数读，读数随机器负载变化；
④ 表格里的 max_model_len 取模型的 `max_position_embeddings`（`mini_vllm/config.py:77-81`
会把 `None` 解析成它）；⑤ bf16 那两行只换元素字节，其余输入不变；⑥"起不来"是按
`:260-268` 的判定条件推的，不是跑出来的异常。

**这条口径抓不到什么。** (1) 没有真启动引擎去核对 `config.num_kvcache_blocks` 的最终值，
也没有看 `kv_cache` 张量实际占用；(2) 没有 cgroup 受限的容器里测 headroom 分支（本机返回
`None`，这条路径全程空转）；(3) 没有测 OOM：19.8 GiB 的池子在 39.7 GiB 的机器上会不会和
权重/激活一起触顶，本节只算了预算；(4) 只算了 fp32/bf16 两种 dtype，fp8/量化 checkpoint 的
块字节没算；(5) `worst_case` 用的是 `max_num_seqs` 这个名义上限，真实并发上限还受
`max_num_batched_tokens` 约束，两者不一致时的实际峰值块数没量；(6) 没有 tp>1 的复算——
tp>1 在本机 `:83` 就被拒绝，KV 按头切分的情形完全没覆盖。

### 7.191 4490 个用例全部是平铺的模块级函数：0 个 `Test` 类、0 处 `unittest`、0 个嵌套 `def test_`；参数化展开只发生在 38/430 个模块里

`tests/` 下 433 个 `.py`，去掉 3 个不是测试模块的（`conftest.py` 55 行、`__init__.py` 0 行、`tiny_model.py` 86 行）正好 **430** 个 `test_*.py`，`pytest --collect-only -q` 收 **4490** 个 node id，全仓库 `pytest.json` 每轮手写的 `suite_size: 4490` 与它一致。

把 430 个模块丢进 `ast` 数一遍，4271 个 `def test_` 的分布是这样的：

| 位置 | 数量 |
| --- | --- |
| 模块顶层 `def test_` | 4271 |
| `class Test*` 里的方法 | 0 |
| `class Test*` 本身 | 0 |
| 别的函数体里嵌套的 `def test_` | 0 |
| `import unittest` 的模块 | 0 |
| `unittest.TestCase` 子类 | 0 |

也就是说这套 4490 个用例的测试**没有第二种组织方式**：没有 `unittest` 风格的类，没有把共用步骤包成一个类的方法，也没有"外层函数里 define 一个 `test_` 从而根本不进收集"的死用例（这一项最容易出错，因为 pytest 只收模块名 `test_*.py` 里的模块级函数和 `Test*` 类内方法，嵌在普通函数里的 `test_` 会被静默丢掉）。node id 里除了 `::test_...` 之外没有任何类段。

4271 个函数怎么变成 4490 个 node id：差额 **219** 条全部由 `@pytest.mark.parametrize` 展开，而且集中在少数模块：

| 模块 | 收集数 | 函数数 | 展开 |
| --- | --- | --- | --- |
| `test_sampling_params_finite.py` | 40 | 8 | +32 |
| `test_ledger_g4_structural.py` | 30 | 13 | +17 |
| `test_make_report.py` | 86 | 71 | +15 |
| `test_config_dtype_validation.py` | 20 | 8 | +12 |
| `test_prelease_publish_commit_scope.py` | 18 | 7 | +11 |
| `test_linear_layout.py` | 14 | 5 | +9 |
| `test_dashboard_accepted_predicate.py` | 17 | 9 | +8 |
| `test_ledger_g1_gate.py` | 15 | 7 | +8 |

展开数大于 0 的模块只有 **38** 个，另外 392 个是"一个函数一个 node id"。收集数最多的五个模块是 `test_make_report.py` 86、`test_check_evidence.py` 55（函数数也是 55，零展开，纯复制式写法）、`test_check_evidence_ledger.py` 50（同为零展开）、`test_benchmarks.py` 44（38 函数 +6）、`test_sampling_params_finite.py` 40。全仓库模块级 `@pytest.fixture` 也是 **38** 个，和"会展开的模块数"同为 38，但两者不是同一批模块——夹具几乎都堆在 `conftest.py` 那 5 个之外的单文件里。

**口径。** ①统计对象是 `tests/*.py`（一层 glob，不含 `tests/js/` 与子目录），共 433 个文件、4472 条 `ast` 节点里挑 `name.startswith("test")` 的 4271 个函数；②"展开"= 该文件 `--collect-only` 的行数减该文件 `ast` 函数数，总和必须等于 4490−4271=219，实测对得上；③收集数取自一次 `pytest tests --collect-only -q`（1.9 s），不跑用例本体，所以本节与"整套跑多久"无关；④`class Test*` 与嵌套 `def test_` 的判定用 `ast` 的 `ClassDef`/`FunctionDef` 层级，不看缩进文本；⑤`unittest` 用两路交叉验证：`grep -l "import unittest"` 命中 0 个文件、`grep "unittest.TestCase"` 命中 0 行；⑥`@pytest.fixture` 只数模块顶层的，不数类内或 `conftest` 之外的间接夹具。

**这条口径抓不到什么。** (1) 它数的是 node id 数量，不是断言数量——一个 +32 的展开模块可能每一格只断一个布尔值，而一个零展开的 55 函数模块可能每个函数断十几条；(2) `ast` 数函数数不区分 `def`、`async def` 与 `staticmethod`，本仓库恰好没有后两种混进来的情况，但换仓库这条口径会失真；(3) 219 这个差额只能说明"参数化很少用"，不能说明"重复代码多"——392 个零展开模块里可能本来就该各写各的；(4) 它完全不看 skip/xfail：被 `@pytest.mark.skip` 打掉的用例照样进收集、照样算在 4490 里，所以 4490 是上限而不是实跑数；(5) 38 与 38 的巧合不是因果关系，本节没有证明夹具数量和参数化使用之间有机制联系；(6) 收集数依赖 `pyproject.toml` 的 `testpaths = ["tests"]`，任何在别的目录里定义 test 模块的写法都不会进这 4490。

### 7.192 四个请求模型 21 个字段里只有 1 个全仓从不按名字读（`max_completion_tokens`，靠属性转发），`stream_options` 只认一个键

`mini_vllm/server/protocol.py`（102 行）定义 5 个 pydantic 模型，其中 4 个是请求体：`CompletionRequest` 16 个字段、`ChatCompletionRequest` 18 个、`TokenizeRequest` 3 个、`DetokenizeRequest` 3 个，去掉重名共 **21** 个不同字段名。把 `mini_vllm/` 下除 `protocol.py` 之外的每个 `.py` 用 `ast` 走一遍、对每个 `ast.Attribute` 的 `attr` 计数，21 个名字里有 20 个至少被读过一次，唯一 **0 次**的是 `max_completion_tokens`。

它不是没人管，而是改了名才被读：`ChatCompletionRequest.effective_max_tokens`（`protocol.py:78-80`）返回 `self.max_completion_tokens or self.max_tokens`，而全仓唯一的消费点是 `api_server.py:172`——

```
body.effective_max_tokens if isinstance(body, ChatCompletionRequest) else body.max_tokens
```

也就是说这条"新名字优先、老名字兜底"的别名规则只写在属性里一次，读点只有一处，而且对 `CompletionRequest` 走的是另一条分支（`CompletionRequest` 压根没有 `max_completion_tokens` 字段，传了会被 `extra="allow"` 静默收下再丢掉）。`_LENIENT`（`protocol.py:9`）就是为此存在的：注释直说 OpenAI 客户端会带一堆本仓不实现的参数，所以未知字段一律放行而不是 422。

按名字读到的次数（同名属性在别处也会被计，见口径②）：

| 字段 | 读点 | 首个位置 |
| --- | --- | --- |
| `model` | 29 | `config.py:53` |
| `stop` | 19 | `sampling_params.py:148` |
| `stop_token_ids` | 16 | `sampling_params.py:186` |
| `seed` | 14 | `sampling_params.py:138` |
| `min_tokens` | 13 | `sampling_params.py:115` |
| `prompt` | 10 | `async_engine.py:340` |
| `top_k` | 9 | `sampling_params.py:125` |
| `n` | 7 | `api_server.py:174` |
| `max_tokens` | 6 | `sampling_params.py:114` |
| `temperature` | 6 | `sampling_params.py:109` |
| `skip_special_tokens` | 6 | `async_engine.py:359` |
| `top_p` | 5 | `sampling_params.py:110` |
| `repetition_penalty` | 5 | `sampling_params.py:111` |
| `ignore_eos` | 4 | `scheduler.py:183` |
| `stream` / `stream_options` | 2 / 2 | `api_server.py:436` / `:428` |
| `messages` / `chat_template_kwargs` | 2 / 1 | `api_server.py:557` / `:561` |
| `add_special_tokens` / `tokens` | 1 / 1 | `api_server.py:369` / `:379` |
| `max_completion_tokens` | 0 | —— |

两个字段的读点数值得单独说：

`stream_options` 只有 2 个读点，两处都是同一个表达式 `bool((body.stream_options or {}).get("include_usage"))`（`api_server.py:428`、`:581`）。它是 `dict[str, Any]`，客户端塞 `{"include_usage": true, "chunk_include_usage": ...}` 不会报错，第二个键进不来也发不出去——流式响应到底带不带 `usage` 只由这一个布尔决定。`n` 也是 2 个读点决定两条路径：非流式把 `(i * n + j)` 展平成 job 列表（`api_server.py:430-434`），流式则把 `body.n` 直接传给 `_stream_completions`（`:439`）；候选之间靠 `_candidate_params`（`api_server.py:190` 起）复制出不同的 `seed + j`，但**只有 `seed is not None` 时才复制**，`seed` 为空时所有候选共用同一个 `SamplingParams` 对象，区别仅来自全局 RNG 的连续采样。

**口径。** ①"字段"= 4 个请求模型类体里 `AnnAssign` 的名字，去重后 21 个，不含属性与 `model_config`；②读点用 `ast.Attribute.attr` 的**名字**计数，不区分 `body.stop` 与 `params.stop`，所以上表的数字是"这个名字在全仓被读几次"的上界，不是"这个字段被读几次"——只有 0 次的判定是可靠的，因为名字一次都没出现就不可能被消费；③扫描范围是 `mini_vllm/**/*.py`，排除 `server/protocol.py` 自身（定义处不算读），不含 `tests/`、`scripts/`、`benchmarks/`；④`max_completion_tokens` 的"0 次"是按字段名判定的，属性 `effective_max_tokens` 的 1 个读点（`api_server.py:172`）是另一条链路，本节把两者分开列；⑤`stream_options` 的键只验证了 `include_usage` 一个，`dict` 里其余键没有穷举，结论是"唯一被读的键是它"而不是"只允许它"；⑥`_candidate_params` 的种子错开只在 `seed` 非空时成立，本节没有跑两条候选去核对 `seed+j` 的实际采样结果。

**这条口径抓不到什么。** (1) 名字计数会把不同对象的同名字段叠在一起——`model` 的 29 次里大半是 `config.model` 与 `tokenizer.model`，真正读请求体 `body.model` 的只有 `api_server.py:427`、`:580` 两处；(2) 只统计属性访问，`model_dump()`、`dict(body)`、`getattr(body, name)` 这类动态读取完全落在网外，本仓当前没有这种写法，但换一处就会让"0 次"失真；(3) `extra="allow"` 让未知字段既不报错也不进模型字段表，所以这张 21 行的表**不是** OpenAI 协议的完整面，只是本仓愿意建模的那部分；(4) 本节不判断"字段被读了"是否等于"字段生效"——`top_k = -1` 这类哨兵值读进去之后走哪条分支没有验证；(5) 没有量 `CompletionRequest` 与 `ChatCompletionRequest` 两份 16/18 字段表的漂移会不会导致同一个客户端参数在两条端点上行为不同，只指出了 `max_completion_tokens` 这一处别名差异；(6) 服务的真实行为依赖 pydantic 校验失败时的 422 文案，本节只读了模型定义，没有发请求去对状态码。

### 7.193 `RMSNorm` 的乘法顺序：先把归一化结果转回低精度再乘权重，bf16 下 35% 的元素与"乘完再转"不同

§7.158 已经量过"`RMSNorm` 在低精度输入上回吐 fp32"这件事（`layernorm.py:31-33` 先把 `out` 转回 `orig_dtype`、再乘 fp32 的 `self.weight`，type promotion 把返回值又抬回 fp32）。本节只补那一节没有的三件事：这个乘法顺序本身值多少精度、它和 PyTorch 原生算子是不是同一个数、以及它比原生算子慢多少。

**乘法顺序。** 把同一次 fp32 归一化（`_norm`，`layernorm.py:12-14`）分别按两条支路落地——A：先 `.bfloat16()` 再乘 bf16 权重（就是 `:31-33` 的写法）；B：先乘 fp32 权重再 `.bfloat16()`。`[512, 1024]`、`weight ~ normal(1.0, 0.02)`、种子 0 下，524288 个元素里 **183791** 个不相等（35.1%），最大差 **3.1e-02**。A 是先舍入到 8 位尾数再缩放，B 只在最后舍入一次，所以 A 在数值上是两者中更差的那个；它唯一的收益是"返回值立刻退回低精度"，而这个收益又被 `* self.weight` 的 fp32 提升抵消掉了。

**和原生算子是不是同一个数。** fp32 路径下 `add_rms_forward(x, residual)` 与 `torch.nn.functional.rms_norm(x+residual, (1024,), weight, 1e-6)` **逐位相等**（最大差 `0.0`），对 float64 手算参考的最大差是 7.2e-07。`_norm` 把 `eps` 放在 `rsqrt` 里面（`x * rsqrt(mean(x^2)+eps)`），与 PyTorch 原生算子的定义一致；也就是说这个模块在 fp32 下没有自己发明数值口径。

**慢多少。** 同一个 `[512, 1024]` fp32 输入，`add_rms_forward` 单次 **133.8 µs**（200 次平均，三轮 134.6 / 133.4 / 133.8），等价计算用 `F.rms_norm` 是 **119.0 µs**，差约 12%。差额来自 `pow(2).mean(dim=-1)` 造出的两步临时量（`:13`）和 `out.dtype is not orig_dtype` 那两次判断，不是算法不同。

**口径。** ①形状固定 `[512, 1024]`、`eps=1e-6`、`weight` 用 `normal(1.0, 0.02)` 初始化、随机种子 0；②两条乘法支路都从模块内部的 `_norm` 取 fp32 归一化结果，只有转换时机不同；③"与 float64 参考的最大差"是把同一份输入提到 float64 手算归一化再乘权重；④计时在 16 线程 CPU 单进程跑 200 次取平均、重复 3 轮，含 python 调用开销，`compile_enabled()` 为假时 `@maybe_compile` 原样返回函数（`platform.py:124-139`），本节测的是 eager；⑤3D 输入 `[64, 8, 128]`（q/k norm 的形状）能正常返回同形状，`mean(dim=-1)` 作用在最后一维；⑥bf16 那条用 `x.bfloat16()` 与 `residual.bfloat16()` 输入，比较对象是"fp32 结果再转 bf16"。

**这条口径抓不到什么。** (1) 没有跑真正的 bf16 模型前向，35% 这个比例只说明这一层的舍入次序差异，不代表端到端精度掉多少；(2) 133.8 与 119.0 的差在 `torch.compile` 打开时可能完全消失，本节只测 eager；(3) 0.03125 是单个元素的极端值，没有统计误差分布；(4) 没有构造 `weight` 本身是 bf16 参数（模型整体 `.to(bfloat16())` 之后）的情况，那时输出会留在 bf16，乘法顺序问题依然存在但 dtype 分叉消失；(5) 逐位相等的结论只在 512×1024、fp32、这一份 CPU 环境成立，归约顺序随 shape 变化可能不再逐位一致；(6) 本节没有量"修复顺序"需要改哪几行、也没有提补丁——它是记录，不是提案。


### 7.194 注册表里 4 个架构名只有 2 个实现：Llama/Qwen2/Mistral 都是同一个类把 `use_qk_norm` 置假，`sliding_window` 全仓 0 次读取

`mini_vllm/models/__init__.py` 25 行、`llama.py` 24 行，合起来就是"支持哪些模型"的全部答案：`MODEL_REGISTRY`（`mini_vllm/models/__init__.py:10-15`）列 4 个名字，`get_model_class`（`mini_vllm/models/__init__.py:18-25`）遍历 `hf_config.architectures`，命中就返回，全不命中抛 `ValueError`。4 个名字背后只有 **2 个类**——`Qwen3ForCausalLM` 与 `LlamaForCausalLM`，后者的全部内容是 `use_qk_norm = False`（`llama.py:12-13`），`Qwen2ForCausalLM`（`:16-17`）与 `MistralForCausalLM`（`:20-21`）连这一行都没有，只有 `pass`。

实测（tiny 几何：2 层、hidden 64、4 头 / 2 kv 头、`head_dim` 16、词表 128）：

| 输入 `architectures` | 解析结果 |
| --- | --- |
| `["MistralForCausalLM"]` | `MistralForCausalLM` |
| `["UnknownForCausalLM", "LlamaForCausalLM"]` | `LlamaForCausalLM`（跳过不认识的，继续找） |
| `[]` 与 `None` | `ValueError: unsupported architecture(s) []; supported: [...]` |

**这 4 个名字的差别只有 qk-norm。** `LlamaForCausalLM` 与 `Qwen3ForCausalLM` 在同一份 config 下参数量分别是 90432 与 90496，差 **64** 个——正好 2 层 × 2 个 norm（q、k）× `head_dim` 16。state dict 里只属于 Qwen3 的键有且只有 4 个：`model.layers.{0,1}.self_attn.{q_norm,k_norm}.weight`，`hasattr` 检查也确认 Llama 那侧根本没有 `q_norm` 属性。也就是说"支持 Llama-family"这句话在代码层面等于"把 `qwen3.py` 里的两行归一化关掉"；`Qwen2`/`Mistral` 连关掉的动作都不用做，因为父类已经把类属性置假了。

**Mistral 的定义性特征没人读。** `sliding_window` 在整个 `mini_vllm/` 里出现 **0 次**（`grep -rn sliding_window mini_vllm/ --include=*.py`），`get_model_class` 对 `MistralConfig(sliding_window=128)` 照样返回 `MistralForCausalLM`，而 `MistralForCausalLM is LlamaForCausalLM` 的子类、行为完全一致。所以"能加载 Mistral 权重"是真的，"按 Mistral 的滑动窗口跑"是假的——128 的窗口不会生效，模型会看满整段上下文。这条不是本节独有：Loader 的拒绝规则在 §7.151，但那一节没提架构字段的静默丢弃。

**类属性可以被 config 反向覆盖。** `qwen3.py:166` 是 `use_qk_norm = getattr(config, "use_qk_norm", self.use_qk_norm)`——先看 config、再退回类属性。给 `LlamaConfig` 塞一个 `use_qk_norm=True` 再建 `LlamaForCausalLM`，`q_norm` 就回来了（`hasattr` 为真，参数量 +64），而 Llama 检查点里没有这两组权重，`load_state_dict(..., strict=True)` 直接抛 `RuntimeError`，缺的正是那 4 个键。反过来说，只要 `config.json` 里带了这个字段，类名就不再决定有没有 qk-norm。

**口径。** ①registry 与解析行为直接在 `transformers` 的 `LlamaConfig`/`MistralConfig` 上测，`architectures` 用四种取值分别赋值；②参数量用 `sum(p.numel() for p in model.parameters())`，两侧同一份 config、同一个随机种子；③"只属于 Qwen3 的键"用两份 `state_dict()` 的键集合作差，不看值；④`sliding_window` 的"0 次"是一次 `grep -rn ... mini_vllm/ --include=*.py`，覆盖包内全部 `.py`，不含 `tests/` 与 `scripts/`；⑤`use_qk_norm` 覆盖实验给 config 动态加属性后重建模型，`strict=True` 加载原 Llama 权重；⑥两次建模都在 CPU、eager、fp32 下完成，只做构造与 `state_dict` 比对，没有跑前向。

**这条口径抓不到什么。** (1) 没有跑前向——模型 forward 需要 attention 的 `Context`（`attention.py:279` 要 `block_tables`），所以"qk-norm 让 logits 变多少"这一节没量；(2) 参数量差 64 是 tiny 几何下的数，真实 Qwen3-0.6B 的差是 28 层 × 2 × 128；(3) `sliding_window` 只证明"没人读"，没有证明"忽略它会让输出错"——对短于窗口的序列两者本就一致；(4) 没有检查 `Qwen2` 权重里 `attention_bias=True` 的实际效果，虽然 `qwen3.py:108` 会读这个字段，但那属于 attention 的 bias 路径，本节没测；(5) 注册表只有 4 个名字，本节没有评估"加第 5 个架构"需要改几处，`models/__init__.py` 的注释说只要写模块 + 注册，但没有验证；(6) `architectures` 传 `["Foo"]` 之外的非字符串元素时，`transformers` 的 dataclass 会在赋值阶段就抛 `StrictDataclassFieldValidationError`，这一层校验来自 `transformers` 而不是本仓代码，本节把它当成环境约束而非发现。

### 7.195 `_linear` 的面板路径逐位等于 `F.linear`，但 64M 元素的门槛在 256 MB 权重上把 8 面板换成了更慢的 4 面板（4.81 → 5.99 ms）

`mini_vllm/layers/linear.py:73-110` 的 `_linear` 有两条解码快路：列面板（把权重看成 `[C, out/C, in]` 再 `bmm`）与"只有一行时垫成两行"。`_panel_plan`（`:43-58`）决定走哪条，它有三道前置门：有 bias、非 2 维、不连续、`size(0) % _BMM_PANELS != 0` 全部直接放弃面板；过了门之后才看 `numel() >= _LARGE_WEIGHT_ELEMS`（64_000_000）决定用 4 面板还是 8 面板。

**面板路径不改数值。** 取 `V=65536`、`H=1024`（67.1M 元素，过门槛）的随机权重，`_linear(x, w)` 与 `F.linear(x, w)` 在 M=1/2/4/8 上最大差都是 `0.0`；M=9 超出 `_BMM_PANELS=8`，落到 `F.linear` 也是 `0.0`。小权重 `[512, 1024]` 拿到 8 面板，给同一个权重加上 0 偏置后 `_panel_plan` 返回 `None`——bias 一出现就整条快路关闭。

**门槛与可整除性是两道独立的门。** 行数 62400（63.9M 元素，能被 8 整除）走 8 面板，单行解码 3.85 ms，同一形状 `F.linear` 是 14.47 ms。行数 62500（64.0M 元素，恰好等于门槛，但 62500 % 8 = 4）拿到的是 `None`——它连面板都没进，靠"垫成两行"降到 9.02 ms（`F.linear` 14.23 ms）。行数 62401（%8 = 1）同样 `None`、9.03 ms。也就是说"权重够大就自动变快"不成立：行数不能被 8 整除的 LM head 会整段错过面板路径，而 151936 行（能被 8 与 4 整除）没有这个问题。

**64M 这个门槛在 256 MB 权重上是反向的。** `_BMM_PANELS_LARGE = 4` 的依据写在 `:19-24` 的注释里：622 MB 的 `[151936, 1024]` 头，8 块 78 MB 只跑到 ~34 GB/s、4 块 155 MB 到 ~52 GB/s（M=2 18.2 → 12.0 ms）。但门槛是按元素数设的，任何 ≥64M 元素的权重都会切到 4 面板。实测 65536 行（256 MB、67.1M 元素）单行解码：把 `_BMM_PANELS_LARGE` 临时改成 8 是 **4.81 ms**，用仓库里的 4 是 **5.99 ms**，8 面板反而快 25%。62400 行（240 MB、低于门槛）两设置都走 8 面板，4.66 / 4.60 ms，看不出差别。所以 64M 这条线在 240 MB 到 622 MB 之间存在一段"切到 4 面板反而更慢"的区间，而本节只测了 256 MB 一个点。

**prefill 只解最后一个 token。** `ParallelLMHead.forward`（`embed_head.py:64-77`）在 `context.is_prefill` 时用 `last_indices = context.cu_seqlens_q[1:] - 1`（`:68`）挑行，`x[last_indices].contiguous()` 之后才进 `_linear`。用 `cu_seqlens_q = [0, 3, 7, 12]` 的假上下文实测：12 行输入被挑成 3 行（下标 2/6/11），输出 `[3, 65536]`，且与"先取这三行再 `_linear`"逐位相等；decode 上下文下同样的 5 行输入原样输出 `[5, 65536]`。tp=1 时 `:73-76` 的 `dist.gather` + `torch.cat` 整段不执行（CPU 上 tp>1 本来就被 `model_runner.py:83` 挡掉，见 §7.189）。

**口径。** ①权重用 `torch.randn(rows, 1024)` fp32 现场生成，激活 `torch.randn(1, 1024)`；②等价性比较的是 `_linear` 与 `F.linear` 的逐元素最大差，M 取 1/2/4/8/9；③计时为单进程、20 次平均、先跑一次预热，同一进程内先测 `_linear` 再测 `F.linear`；④"8 面板 vs 4 面板"靠临时改写模块常量 `_BMM_PANELS_LARGE` 后重新 `_panel_plan`，两次测量在同一个权重、同一个进程里；⑤prefill 挑行用假的 `get_context()` 替换（`embed_head.get_context` 被 monkeypatch 成返回带 `is_prefill`/`cu_seqlens_q` 的对象），不经过真实 attention；⑥`65536` 与 `62400` 这两个行数是挑出来的边界样本，不是真实词表。

**这条口径抓不到什么。** (1) 计时抖动不小：62400 行在两次测量里分别是 3.85 ms 与 4.66 ms，25% 的差距与"8 比 4 快"的幅度同量级，256 MB 那组的结论只能算方向性；(2) 没有测 151936 行的真实 LM head（622 MB），所以"注释里的 8→4 是错的"不成立——注释那段很可能对 622 MB 是对的，本节只指出门槛按元素数一刀切会在中间尺寸切错；(3) 面板等价的 `0.0` 是 fp32 下的逐位相等，fp16/bf16 上 `bmm` 与 `gemm` 的累加顺序不同，未必还逐位一致；(4) 没有验证 `cache` 参数（`_linear(x, w, cache=...)`）的 `data_ptr` 复用逻辑，本节全部走 `cache=None`；(5) prefill 实验用的是假的 `cu_seqlens_q`，没有覆盖跨块（一条序列被切成多个 chunk）时 `[1:] - 1` 是否仍指向该序列最后一个 token；(6) 本节没有提出任何改动，也没有跑门禁——它只是记录这条快路的边界条件。

### 7.196 `Context` 是模块级单实例且没有"未设置"哨兵：忘了 `set_context` 时 `get_context()` 静默返回默认值，LM head 会把 12 行当成 12 条 decode 序列

`mini_vllm/utils/context.py` 81 行，做一件事：模型层不接元数据参数，调度步在 forward 前把批布局写进一个**模块全局**，forward 后再清掉。`Context` 是 `@dataclass(slots=True)`（`:13-42`），11 个字段全有默认值：`is_prefill=False`、`cu_seqlens_q/k=None`、`max_seqlen_q/k=0`、`slot_mapping=None`、`context_lens=None`、`block_tables=None`、`mirror_index=None`、`mirror_rows=None`、`decode_memo=None`。`_CONTEXT = Context()`（`:45`）在 import 期就建好，所以 `get_context()`（`:48-49`）**永远不返回 `None`**，连调两次返回同一个对象。

这就意味着"没人设置"和"设置成空"在类型上无法区分。实测：全新进程里 `get_context()` 的字段是 `False/None/None/None/None`；此时调用 `ParallelLMHead(1024, 64)` 的 forward 喂 12 行输入，返回的是 `[12, 1024]`——因为 `is_prefill` 为假，`embed_head.py:66-69` 的"只取每条序列最后一个 token"整段跳过，12 行被当成 12 条各 1 token 的 decode 序列。把同一个输入用 `set_context(True, cu_seqlens_q=torch.tensor([0,3,7,12]))` 标成 prefill 之后再跑，输出才是 `[3, 1024]`。两次都没有任何异常或告警，形状差了 4 倍。

`set_context`（`:52-77`）用 `global _CONTEXT` 重新绑定一个**新的** `Context`，不是逐字段赋值：每次调用后 `id()` 都变，实测 `get_context() is old_context` 为假。这条设计直接支撑了 `decode_memo` 的"步内有效"论证（`attention.py:240` 的注释、`context.py:38-42` 的注释都靠它）——memo 挂在对象上，对象一换 memo 自然作废，不需要任何显式清空。`reset_context()`（`:79-81`）同样是重新绑定一个默认 `Context`，实测调用后 `is_prefill` 回到 `False`、`cu_seqlens_q` 回到 `None`。

调用面很窄：整个包只有 `engine/model_runner.py` 一个文件碰它，3 处 `set_context`（`:518`、`:552`、`:790`）配 2 处 `reset_context`（`:767`、`:803`）。`:518` 与 `:552` 是同一函数里的 prefill / decode 两条分支，共用末尾 `:767` 那一次 reset；`:790` 在 `capture_cudagraph` 的 batch-size 循环里，每轮配一次 `:803` 的 reset。也就是说 reset 数是 2 而不是 3，靠的是"两条分支互斥"这个结构事实，而不是一对一的配对记账。

**口径。** ①字段清单取自 `dataclass` 定义，默认值用 `Context()` 直接打印；②"没 set 时的行为"在全新 import 的进程里做，先调 `get_context()` 再调 `ParallelLMHead(1024, 64)(torch.randn(12, 64))`，不预设任何上下文；③"prefill 对照"用 `set_context(True, cu_seqlens_q=tensor([0,3,7,12]))`，挑行逻辑与 §7.195 同一个入口；④对象身份用 `is` 比较，`id()` 变化用于确认 `set_context` 是重新绑定而非原地写字段；⑤调用点数用 `grep -rn set_context\|reset_context mini_vllm/ --include=*.py` 数，行号即 `model_runner.py` 里的位置；⑥`slots=True` 的 `Context` 不能塞未声明属性，本节没有构造"多一个字段"的实验。

**这条口径抓不到什么。** (1) 没有跑真实的引擎步，所以"`is_prefill` 未设置时下游会怎样"只在 LM head 一处复现，attention 的 `block_tables=None` 路径（`attention.py:279` 会抛 `TypeError`）没有单独测；(2) 单实例意味着同进程两个引擎会互相覆盖上下文，本节只指出这个结构，没有构造双引擎并发；(3) 没有测多线程：`_CONTEXT` 是普通全局而不是 `threading.local` 或 `contextvars`，两个线程各跑一步会互相污染，但本节没有写并发实验；(4) `capture_cudagraph` 的 3 处 set 里 `:790` 只在 CUDA 路径可达，CPU 上永远不执行，本节没有在 GPU 上验证那条配对；(5) 没有量"忘记 reset"的实际后果——`reset_context` 缺失时下一次 `set_context` 同样会覆盖，所以漏调可能完全无害，本节没有给出反例；(6) 11 个字段的类型标注没有被校验，塞错 dtype（例如 `cu_seqlens_q` 传 list）只会在下游某处报错，本节没有逐个试探。

### 7.197 四个输出 dataclass 的 18 个字段：`CompletionOutput.index` 写了 3 次（全是字面量 0）却一处都没读，服务器返回的 choice 下标来自自己的 job 元组

`mini_vllm/engine/outputs.py` 45 行、4 个 `@dataclass`、共 **18** 个字段：`StepOutput` 4 个（`seq`、`token_id`、`finished`、`finish_reason`）、`CompletionOutput` 5 个、`UsageInfo` 3 个、`RequestOutput` 6 个。用 `ast` 扫 `mini_vllm/` 全包，把"构造时按关键字传了几个"与"这个名字被当作属性读了几次"并列出来，有两行特别干净：

| 字段 | 关键字构造次数 | 属性读取次数 |
| --- | --- | --- |
| `CompletionOutput.index` | 3 | **0** |
| `StepOutput.seq` / `.token_id` / `.finished` / `.finish_reason` | 0 / 0 / 0 / 0 | 8 / 2 / 25 / 13 |
| `CompletionOutput.delta` | 2 | 5 |
| `UsageInfo.total_tokens` | 1 | 1 |

**`index` 是一个只写不读的字段。** 引擎里 `CompletionOutput` 一共造了 3 次（`async_engine.py:427`、`:468`、`:498`），三次都写 `index=0`——不是变量，就是字面量 0。全包里 `index` 作为属性一次都没被读过（表里 0 是名字级统计，`.index` 在整个 `mini_vllm/` 中不存在）。与此同时服务器确实要给客户端一个 choice 下标，但下标不是从 `completion.index` 来的：`api_server.py:451` 的 `for (index, _, _, _), result in zip(jobs, results)` 用的是构造 job 时算好的 `i * body.n + j`，流式路径同样用 `worker(index)` 的闭包变量（`:486`、`:640`）。所以对这个仓库来说，`CompletionOutput.index` 是一个永远等于 0、永远没人读的字段；只有当有人把 `CompletionOutput` 当公开对象交给第三方库（例如需要 `index` 来排序 choices）时它才会露出来。

**`StepOutput` 完全靠位置参数。** 4 个字段的关键字构造次数都是 0，因为 3 个构造点（`scheduler.py:197`、`:203`、`:213`）全部写成 `StepOutput(seq, token_id, False, None)` 这种位置形式。字段顺序因此成了隐式契约：`outputs.py:15-17` 的注释说 `token_id` 为 `None` 表示 chunked prefill 还在跑、`finish_reason` 取值是 `"stop" | "length" | "abort"`，但这两条约束都只写在注释里，改字段顺序不会有任何测试或类型检查拦住。

**`delta` 是流式的唯一通道，`usage` 只有一个出口。** `delta` 有 2 个写点（`async_engine.py:471`、`:502`，都在 `_stream` 的分支里）、5 个读点（`api_server.py:513`、`:668-669`、`:671-672`），流式响应里"这一小段新文本"完全靠它；非流式路径不写 `delta`，读到的就是默认的空串，`if completion.delta:` 直接跳过。`UsageInfo` 只在 `async_engine.py:512-519` 的 `_usage` 里构造一次（`prompt_tokens = seq.num_prompt_tokens`、`completion_tokens = seq.num_completion_tokens`、`total_tokens` 是两者之和），三个字段各有 1 次关键字写入；`total_tokens` 全仓只有 1 个读点（`api_server.py:217` 把它塞进响应体），也就是说它没有参与任何记账或校验，只是转发。

**口径。** ①字段清单取自 `outputs.py` 的 4 个 `ClassDef` 体里的 `AnnAssign`，共 18 个；②"关键字构造次数"用 `ast.Call` 的 `func` 名匹配 4 个类名、再数 `keywords`，所以位置参数构造一律记 0；③"属性读取次数"用 `ast.Attribute.attr` 的**名字**统计，不区分对象类型（`finished` 的 25 次里混着 `RequestOutput.finished` 与 `StepOutput.finished`，两者同名）；④扫描范围是 `mini_vllm/**/*.py`，含 `server/`；⑤"`index` 全包没有属性读"额外用 `grep -rn "\.index\b"` 复核过，命中都是别的对象的同名属性或局部变量名，不是 `CompletionOutput.index`；⑥本节的结论全部来自静态扫描，没有跑引擎，也没有核对真实 HTTP 响应里的 `index` 取值。

**这条口径抓不到什么。** (1) 名字级统计会把同名属性叠在一起，所以只有"`index` 读 0 次"这一条是可靠的，其余数字都是上界；(2) 没有检查 `dataclasses.asdict()`/`vars()` 这类动态读取，本仓目前没有这种写法，但第三方序列化器可以绕过属性访问直接拿到 `index`；(3) `index=0` 是字面量的结论只覆盖 3 个构造点，没有排除别处通过 `replace()` 或 `dataclasses.replace` 复制后改值；(4) `StepOutput` 的位置参数顺序没有对应的测试，本节只指出它是隐式契约，没有给出"改顺序会坏在哪"的实证；(5) `delta` 的 5 个读点里有 2 个在 `if` 判空，本节没有量"非流式请求下 `delta` 恒为空串"这一点对响应体的实际影响；(6) `UsageInfo` 的 `prompt_tokens` 直接取 `seq.num_prompt_tokens`，本节没有验证它在 chunked prefill 或前缀缓存命中时是否仍等于 `len(prompt_token_ids)`。

### 7.198 一个 token 的抽签要 4.1 ms/行：CPU 上"非零温度"是 275 倍悬崖，softmax 只占其中 0.4%，而 32 行抽签比 1 行贵 33 倍而不是 1 倍

§7.163 量的是采样器的**语义**（哪个开关在贪心行上不执行、并列怎么补齐、退化行落到哪个支撑集），
并在它的"抓不到什么"第六条里留下一条明账：`_seeded_multinomial` 逐行建生成器的开销没有量。
这一节只量**成本**：把 `Sampler.forward`（`mini_vllm/layers/sampler.py:109-207`）在 32 行 × 151936
词表的 fp32 logits 上反复调用，记录中位数/最小/最大，再把它拆成各阶段单独计时。

**结论先行：整条流水线的成本几乎全部是 `torch.multinomial`。** 32 行贪心 0.49 ms，32 行 `temp=0.7`
134.68 ms，倍率 **275**；而 `softmax`（`:153`）单独只要 0.57 ms，占 `temp=0.7` 那一行的 **0.4%**。
换句话说"开温度"这个动作在 CPU 上买的不是一次归一化，而是一次每行 4 ms 的逐行抽签。

| 配置（B=32，V=151936） | 中位数 ms | 最小 | 最大 |
| --- | --- | --- | --- |
| 贪心 `temp=0` | **0.49** | 0.46 | 0.71 |
| 贪心 + `ban_ids`（min_tokens 屏蔽 eos/stop） | 0.60 | 0.55 | 0.61 |
| 贪心 + `repetition_penalty=1.2` | 3.13 | 3.10 | 3.26 |
| `temp=0.7` | 134.68 | 130.07 | 145.65 |
| `temp=0.7` + `repetition_penalty=1.2` | 152.07 | 143.77 | 169.97 |
| `temp=0.7` + `top_k=1` | 166.42 | 161.63 | 178.10 |
| `temp=0.7` + `top_k=1000` | 179.70 | 175.91 | 182.95 |
| `temp=0.7` + `top_p=1.0`（整批 no-op） | 143.82 | 137.43 | 153.55 |
| `temp=0.7` + `top_p=0.9` | 208.15 | 200.85 | 211.94 |
| `seeded`，32 行都非贪心 | 151.20 | 140.26 | 183.11 |
| `seeded`，前 16 行贪心 | 84.43 | 78.77 | 116.39 |

**拆开看，134.68 ms 里 130.90 ms 是抽签。** 同一批张量上单跑各阶段：`torch.multinomial(probs, 1)`
130.90 ms、`torch.sort`（`_apply_top_p` 用，`:71`）38.39 ms、`torch.topk(k=1000)`（`_apply_top_k`
用，`:28`）2.86 ms、`repetition_penalty` 的逐行 `.unique()` 循环（`:55-64`）2.42 ms、`argmax`
0.91 ms、`softmax` 0.57 ms。**抽签一项就是 `softmax` 的 230 倍**，所以任何"少算一点 softmax"
的优化在这个形状上都看不见。

**抽签不随批走：4.1 ms/行，一条直线。** 只跑 `torch.multinomial(probs, 1)`，B=1/4/8/16/32/64 分别
3.98 / 15.57 / 32.25 / 61.39 / 130.65 / 278.23 ms，即 4.07 / 3.89 / 4.03 / 3.84 / 4.08 / 4.35 ms/行。
64 行比 1 行贵 **70 倍**（行数 64 倍），说明这一步没有任何向量化收益——它是逐行的累积和加二分查找
（CPU 实现的固有形状），批再大也不摊薄。词表也近线性：B=8 时 V=32000 是 6.71 ms、V=151936 是
31.11 ms（词表 4.7 倍 → 时间 4.6 倍），同一批上贪心是 0.065 → 0.249 ms。

**`top_k` 按"批内最大 k"付钱，不按每行自己的 k 付钱。** `top_k=1`（本该最便宜）166.42 ms，
`top_k=1000` 179.70 ms，差 8%，而两者都比裸 `temp=0.7` 贵 32–45 ms——因为 `:28` 的
`torch.topk(logits, max_k, dim=-1)` 拿的是 `int(top_k.max().item())`（`:17`），`max_k=1` 也要走一次
全词表 topk 再按 `k` 取第 `k-1` 个值，而 `k=1000` 的 topk 在这个形状上只比 `k=1` 贵 2.86 ms 级别。
`top_k=1` 的掩码本身是对的：实测活动行只剩 1 个有限值，同批 `-1`（禁用）的那行 10 个值全留着
（`:14-16` 的 `active` 早退保护），全并列行 k=2 保留的是索引 0、1。

**`top_p` 是唯一会走整表排序的开关，代价 38 ms。** `:71` 的 `torch.sort` 在 B=32 上是 38.39 ms，
`top_p=0.9` 相对裸 `temp=0.7` 多 73.5 ms（sort + scatter + cumsum），而 `top_p=1.0` 走 `:69-70` 的
整批早退、只多 9 ms。这 73.5 ms 与"核有多大"无关：`p=0.9` 和 `p=0.999` 都要先排完 151936 个值。

**贪心路径上只有 `repetition_penalty` 不是免费的。** `ban_ids` 的 `index_put`（`:134-143`）只加
0.11 ms；`repetition_penalty` 加 2.64 ms（贪心 0.49 → 3.13），因为它是 `for i in range(logits.size(0))`
的 Python 循环、每行一次 `token_ids[start:end].unique()`（`:55-64`）；而全部等于 1.0 时 `:51` 的
整批早退只要 0.024 ms。注意 `temp=0.7 + repetition_penalty` 是 152.07，比"134.68 + 2.42"多 15 ms，
多出来的部分是 `:54` 的 `logits.clone()` 之后 softmax/抽签吃到了一份新分配的内存。

**`seeded` 逐行建生成器不要钱，成本只跟"非贪心行数"走。** 32 行全非贪心 seeded 151.20 ms，
与同一轮 unseeded 134.68 ms 的差落在 12% 的轮间抖动内（另一次同机运行是 152.00 对 151.47，差 0.3%）；
前 16 行改成贪心后降到 84.43 ms，正好是 151.20 的 56%——`:94-104` 的循环对贪心行直接 `continue`
（`:95-96`），既不建 `torch.Generator` 也不抽签，所以每行一次生成器构造（`:101-102`）量不出来，
被 4 ms/行的抽签完全盖住。这也是对 §7.163 那条明账的回答：**贵的是抽签，不是生成器。**

**口径。** ①全部是 CPU fp32 张量上的直接调用（`torch.set_num_threads(16)`，AMD EPYC 7K62），不经过
HTTP 层、不经过 `LLMEngine`/`Scheduler`，`ban_ids`/`token_ids`/`cu_seqlens` 是手工造的合成输入；
②每个配置 25 次计时取中位数，最小/最大一并列出，因为 `multinomial` 的轮间抖动可达 ±12%；
③logits 是 `torch.randn(32, 151936)`，不是真实模型输出——真实分布更尖，但这几个算子都是 O(V) 全表
扫描，与取值分布无关；④"倍数"一律用同一轮内的中位数相除，不跨轮次相除（跨轮次的绝对值差 10% 以上）；
⑤`top_k`/`top_p` 的"保留"判据与 §7.163 一致（`> -1e30`）；⑥`maybe_compile`（`mini_vllm/platform.py:124-137`）
在 CPU 上不编译，所以这些数字是 eager 路径的成本。

**这条口径抓不到什么。** (1) 没有跑通引擎，所以"B8 一步 101 ms、其中采样 31–35 ms"这个推论只是把
本节的 B=8 数字与 §7.85 的 B8 吞吐做个算术对照，不是实测归因；(2) 没有测 GPU：`torch.multinomial`
在 CUDA 上是另一套实现，4.1 ms/行这个形状完全不适用；(3) 没有测 `float16`/`bfloat16` logits，
`:123` 的 `.float()` 对这两种 dtype 要额外分配，成本未量；(4) `top_p` 的 73.5 ms 是 `p=0.9` 一个点，
本节没有给出"p 多大时 sort 可换成 topk"的规则，也没有验证换掉后分布是否等价；(5) 轮间抖动大到
±12%，所以表里小于 10 ms 的差（例如 `top_p=1.0` 的 +9 ms）不足以判定为真实开销；
(6) 没有测多线程竞争：16 个 torch 线程下 `multinomial` 的逐行实现是否是单线程瓶颈，本节只报
"加了线程也摊不薄"的现象，没有做单线程对照。

### 7.199 解码注意力只有两条零拷贝通道：B=1 的 `_cache_view` 与 160 token 的镜像；镜像窗口刚好盖住 B8 门禁的 144 token，越过它每层要搬 9 MiB

`_naive_decode`（`mini_vllm/layers/attention.py:255-338`）把长度 L 的 KV 拼成 `[B, L, H_kv, D]` 再交给
一次 SDPA，这一步的数据来源有三条，成本差一个数量级以上：**B=1 且块表是从 0 开始的连续升序时**
走 `_cache_view`（`:180-200`）拿零拷贝视图；**B>1 且稠密镜像覆盖得到**时走镜像切片（`:308-322`）；
其余所有情况走 `_gather_cached` / 分页 gather（`:168-177`、`:323-328`），把 `L` 个 token 从页里拷一遍。
本节量这三条通道的实际成本，以及镜像那条通道的窗口到底有多大。

**窗口不是一个整数，是 160 token × 8 行 × 300 MiB。** `ModelRunner.MIRROR_MAX_LEN_DEFAULT = 160`、
`MIRROR_BUDGET_MB_DEFAULT = 300`（`mini_vllm/engine/model_runner.py:62-63`），每 token 字节数按
`2 * num_hidden_layers * num_kv_heads * head_dim * itemsize`（`:304-310`）算，Qwen3-0.6B 是
2×28×8×128×4 = **8192 B**；300 MiB / (160 × 8192) = **8 行**，正好等于 B8 的 8 路，一行不多。
镜像还有两个硬开关：`if not self.enforce_eager: return`（`:297-300`，CUDA graph 会冻结
`mirror_index`），以及 `if rows < 2: return`（`:313-316`，一行镜像只服务 batch 1，而 batch 1 本来
就走 `_cache_view`）。

**B8 门禁正好落在窗口里。** `benchmarks/golden/golden.json` 的 `perf_cases.decode_b8` 是 8 条
128 token 的提示，`benchmarks/bench_gate.py:239-242` 给它的 `max_tokens` 是 16，所以整轮解码最长
上下文 **144** token，小于 160；`:305` 的 `max_len <= k_mirror.size(1)` 全程成立。也就是说门禁测到
的 B8 吞吐走的是镜像通道，`:323-328` 的分页 gather 在门禁里一次都没触发。设计注释（`:59-61`）说
160 是"128 token 提示加 32 个贪心步"，实际门禁用 16 步，窗口多出 16 token 的余量。

**越过 160 之后，代价按 MiB/层 线性涨。** 在 `kvcache_block_size=32`、`num_kvcache_blocks=256`、
8 个 KV 头、head_dim 128、fp32（与 `benchmarks/bench_gate.py:226-229` 的引擎参数一致）的缓存上，
每层每步的拷贝量是 `B * L * 8192` 字节：

| B=8 上下文 L | 分页 gather 每层 ms | 镜像每层 ms | ×28 层 gather | ×28 层镜像 | 拷贝量 MiB/层 |
| --- | --- | --- | --- | --- | --- |
| 144（门禁形状） | 3.16 | **0.156** | 88.5 | **4.4** | 9.0 |
| 512 | 9.01 | 0.49 | 252 | 13.7 | 32 |
| 1024 | 16.46 | 2.99 | 461 | 83.8 | 64 |

分页那列换成带宽看得更清楚：9.0 MiB 用 3.16 ms → 5.7 GB/s，64 MiB 用 16.46 ms → 7.8 GB/s，
两次都落在"跨块散射读 CPU 内存"的量级上；镜像那列涨的**不是拷贝**（它本来就零拷贝），而是
SDPA 要在 `[8, L]` 的稠密块上算，所以 144→1024 只涨 19 倍而不是 64 倍。

**B=1 是第三条通道，而且几乎是常数。** 单序列的块表是从 0 开始的连续升序，`_cache_view` 直接
返回 `k_cache.view(-1, H, D)[offset : offset+length]`（`:197-199`），实测 `data_ptr` 就是缓存本身
的偏移（`k.data_ptr() == k_cache.data_ptr() + 3*BS*H*D*4`），所以 L=144 与 L=1024 的每层耗时
0.084 → 0.102 ms（×28 层 2.4 → 2.9 ms/步），**三层数量级上不随上下文变**。代价是它对块表很挑：
尾部 `-1` 填充可以（`_cache_view` 只看 `ids[:num_blocks]`），但 `-1` 出现在所需范围内、
或块号非升序，都会返回 `None`（`:190-196`）并回落到拷贝路径。实测 `[0,1,-1,-1]` 且 length=32 时
返回视图，`[0,-1,2]` 与 `[0,2,1]` 都返回 `None`。

**这里有一条不该被平滑掉的异常。** L=161（18 MiB/层）实测分页只要 1.04 ms，比 L=144（9 MiB/层，
3.16 ms）还快两倍；L=256 在另一轮里也是 0.37 ms。拷贝量翻倍而时间减半，说明这条路径的耗时不由
字节数主导，而受分配器复用与页表命中影响。本节照实列出这些点，不用它们支撑结论：能被字节数解释
的只有表里那三行（5.7–7.8 GB/s）。

**口径。** ①全部在 CPU fp32 上直接调 `_naive_decode`，`Context` 是手工构造的真 dataclass
（`mini_vllm/utils/context.py:13-42`），`k_cache`/`v_cache` 是 `randn` 而非真实权重产物；
②每次计时 40–60 次取样，表里用**最小值**（分页路径的中位数比最小值高 5–15%，且抖动更大），
最小值之间才可比；③镜像路径的 `k_mirror`/`v_mirror` 是另外 `randn` 出来的，只保证形状与
`mirror_index` 对得上，内容不影响计时；④`×28 层` 是乘以 `num_hidden_layers`，不是实测 28 层
整模型的一步；⑤块大小取 32 与引擎一致，探针早期用 16 跑的数字没有进表；⑥"门禁形状"指
`decode_b8` 的 8×128+16 token，不是 `decode_b1`（1×128+16）也不是 `prefill_512`。

**这条口径抓不到什么。** (1) 没有跑整模型或引擎，"×28 层"是乘法不是观测，层间的时间重叠、
KV 写入与 gather 的缓存竞争都没进来；(2) 没有真跑门禁，所以"门禁全程走镜像"是从 144 ≤ 160 与
`:305` 的条件推出来的，不是从一次 profiling 里看到的；(3) 镜像行数只算了容量上限，没有验证
8 行在真实调度里是否会被抢占/换出成 `mirror_rows` 非恒等的情况（`:315-321` 的 `index_select`
分支未被覆盖）；(4) 分页路径的耗时依赖分配器状态，同一形状不同轮次可差 2 倍以上，本节只对
能解释的三行给结论；(5) 没有测 `dtype=float16`，8192 B/token 会减半，窗口行数会翻倍；
(6) 没有测 `enable_prefix_caching` 打开后块表变碎片时 `_cache_view` 的命中率，本节只证明
"非升序就返回 None"，没有统计真实请求里这种表的占比。

### 7.200 一步里 autograd 状态换两次：只有 forward 在 `inference_mode` 里，采样器拿着 inference tensor 在 grad 打开的状态下跑，把它包进去反而慢 2%

`mini_vllm` 全仓只有 2 个 `@torch.inference_mode()`（`mini_vllm/engine/model_runner.py:674` 与 `:770`），
0 个 `torch.no_grad`、0 个 `torch.enable_grad`、0 处 `.backward()`。被保护的是
`run_model`（`:675`）和 `capture_cudagraph`（`:771`）这两个函数体，而一个解码步真正做的事在
`run`（`:743`）里：`check_block_size_agrees` → `plan_kv_mirror` → `prepare_decode` →
`prepare_sample` / `prepare_seeds` / `prepare_bans`（`:748-750`）→ `run_model`（`:751`）→
采样器（`:752-763`）。装饰器只罩住中间那一次前向，前后的 Python 记账和整段采样都在
autograd 打开的状态下执行。这不是文档推断：在真实引擎里把 `run_model` 与 `Sampler.forward`
各包一层，打印入口处的 `torch.is_grad_enabled()`，得到的是

| 观测点（真实引擎，8 条 128 token 提示，温度 0.7） | 实测 |
| --- | --- |
| `run` 调 `run_model` 之前（即 `prepare_*` 里） | `grad_enabled = True` |
| `run_model` 函数体内 | `grad_enabled = False`（装饰器生效） |
| 采样器入口 | `grad_enabled = True` |
| 采样器入口拿到的 `logits` | `is_inference = True`，`grad_fn = None` |

**第一件事实：被装饰器省下来的那部分，量出来是前向的 8.5%–16%，不是零也不是两倍。**
在两次独立的引擎装载上（cut A / cut B，同一台机器、同一条提示集），把同一次前向的未装饰
函数（`run_model.__wrapped__`）用三种模式在同一批 `input_ids` / `positions` 上重跑，
计时单位 ms：

| 模式 | cut A n=5/5/4 | cut B n=5/5/3 | 与 `inference_mode` 之比 |
| --- | --- | --- | --- |
| `torch.inference_mode()`（引擎真实走法） | 中位 93.2，min 92.6 | 中位 77.85，min 77.66 | 1.000 |
| `torch.no_grad()` | 中位 94.1，min 92.3 | 中位 81.36，min 79.04 | 1.010 / 1.045 |
| 默认（grad 打开） | 中位 101.15，min 100.3 | 中位 90.35，min 88.39 | 1.085 / 1.161 |

两件事同时成立：(1) `no_grad` 与 `inference_mode` 在本机 CPU 上分不出来（1.010 与 1.045 两个
方向都不大，属于同一档噪声）；(2) grad 打开时确实更慢，但只慢 8.5%（cut A）到 16.1%（cut B），
两次装载差了 7.6 个百分点。**慢的是图构建与"为反向保存张量"，不是数值**：三种模式的 logits
逐位相同（cut B 的 5 次重跑里 `torch.equal` 全 True，`max|Δ| = 0.0`），grad 打开那次
`grad_fn` 存在、`is_inference` 为 False。

**第二件事实：采样器是这一步里第二大的时间块，而它整段在 autograd 打开的状态下跑。**
cut A 的一次完整生成（8 条提示、16 步、`temperature=0.7`、`top_k=50`、`top_p=0.9`）里，
包住 `Sampler.forward` 计时，15 个解码步的中位是 44.393 ms（min 42.609），同一段里
`run_model` 的中位是 93.2 ms。按这两个数，采样占"前向+采样"的 32.3%，比任何单个算子都大
（对照 §7.198 的抽签阶梯：`torch.multinomial` 在该节的 B=32 形状上是 130.90 ms，本节 B=8
的 44 ms 与那条阶梯同量级）。

**第三件事实：把采样器包进 `inference_mode` 不省时间，反而每次多花约 2%。**
抓一次真实的采样调用（真实 logits 克隆、真实参数张量），之后在两种模式下各重放 15 次
（预热 3 次），得到

| 重放模式 | min (ms) | 中位 (ms) |
| --- | --- | --- |
| `inference_mode` 之外（引擎真实走法） | 43.115 | 43.669 |
| `inference_mode` 之内 | 43.977 | 44.556 |

比值 1.020（min）与 1.020（中位），方向是"包起来更慢"。原因在代码里：`Sampler.forward`
对 `logits` 全程 out-of-place —— `:123` 的 `.float()` 造新张量、`:134` 是 `index_put(` 而不是
`index_put_`、`:153` 的 softmax、`:207` 的 `torch.where`，连重复惩罚都在 `:53-54` 先 `clone()`
再改（注释写的就是"`logits` 可能是 CUDA graph 输出缓冲的视图，绝不原地改"）。没有 autograd
节点可省，就只剩 `inference_mode` 自己的一次模式切换和它对 kenel 分派的少量影响。

**第四件事实：inference tensor 在这个仓里之所以没炸，是因为采样器是只读的；它的四条禁令
逐条能复现。** 十项探针（不加载模型）在同一份张量上对比三种模式，结果：

| 操作（对一个 `inference_mode` 产出的张量，在模式外做） | 结果 |
| --- | --- |
| `requires_grad_()` | `RuntimeError: Setting requires_grad=True on inference tensor outside InferenceMode is not allowed.` |
| `detach().requires_grad_()` | 同上 |
| `add_(1.0)` | `RuntimeError: Inplace update to inference tensor outside InferenceMode is not allowed.` |
| `mul(2.0)`（只读） | OK |
| `sum().backward()` | `RuntimeError: element 0 of tensors does not require grad` |
| 参与 `requires_grad` 张量的乘法后 `backward()` | `RuntimeError: Inference tensors cannot be saved for backward.` |
| `numpy()` | OK |
| `._version` | `RuntimeError: Inference tensors do not track version counter.` |
| 在 `inference_mode` 里 `clone()` | 克隆仍是 inference tensor |
| 在模式外 `clone()` | 克隆变回普通张量（`is_inference = False`） |

`torch.no_grad()` 出的张量一条都不占：`no_grad` 里 `requires_grad` 也是 False，但
`is_inference` 为 False，`requires_grad_()` 与 `add_()` 都能做，`_version` 可读。
两者不是"弱化版/强化版"的关系，而是两种不同标记。还有一条只在嵌套时看得到的差别：
`inference_mode` 里再套 `torch.enable_grad()`，`torch.is_grad_enabled()` 虽然返回 True，
产出的张量 `grad_fn` 仍是 None（举个实例：`inference+enable_grad` 组 `is_inference=True`、
`grad_fn=None`）；同样的 `enable_grad` 套在 `no_grad` 里则真的恢复了记录（`grad_fn` 为
`SumBackward1`，`is_inference=False`）。所以装饰器一旦落在 `run_model` 上，函数体内部
任何"临时打开 grad"的写法都无效。

**口径**：(1) 平台是本机 AMD EPYC 7K62，`torch 2.15.0+cpu`，fp32，`torch.set_num_threads(16)`，
`enforce_eager=True`，`enable_prefix_caching=True`；(2) 引擎配置在门禁配置上改了一个值：
`num_kvcache_blocks=64` 而不是 256，其余（`max_model_len=2048`、`max_num_seqs=16`、
`max_num_batched_tokens=2048`、`kvcache_block_size=32`）与 `benchmarks/bench_gate.py:226-229`
一致；(3) 提示取 `benchmarks/golden/golden.json` 的 `decode_b8`，8 条各 128 token，
采样参数 `temperature=0.7, top_k=50, top_p=0.9, max_tokens=16, ignore_eos=True`；
(4) 计时是进程内 `time.perf_counter` 包住被调用的那一次，不是端到端、不是 HTTP 层；
(5) 额外重跑的前向写回同一份 KV slot（同输入同值，幂等），因此不改变后续步的语义，但会把
allocator 与缓存行弄热——cut B 的整体时间因此比 cut A 低约 15 ms，两组数只用各自的内部比值；
(6) 采样器重放用的是"模式外 `clone()` 过的普通 logits"，与真实 inference tensor 的差别仅在
版本计数器与原地检查，而采样器不做原地。

**这条口径抓不到什么**：(1) 没有 GPU：`capture_cudagraph`（`mini_vllm/engine/model_runner.py:770-771`）
被同一个装饰器保护，CUDA graph 捕获里的 autograd 状态、以及 flash 后端路径一条都没测；
(2) 没做反向：只测了"图有没有被建起来"和前向代价，没有测 backward 的正确性或显存峰值；
(3) grad 打开时前两次尝试在 KV 写入处抛
`RuntimeError: a leaf Variable that requires grad is being used in an in-place operation`
（栈顶是 `mini_vllm/layers/attention.py:77` 的 `flat_v.index_copy_`，第二次落在
`:101` 的镜像写入），第 3 次起又正常，同一条 `_store_kvcache_torch` 在解码路径上
一次都没抛——机制没有定位，所以这里**不**下"预填不能在 autograd 下跑"的结论，只记现象；
(4) 数值只在本机 CPU 的 fp32 上逐位比较过，bf16/GPU 上的"逐位相同"未验证；
(5) 采样器只测了 `temperature=0.7` 一组参数：贪心路径（`:144-146` 的短路）在 grad 打开时的
代价没测；(6) 单个模型（Qwen3-0.6B），28 层的图构建代价没有随层数扫描。


### 7.201 `MINI_VLLM_COMPILE=1` 在缺 `Python.h` 的机器上 2.6 秒就把引擎打死：装饰只花 0.9 ms 不编译，编译发生在第一次调用，而 `maybe_compile` 的 `except` 永远看不到它

全仓 5 个 `@maybe_compile` 装饰点：`mini_vllm/layers/sampler.py:108`、`mini_vllm/layers/rotary_embedding.py:38`、
`mini_vllm/layers/layernorm.py:26`、`:35`、`mini_vllm/layers/activation.py:16`。开关本身只有一个消费者
（`mini_vllm/platform.py:116-121` 的 `compile_enabled()` 读 `MINI_VLLM_COMPILE`），
`benchmarks/`、`scripts/`、CI 工作流里 0 处设置它——门禁从不开这个开关，所以它的行为一直只由代码决定。

**第一件事实：装饰时不编译，所以 `maybe_compile` 的 `try/except` 保护不了任何东西。**
`maybe_compile`（`mini_vllm/platform.py:124-137`）在开关打开时做的是
`return torch.compile(f, dynamic=dynamic)`（`:131`），外面裹着 `try/except Exception: return f`（`:130-133`）。
实测这一步只要 904.7 µs，返回的是 `builtins.function`（`is f` 为 False、带 `__wrapped__`），
**没有任何编译产物**；真正的编译在第一次调用时才发生。于是第一次调用直接抛出：

| 观测 | 实测值 |
| --- | --- |
| `maybe_compile(f)` 装饰耗时 | 904.7 µs |
| 第一次调用到失败 | 1210.0 ms |
| 异常类型 | `torch._inductor.exc.InductorError` |
| 异常文本最后一行 | `CppCompileError: C++ compile error` |
| 失败根因（`g++` 的输出） | `fatal error: Python.h: No such file or directory` |
| 本机 `/usr/include/python3.11/Python.h` | 不存在（`python3-config` 也不存在） |

inductor 在编译前自己就警告过 `Can't find Python.h in /usr/include/python3.11`，随后仍然去调 `g++`，
编译失败被包成 `InductorError` 抛回调用方。`maybe_compile` 的 `except` 在装饰那一刻就已经执行完了，
所以它拦不到这一次失败——异常被完整地抛到业务代码里。

**第二件事实：真实引擎在这个开关下起不来，死在 warmup 的第二个 RMSNorm，不是 import。**
用门禁同款配置（CPU、fp32、`enforce_eager=True`、`num_kvcache_blocks=64`）构造 `LLMEngine`，
环境变量设 `MINI_VLLM_COMPILE=1`：

| 观测 | 实测值 |
| --- | --- |
| 构造到抛异常 | 2.6 s |
| 异常类型 | `torch._inductor.exc.InductorError` |
| 栈底 mini_vllm 帧 | `engine/model_runner.py:679` → `:717` → `models/qwen3.py:173` → `:148` → `:126` → `layers/layernorm.py:55` |
| dynamo `calls_captured` | 6 |
| 异常文本里 mini_vllm 的帧数 | 0（`platform.py:130-133` 完全没参与） |

`layernorm.py:55` 就是 `RMSNorm.forward` 里 `return self.rms_forward(x)` 那一行，被装饰的是
`rms_forward`（`:26-27`）。也就是说：`import mini_vllm` 成功、`Config` 校验成功、模型权重加载成功，
一直到第一次 prefill 的前向里才炸。对用户来说这不是"慢"，是"启动不了"，而且错误信息里没有
`mini_vllm` 的任何一行，只有 `CppCompileError`。

**第三件事实：把 backend 换成 `eager`（不需要 C++ 工具链）同一张图能跑，但更慢，逐位相同。**
同一个 `maybe_compile(f)` 用 `torch.compile(f, backend="eager")` 走通：

| 观测 | `backend="eager"` | 普通函数 |
| --- | --- | --- |
| 第一次调用 | 88.84 ms（dynamo 抓图） | — |
| 稳态中位（512×1024 乘法，20 次） | 0.0346 ms | 0.0208 ms |
| 与普通函数逐位相同 | True | — |

即"编译"这一层本身（dynamo 抓图 + 每次调用的 guard）在这台 CPU 上是 1.66 倍的净开销，
真正可能带来收益的只有 inductor 的代码生成，而它恰好是本机跑不了的那一段。

**第四件事实：即使工具链齐全，这个开关在这套形状上也会把图打碎并被 dynamo 放弃。**
把 backend 猴补成 `eager` 后跑完整生成（8 条 128 token 提示、16 步、`temperature=0.7`）：

| 观测 | 实测值 |
| --- | --- |
| 15 个解码步内的 `calls_captured` | 190 |
| `unique_graphs` | 29 |
| 撞上 `config.recompile_limit (8)` 的函数 | `layernorm.py:26` 的 `rms_forward` |
| dynamo 给出的重编译原因 | `tensor 'x' size mismatch at index 1. expected 16, actual 8` |
| 解码步 wall（15 步） | 4.95 s；同机 baseline 4.04 s |
| decode `forward_ms` 中位（编译 / baseline） | 130.87 / 140.66，但两边 min 是 125.78 / 121.82 |

最后一行是本节唯一"分不出方向"的数：中位数说编译快 7%，最小值说编译慢 3%，两个统计量方向相反，
所以这里不下"编译更快/更慢"的结论。**能确定的是图被打碎了**：4 个逐层装饰函数在"预填 1024 token /
解码 8 行"两种形状之间来回，29 个唯一图、每个函数 8 个变体就被 dynamo 放弃特化，退回到
逐次 eager 执行——而这些图的编译代价在工具链齐全的机器上是每秒级的前置成本。

**口径**：(1) 本机 AMD EPYC 7K62、`torch 2.15.0+cpu`、python 3.11、16 线程、fp32、CPU-only；
(2) 缺 `Python.h` 是本机事实（`/usr/include/python3.11/Python.h` 不存在、`python3-config` 不在 PATH），
不是仓库行为；(3) 引擎配置在门禁配置上改了 `num_kvcache_blocks=64`（门禁 256），其余
`max_model_len=2048`、`max_num_seqs=16`、`max_num_batched_tokens=2048`、`kvcache_block_size=32`、
`enforce_eager=True`、`enable_prefix_caching=True` 与 `benchmarks/bench_gate.py:226-229` 一致；
(4) 第四件事实的 backend 猴补发生在 `import mini_vllm` 之前，替换的是 `torch.compile` 本体，
仓库代码一字未改；编译/延迟数据来自 `LLMEngine(trace=...)` 回调里已有的 `forward_ms` 字段；
(5) A/B 是两次独立进程（编译 3.2 s 构造 + 4.95 s 生成；baseline 1.5 s + 4.04 s），
不是同进程交替，所以上表只报各自的中位与最小值，不报比值；(6) 失败那两次的 `calls_captured=6`
包含 warmup 里已经抓到的图，不是"6 个函数"。

**这条口径抓不到什么**：(1) 没有一台能编译的机器：`Python.h` 补齐后 inductor 的代码生成到底值不值得开、
在 28 层上会不会有 1.03 倍的门禁级收益，本节一个数都没有；(2) 没有 GPU：`maybe_compile` 在 CUDA 上
默认就是开的（`compile_enabled()` 在没有环境变量时返回 `torch.cuda.is_available()`），
GPU 上的首步编译时间、CUDA graph 与 dynamo 的交互、以及 `capture_cudagraph` 是否会和编译后的图冲突都没测；
(3) 第四件事实用的是 `backend="eager"`，它的稳态时间不能当成 inductor 的稳态时间；
(4) 只测了 `rms_forward` 的 `recompile_limit` 现象，另外 4 个装饰点（`add_rms_forward`、
`SiluAndMul`、`apply_rotary`、`Sampler.forward`）各自的图数与重编译次数没有分开统计；
(5) 没有测 `dynamic=True` 的路径（`maybe_compile(fn, dynamic=True)` 在仓里 0 个调用点），
所以"打碎图"是否与默认 `dynamic=False` 有关没有对照；(6) 失败路径只在"启动 warmup"这一处复现，
引擎跑到一半再打开开关（改环境变量）不可行，因为装饰在 import 时就固定了。


### 7.202 `LLMEngine()` 的 1.5 秒拆成四笔账：分词器 0.63 s、权重 0.59 s、warmup 0.26 s，而 1792 MiB 的 KV 池到第一个请求结束只真写了 11.2 MiB

从敲下命令到引擎能吐第一个 token，这台机器上要 5.9–6.4 秒；其中 4.39–4.50 s 是 `import`，
1.43–1.60 s 是 `LLMEngine(...)`。§7.125 已经量过 `import mini_vllm` 的 3.90 秒，但那是
`import` 一笔，构造那一笔从来没拆过。本节把它拆成四项可单独验证的段落，并且回答一个很实际
的问题：CPU 分支那段 258 ms 的 `warmup_model()`，到底买到了什么。

口径：

1. CPU-only、无 GPU、16 个 torch 线程；代码是 prerelease `b2cd0ae3`，模型
   `/data/home/lucasbai/models/Qwen3-0.6B` fp32。每个数字都是**独立 `python3` 子进程**里的
   `time.perf_counter()` 实测，不是同进程复用。
2. 引擎参数取门禁同款：`max_model_len=2048`、`max_num_seqs=16`、`max_num_batched_tokens=2048`、
   `kvcache_block_size=32`、`num_kvcache_blocks=256`（写死，**不**走自动定容）、
   `enforce_eager=True`。所以 `capture_cudagraph` 这一支在本机一次都没被调用（实测 0 次）。
3. 每段用 monkeypatch 包住它的唯一入口计时：`mini_vllm/engine/model_runner.py:117` 的
   `load_model`、`:120` 的 `warmup_model`、`:121` 的 `allocate_kv_cache`、以及
   `mini_vllm/engine/llm_engine.py:43` 的 `AutoTokenizer.from_pretrained`。"残余"是构造总时长
   减去这四项，残余内部**不再拆**（它含模型对象构造、`eval()`、`Sampler()` 与两次
   `set_default_*` 往返）。
4. `import` 那一笔用 `/usr/bin/time` 量整进程，3 次取区间：`python3 -c pass` 0.02 s 是解释器
   底价，`python3 -c "import torch"` 1.65–1.73 s，`python3 -c "import mini_vllm"` 4.39–4.50 s。
   进程内的 `import mini_vllm.engine.llm_engine` 是 3.71–3.87 s，比整包少 0.5–0.7 s（整包
   `__init__` 还把 `async_engine` 与 `llm` 一起拉起来了，见 `mini_vllm/__init__.py:3-7`）。
5. KV 池只算"声明值"：`num_kvcache_blocks` 乘 `_kv_block_bytes()`
   （`mini_vllm/engine/model_runner.py:209`、`:224`），不读 smaps，也不声称池内每一页都已驻留。
   驻留量用 `/proc/self/status` 的 VmRSS/VmHWM 瞬时采样。
6. warmup 的 A/B 用同一个探针以 ABBA 顺序各跑 6 个进程（共 12 个）：B 臂把
   `ModelRunner.warmup_model` 换成 no-op，其余构造路径完全一致；A 臂原样。

**第一笔：进程到"引擎可用"。** 三个数不能相加成"启动时间"，因为它们在同一个进程里只发生一次：

| 段落 | 实测 | 说明 |
| --- | --- | --- |
| 解释器 | 0.02 s | `python3 -c pass` |
| `import torch` | 1.65–1.73 s | 单独 `import torch` 的整进程时间 |
| `import mini_vllm` | 4.39–4.50 s | 整包，含 torch；单 import 这一句 2.7–2.8 s |
| `LLMEngine(...)` | 1.43–1.60 s | 见第二笔 |
| 首个 16-token 请求 | 0.94–1.25 s | 含 16 个 decode token，不是 TTFT |

首 token 的真实等待是 prefill 那一步的 152–180 ms，不是最后一行的 0.94–1.25 s；后者是
"prefill 一步 + 15 个 decode 步"的总和，其中 decode 一步 52–64 ms。

**第二笔：构造内部的四段。** 5 个完整样本（单位 ms，残余 = 总数减四项）：

| 段 | 入口 | 区间 | 中位数 | 占构造 |
| --- | --- | --- | --- | --- |
| 分词器 | `mini_vllm/engine/llm_engine.py:43` | 610.0–649.9 | 634.4 | 42.0% |
| 权重 | `mini_vllm/engine/model_runner.py:117` | 569.8–596.7 | 585.0 | 38.8% |
| warmup | `mini_vllm/engine/model_runner.py:120` | 245.9–259.6 | 255.7 | 16.9% |
| KV 池分配 | `mini_vllm/engine/model_runner.py:121` | 3.7–3.9 | 3.8 | 0.25% |
| 残余 | 模型对象、`eval`、`Sampler`、`set_default_*` | 32.1–36.8 | 34.6 | 2.3% |
| 合计 | 构造 | 1468.3–1523.3 | 1509.6 | 100% |

两个反直觉点：分词器比 0.6B 权重还贵（634 vs 585 ms），而 1792 MiB 的 KV 池分配只要 3.8 ms
——因为 `torch.empty` 只拿虚拟地址。构造里**没有**任何一次真正的 decode：warmup 是 prefill，
`allocate_kv_cache` 不跑模型。

**warmup 的形状是一步 64-token prefill，而且此时根本没有 KV 池。** 把
`ModelRunner.warmup_model` 与 `ModelRunner.run` 都包住后，构造期只看到 **1 次 `run`**：
`is_prefill=True`、1 条序列、`num_scheduled_tokens=[64]`、`block_table` 为空、`self.kv_cache`
这个属性在 warmup 期间**尚不存在**（它直到 `mini_vllm/engine/model_runner.py:271` 才被赋值），
`_mirror_plan` 仍是 `None`。64 来自 `:200` 的 `min(max_model_len, 64, max_num_batched_tokens)`，
单序列来自 `:201`。这正好对应 `mini_vllm/layers/attention.py:412-413` 的注释"Prefill also works
without a cache (that is how the warmup runs)"——CPU 的 warmup 走的是无缓存的 prefill 通道，
连一次 decode 的元数据初始化都没触发。

**第三笔：关掉 warmup 之后账怎么变。** 12 个进程（ABBA 各 6）的成对结果：

| 量 | warmup 开（6 次） | warmup 关（6 次） | 差 |
| --- | --- | --- | --- |
| 构造 | 1430.5–1598.7，中位 1517.2 | 1203.0–1278.1，中位 1262.7 | −254.5 ms |
| 构造 + 首个请求 | 2381.6–2549.7 | 2142.9–2380.3 | 同步降低 |
| 首个请求 | 942.1–1146.0，中位 1015.9 | 939.9–1251.0，中位 1017.4 | +1.5 ms |
| 首个 prefill 步 | 151.2–180.2，中位 159.9 | 151.2–179.8，中位 165.3 | +5.4 ms |

构造少掉的 254.5 ms 与 warmup 自己量的 245.9–259.6 ms 是同一笔钱：**关掉 warmup 只省下
warmup 本身**。它没有在第一个请求里还回来——首个请求的中位差是 +1.5 ms（0.15%），prefill
中位差是 +5.4 ms（3.4%），而臂内跨度分别是 203.9 ms 与 29.0 ms，都远大于臂间差；早期 4 对
对照里 warm 侧首个 prefill 全低于 nowarm 侧（146.0/148.6/151.5/170.2 对
163.5/164.4/166.5/168.4），ABBA 的 12 个进程却把这个次序打散了。所以本节**不下方向结论**：
在这台机器上"warmup 让第一个请求变快"既没被证实也没被否定，能证的只有"它花了
246–260 ms"。

**第四笔：KV 池 1792 MiB 是虚拟地址，第一个请求只碰了 11.2 MiB。** 每块
`_kv_block_bytes()` = 2 × 28 层 × 32 槽 × 8 个 KV 头 × 128 维 × 4 B = 7,340,032 B（正好 7 MiB），
256 块声明 1792.0 MiB。实测 VmRSS：`import` 后 340.8 MB，构造后 2787.3–2787.5 MB
（+2446 MB，权重与运行时），第一个 16-token 请求结束后 2798.5–2798.8 MB（**+11.2 MB**）。
11.2 MB 与"这次真正写进去的 KV 字节"同量级：16 token × 8 头 × 128 维 × 2 份 × 4 B × 28 层
= 9.4 MB，差额是分配器颗粒。同时 VmHWM 是 4188.8–4190.1 MB，比构造后的稳定态高约 1.4 GB，
说明权重加载是"读一份、拷一份"，峰值不在稳态。

这条口径抓不到什么：

1. 单模型单精度：Qwen3-0.6B fp32、28 层、block_size 32。换模型或换 bf16，权重段（585 ms）与
   KV 段（7 MiB 一块）线性变，分词器段与 `import` 段基本不变；不要把 1.5 s 当成"任何引擎的构造成本"。
2. 冷热不分：12 个连续进程里 `import mini_vllm` 从 4.50 s 走到 4.39 s、权重段在 0.57–0.62 s
   之间摆动，本节没有区分"磁盘首读"与"页缓存命中"，也没有单独清 page cache 复测。
3. warmup 只测了"有/无"这一个反事实。仓里没有"把 warmup 换成 decode 形态"或"加长 warmup"
   的开关，所以不能判定这 246–260 ms 是否买到了别的初始化（例如只在 decode 首步才建立的元数据）。
4. 结论只覆盖 CPU 分支：CUDA 分支的 warmup 用最大批形状（`mini_vllm/engine/model_runner.py:193-199`），
   本机进不去，不做任何推断；`capture_cudagraph` 在本机调用 0 次，CUDA graph 抓图的时间不含在内。
5. RSS 是瞬时采样而不是分配器账本：torch 的缓存分配器会把释放过的块留在进程里，所以 11.2 MB
   是"这次触碰的页"，不是"KV 池真实占用"；`VmHWM` 的 1.4 GB 峰值差同理只是上界观测。
6. 不判 warmup 的正确性作用。它可能掩盖某个"只在第一步成立"的形状假设（例如无 cache 的
   attention 分支、镜像计划为 None），本节只量时间，不对"删掉它是否安全"表态。


### 7.203 线程数是 decode 的数值变量：8 线程与 16 线程的 16 个 decode logits 行全部不同（最多 1.8e-05、约 14.5 万个元素），而 prefill 那一行逐位相同、17 个贪心 token 在 1–32 线程下逐个相同

本册一直没量过"换线程数会不会改变结果"——早前有一节把"不同解释器进程、不同
`PYTHONHASHSEED`、不同线程数下是否逐位相同"明确写成没跑。而门禁恰恰是在
`benchmarks/bench_gate.py:298-299` 用 intra 8 / interop 1 跑的，库内又会在 prefill
期间把池子放宽（`mini_vllm/engine/model_runner.py:714-722`）。所以"线程数"到底只是速度旋钮，
还是也是数值旋钮，必须实测。§7.86 数完了"哪几处设线程数"，并把两件事留空：
"门禁进程在测量瞬间的 `torch.get_num_threads()` 从未被采样"、"没有做 profiler 级线程数采样"——
本节用 forward 钩子把这两条补上，同时回答"换了线程数 logits 会不会变"。

口径：

1. 本机 32 逻辑核 / 16 物理核，`torch 2.15.0+cpu`，fp32，进程内 `set_num_interop_threads(1)`；
   intra 由 `torch.set_num_threads(n)` 在**同一个进程、同一个引擎**上逐个改，n 取
   1/2/4/8/12/16/24/32。改线程数不影响已经建好的权重与 KV 池。
2. 引擎参数：`max_model_len=2048`、`max_num_seqs=16`、`max_num_batched_tokens=2048`、
   `kvcache_block_size=32`、`num_kvcache_blocks=256`、`enforce_eager=True`；**关掉前缀缓存**，
   保证每一次都是真 prefill（否则第二次起会命中缓存、根本不跑 forward）。
3. 输入是 144 个 token 的单条提示（`range(1000, 1144)`），贪心解码 17 步
   （`temperature=0.0`、`ignore_eos=True`）。144 < `_WIDE_PREFILL_MIN_TOKENS`
   （`mini_vllm/engine/model_runner.py:29`，值 256），所以走的是**窄 prefill**分支。
4. 每次采样的对象是 `Sampler.forward` 收到的 logits（形状 `[1, 151936]`），按步克隆；
   一次运行正好 17 行：1 行 prefill + 16 行 decode。逐位比较是 `max|Δ|` 与"非零元素个数"，
   不用相对误差，也不做容差。
5. 线程数真的用了几路，用模型 forward 钩子读 `torch.get_num_threads()` 采样，不靠推断：
   prefill 那一次读到的是 16，decode 那 16 次读到的是配置值。
6. 计时用引擎自己的 `trace` 回调（`step_ms`），同一个进程里按 16/8/1/32 的顺序跑 3 轮共 12 次，
   目的是把"线程数效应"和"进程内漂移"分开——同一臂在两次访问之间就能摆动 6–16%。

**第一件事实：prefill 那一步实际跑的不是你设的线程数。** 把模型 forward 钩子挂上去以后，
配置 intra=8 时 17 次 forward 读到的是 `[16, 8, 8, ...]`，配置 intra=12 时是
`[16, 12, 12, ...]`：prefill 走 `_run_prefill`（`mini_vllm/engine/model_runner.py:694`）的
放宽分支，`prefill_threads(wide=False)` 返回 `min(16, 物理核数)` = 16
（`mini_vllm/platform.py:102-103`），而 144 token 够不到 256 的宽池门槛，所以**没有**走到 24。
换句话说，`--threads` ≤16 时这个形状上只有 decode 跟着变，prefill 恒定 16；
`--threads` 取 24/32 时 prefill 会跟着用 24/32（`:716` 的提前返回不收缩），
而 144 token 够不到 256，所以宽池那条 24 路分支根本不会被选中。

**第二件事实：prefill 的 logits 在 1–32 线程下逐位相同。** 8 次扫描（1/2/4/8/12/16/24/32，
参考是 16）每次都把 17 行全留下，然后只看第 0 行：所有 8 次的 `max|Δ|` 都是 **0.0**，
151,936 个元素里非零差 **0 个**。这一行要分两种情况读：配置 ≤16 时它被 `_run_prefill`
的窄池钉在 16 路（forward 钩子实测：配置 8 读到 `[16, 8, 8, ...]`、配置 12 读到
`[16, 12, 12, ...]`），所以"没变"是意料之中；而配置 24/32 时 `target=16 <= configured`
命中 `:716` 的提前返回，**prefill 真的跑在 24/32 路**却没变——这一段才是新增信息。合起来：
本形状上"prefill 的数值与线程数无关"成立，但它**不能**外推成"放宽 prefill 池是免费的数值等价"
（见文末第 2 条）。

**第三件事实：decode 的 logits 分成两个数值类。** 同一进程里以 16 线程为参考，逐个 count 重跑
17 步，比较每一行：

| 配置 intra | prefill 行非零差 | 16 个 decode 行里变了的行数 | 单行最大差 | 单行最多变了多少元素 |
| --- | --- | --- | --- | --- |
| 1 | 0 | 16 | 1.7881e-05 | 148,262 |
| 2 | 0 | 16 | 1.4305e-05 | 148,683 |
| 4 | 0 | 16 | 3.2663e-05 | 149,826 |
| 8 | 0 | 16 | 1.7166e-05 | 147,795 |
| 12 | 0 | 16 | 1.7166e-05 | 147,795 |
| 16 | 0 | 0 | 0.0 | 0 |
| 24 | 0 | 0 | 0.0 | 0 |
| 32 | 0 | 0 | 0.0 | 0 |

反方向再验一次（以 8 线程为参考，按 8/12/16/8/12/16 各跑一遍）：8 与 12 彼此**逐位相同**
（0 个元素、0.0），16 与它们**16 行全不同**（最大 1.7166e-05）。两次实验合起来说明分界不在
"线程多少"这条单调轴上：`{16, 24, 32}` 是一类，`{8, 12}` 是同一类，而 1/2/4 三者连"最大差与变化元素个数"都互不相同
（1 是 1.7881e-05 / 148,262，8 是 1.7166e-05 / 147,795）。这不是"线程越多误差越大"，是**算子按线程数选了不同的分块**。

**第四件事实：token 一个都没变。** 9 次运行（参考 16 加 8 次扫描）生成的 17 个贪心 token 逐个相同（含 8/12 与 16 的
两组）。logits 上 1e-05 量级的抖动没有翻过任何一次 argmax——但这是"在这个提示、这 17 步上"的
观测，不是保证（见文末第 3 条）。

**第五件事实：速度上 decode 才是线程数的函数，且 32 路是净亏。** 同一个进程按
16/8/1/32 跑 3 轮共 12 次（顺序 `16 8 1 32 32 1 8 16 16 8 1 32`，pytest 已退出后再跑，
避免并发污染），decode 单步中位数（毫秒）：

| intra | 三次实测 | 中位 | 相对 16 |
| --- | --- | --- | --- |
| 16 | 56.1 / 58.4 / 58.1 | 58.1 | 1.00 |
| 8 | 55.6 / 59.0 / 56.0 | 56.0 | 1.04 |
| 1 | 158.3 / 158.0 / 157.1 | 158.0 | 0.37 |
| 32 | 62.4 / 62.0 / 77.8 | 62.4 | 0.93 |

prefill 单步在同一批里是 335.9–385.8 ms（12 次里 11 次），只有 32 线程的第一次访问冲到
479.8 ms（同一进程里 32 线程另外两次是 329.9 / 356.7，所以那是漂移/争用，不是臂效应）。
也就是说**加线程对 decode 只有坏处**：1 线程慢到 2.72 倍，32 线程只剩 0.93 倍，8 与 16 在
噪声内并列（1.04 倍的差距小于同一臂三次之间的 6% 摆动）。这与 `--threads` 默认 8 的选择一致，
但也说明"再往上加"在 decode 上换不到东西。

**机制没有被隔离。** 为了排除"是 torch 自己的 GEMM 不一致"，用同样的 8 个 count 跑了三个
直接调用：`(144, 1024) @ (1024, 3072)`、`(1, 1024) @ (1024, 3072)`、以及 151,936 宽度的
`softmax`，三者相对 1 线程参考的 `max|Δ|` **全是 0.0**。所以差异不在普通 matmul/GEMV/softmax，
而在引擎 decode 自己那条路（`mini_vllm/layers/linear.py` 的面板 bmm 与 KV gather 之后的重排）；
本节只定位到"哪一层会变"，没有定位到"哪一行算子变"，这个差别在文末第 4 条里保留。

这条口径抓不到什么：

1. 单形状单模型：144-token 单序列、Qwen3-0.6B fp32、block_size 32。批量 prefill（≥256 token 会
   触发宽池 24）、8 条并发 decode、bf16 都没扫；"prefill 逐位相同"只在这个形状上是实测。
2. "prefill 跑 24/32 路也逐位相同"只说明**这一个** 144-token 形状在本机 oneDNN 分块下选了同一
   条归约顺序，不能当成"放宽池子永远数值安全"的证明——§7.x 的宽池收益（ttft 1.55x）与
   这里的等价性是两件事。
3. token 相同不是保证：1e-05 的抖动只是在 17 步、贪心、这个提示上没翻过 argmax；换采样温度、
   换更长的解码、或者 logits 里有并列时，抖动可以改变输出，本节没有扫这些情形。
4. 机制只到"引擎 decode 路径"这一层：三个直接调用都逐位不变，说明不是 torch matmul 的
   K 维归约被拆；到底是我们自己的面板 bmm（8 面板 → 元素数阈值）随线程数换了 tile，还是
   gather 之后的内存布局不同，本节没有隔离。
5. 计时是 12 次、单进程、顺序执行，臂间还夹着 6–16% 量级的进程内漂移；32 线程那次 479.8 ms 的
   prefill 异常值（同臂另两次 329.9 / 356.7）就是漂移的证据。所以表里的毫秒只能读成数量级，不能当成 3% 以内的 A/B。
6. 线程数的设置在进程启动后由 `torch.set_num_threads` 改，环境变量（OMP/MKL）只在 import
   之前有效这一条本册已单独量过；本节没有重测"环境变量路线"，也没有测 interop 线程数的影响。

### 7.204 decode 一步的 55.7 ms 拆得开：28 层 43.68（每层 1.55–1.69）、lm_head 10.63、采样 0.32，剩下 1.0 ms 在模型外；113 次 bmm 正好等于 4×28+1

本册量过 B8 的门禁步长（93.2 ms，§7.200）、量过 `_linear` 的面板路径与它 8 线程下的带宽
（§7.195）、也量过采样器在 `temperature=0.7` 时的 44.4 ms（§7.200）。但**没有一节把一步拆成
"层 / 头 / 采样器"三块**，也没人回答过"28 层是不是均匀的""lm_head 那 622 MB 到底占多少"。
本节在 16 线程上把一步的时间账做平，并给出"这一步其实是在搬 2.384 GB 权重"的量化版本。

口径：

1. 本机 32 逻辑核 / 16 物理核，`torch 2.15.0+cpu`，fp32，`set_num_interop_threads(1)`，
   intra 16（引擎默认装载值，不是门禁的 8）。
2. 引擎参数：`max_model_len=2048`、`max_num_seqs=16`、`max_num_batched_tokens=2048`、
   `kvcache_block_size=32`、`num_kvcache_blocks=256`、`enforce_eager=True`、关前缀缓存。
3. 输入 144 token（`range(1000, 1144)`），贪心 17 步（`temperature=0.0`、`ignore_eos=True`）：
   1 个 prefill 步（144 token）+ 16 个 decode 步（每步 1 token）。表里所有 decode 数字是这
   16 步的中位数，min/max 也来自这 16 步。
4. 组件计时用 `register_forward_pre_hook` + `register_forward_hook`（前后各取一次
   `perf_counter`），挂在 `embed_tokens`、28 个 `Qwen3DecoderLayer`、`norm`、`lm_head` 上；
   这四个入口在 `mini_vllm/models/qwen3.py:145-149` 与 `:175-176` 里都是走 `__call__` 的，
   所以钩子会触发。采样器单独包 `Sampler.forward`。
5. 钩子开销没有单独标定：31 个组件的 pre/post 钩子每次调用多两次 `perf_counter`，本节把
   "组件合计 + 采样器"与 trace `step_ms` 的差值（1.01 ms，1.8%）当作"模型外 + 钩子"的合并数，
   不进一步拆分。
6. 算子级打开 `torch.profiler`，跑两遍（`max_tokens=1` 与 `max_tokens=17`）再按算子名做差、
   除以 16，用一次 prefill 的对消把 decode 单独留下；这一遍的步长会涨到 60.89 ms
   （profiler 自己约 9% 的开销），所以算子表只用于看**份额**，绝对值以钩子那组为准。

**第一件事实：一步的时间账能做平到 1.8%。** 同一次运行里，16 个 decode 步的中位数是
**55.71 ms**（引擎 `trace` 回调的 `step_ms`），而 31 个组件钩子的中位数合计 **54.38 ms**，
再加采样器 **0.32 ms** 是 **54.70 ms**——差 **1.01 ms**（1.8%）。逐组件：

| 组件 | decode 中位 | min / max | 占 55.71 ms |
| --- | --- | --- | --- |
| `embed_tokens` | 0.04 | 0.04 / 0.04 | 0.1% |
| 28 × `Qwen3DecoderLayer` | 43.68 | — | 78.4% |
| 其中 L0 | 1.69 | 1.64 / 2.19 | — |
| 其中 L1–L27（27 层） | 1.55–1.58 | — | — |
| 末层 `norm` | 0.05 | 0.04 / 0.09 | 0.1% |
| `lm_head` | 10.63 | 10.48 / 11.46 | 19.1% |
| `Sampler.forward` | 0.32 | 0.31 / 0.47 | 0.6% |
| 合计（钩子 + 采样器） | 54.70 | — | 98.2% |

**第二件事实：28 层是均匀的，一层 ≈ 1.56 ms，没有"首层特别贵"之外的坡度。** 27 层落在
1.55–1.58 ms，只有 L0 是 1.69 ms（+8%），max 2.19 ms 也出现在 L0；本节没有逐步拆这个 max 落在第几步，
所以只能读到"L0 略贵"，不能归因到某一步（比如首次写 KV 块）。所以"把层数砍一半省一半 decode 时间"
这个推断在最粗的一阶上是成立的（43.68 / 28 = 1.56 ms 一层），但省下来的上限是 **78%**，
剩下的 19% 在 lm_head 上、0.6% 在采样上——**砍层救不了 lm_head**。

**第三件事实：lm_head 独自吃掉 19.1% 的时间，而它只是 26.1% 的权重字节。** 唯一权重
**2,384,199,680 B**（2.384 GB），其中 `lm_head.weight` 是 **622,329,856 B**（26.1%），
28 层合计 62.9 MB/层。一步把这 2.384 GB 全读一遍（每步每参数用一次），
于是 55.71 ms 对应 **42.8 GB/s**，profiler 那一遍的 61.05 ms 对应 **39.1 GB/s**；同一台机器上
`256 MiB` fp32 张量 `sum()` 的流式读是 **70.5 GB/s**。也就是说 decode 跑在**流式上限的
55–61%**，还有 1.6–1.8 倍的余量——这正是"小 M 打不满带宽"的数量级，也与 §7.195 里面板 bmm
要解决的是同一件事（那一节证的是逐位等价，本节给的是整步的份额）。

顺带一个可核对的恒等式：`lm_head.weight.data_ptr()` 与 `embed_tokens.weight.data_ptr()` **相同**
（`tie_word_embeddings=true`），所以 `parameters()` 把这块 622 MB 数了两遍
（`n_params` 751,632,384 对唯一 596,049,920），而一步只读一遍。

**第四件事实：算子级看，一步的 51.47 ms 里 bmm 占 37.27 ms，而且 bmm 的调用次数正好是 113。**

| 算子 | 每步 ms（profiler 差分，÷16） | 每步调用次数 |
| --- | --- | --- |
| `aten::bmm` | 37.27 | 113 |
| `aten::_scaled_dot_product_flash_attention_for_cpu` | 2.61 | 28 |
| `aten::mul` | 1.03 | 478 |
| `aten::mm` | 0.92 | 0 |
| `aten::index_copy_` | 0.79 | 56 |
| `aten::as_strided` | 0.74 | 1269 |
| 全部 56 个算子合计 | 51.47 | — |

113 = 4 × 28 + 1：每层 4 个线性（`qkv_proj`、`o_proj`、`gate_up_proj`、`down_proj`）+ 1 个
`lm_head`，全部走 `_linear` 的面板 `torch.bmm` 分支（`mini_vllm/layers/linear.py:50`）；
`flash_attention` 28 次正好一层一次，`index_copy_` 56 次正好一层两次（K 与 V 各一次写入）。
这几个整数对得上，说明钩子与 profiler 看的是同一条路径，不是两个不同的实现。

**第五件事实：同一个 622 MB 头，`F.linear` 在 16 线程上要 34.32 ms，引擎里只要 10.63 ms。**
把 `lm_head.weight` 直接喂给 `torch.nn.functional.linear([1,1024], [151936,1024])`，中位
**34.32 ms**（18.1 GB/s）；引擎里同一个头是 **10.63 ms**（58.5 GB/s），差 **3.2 倍**。
方向与 §7.195 及 `linear.py:19-24` 注释里 8 线程那组（34.8 → 18.9 ms）一致，量级也对得上
（16 线程下引擎这侧是 10.63 ms）。这一条是本节唯一"两个实现比同一个数学"的地方，
读法应当是"面板 bmm 在这个形状上比 ATen 的 GEMV/MV 路径快得多"，而不是"某一侧算错了"。

这条口径抓不到什么：

1. 单形状单模型：144 token 单序列、0.6B fp32、16 线程。门禁跑的是 B8（8 条并发）与 intra 8，
   两个数字都不同档；本节的百分比不能直接搬到 B8 的 93 ms 步长上（§7.200 的 cut A 那条是
   B=8、temp 0.7，采样占 32.3%，与本节 0.6% 差两个量级——差别全在采样温度/批大小）。
2. `trace` 的 `step_ms` 与钩子合计的 1.01 ms 差值，本节当作"模型外 + 钩子开销"一个数，没有
   再区分调度、采样前后处理、tracing 本身各占多少；所以"98.2% 的步长在组件里"是上界。
3. 算子表来自 profiler 差分，absolute 值被 profiler 抬高约 9%（60.89 vs 55.71），且
   `mm` 的每步次数是 0——说明这些线性全部走了 bmm，但"prefill 步也一样"没有单独验。
4. 2.384 GB 是"权重唯一字节数"，不是"实测内存流量"：缓存行、面板视图（零拷贝）与
   `index_copy_` 的 KV 写入都不计在内，所以 42.8 GB/s 是**下界口径**的效率，真实内存流量略高。
5. "每步每参数读一次"是静态推理，不是计数器读数；没有用 PMU/`perf` 去数 cache miss，也没有
   验证面板 bmm 是否把同一块 622 MB 读了多遍（若读了多遍，实际带宽会更低、余量更小）。
6. 只测了 greedy：采样 0.32 ms 是 `temperature=0.0` 的 argmax 路径，`temperature=0.7` 的
   44.4 ms 见 §7.200；把本节份额与那一节混用会得到错的结论。

### 7.205 分块预填的账：1024 token 拆成 4×256 与一次装完只差 0.7%，拆到 128 贵 38%、拆到 64 贵 89%；步数由预算决定，而块一掉到 256 以下就跌回 16 线程

本册已经把调度器的切分逻辑静态量过一遍：`max_num_batched_tokens=4` 时只看队列、`num_scheduled_tokens`
与"只切队首"的守卫，那一节自己写明"没有跑 forward"（§7.152）。分块预填的注意力掩码与
"整段预填对分块预填只差一个浮点末位"也量过（§7.156）。但**没有一节在真引擎里量过"一块 prefill
要多少毫秒、拆成 N 块要多久"**——§7.143 的 caveat 第 4 条（"没算 `max_num_batched_tokens`
对单步的约束，也没算分块预填把长 prompt 摊到多步的情形"）就一直开着。本节把同一条 1024 token
的提示按 7 档预算切开，量步数、每块的 token 数与耗时、每块实际用到的线程数，以及总 ttft。

口径：

1. 本机 32 逻辑核 / 16 物理核，`torch 2.15.0+cpu`，`set_num_interop_threads(1)`，intra 设成 **16**
   （引擎装载值，不是门禁的 8）；一节里的 prefill 会在 `_run_prefill` 里临时换成
   `prefill_threads(...)` 的返回值（`mini_vllm/engine/model_runner.py:714-722`）。
2. 引擎参数照门禁契约：`dtype="float32"`、`max_model_len=2048`、`max_num_seqs=16`、
   `kvcache_block_size=32`、`num_kvcache_blocks=256`、`enforce_eager=True`、关前缀缓存
   （`benchmarks/bench_gate.py:222-230`）。本节**只改** `max_num_batched_tokens`；另有一组
   余数块的用例显式换成 `kvcache_block_size=256`，正文里单独标注。
3. 输入固定 1024 token（一句英文重复后按分词结果截断，`AutoTokenizer` 的 id 序列），贪心 8 token
   （`temperature=0.0`、`ignore_eos=True`）。第一张表每档跑 3 次生成取中位，其余几张表每档先热身一遍
   再取 1 次。第一张表的逐块耗时是第 1 次重复的 `forward_ms`，合计与 ttft 是 3 次重复的中位
   （两者差在 0.3% 以内，所以表里不对每一次重复做区分）。
4. 计时全部用引擎自己的 `trace` 回调（`mini_vllm/engine/llm_engine.py:136-145`）：`forward_ms`
   是一次 `model_runner.run` 的时间，`step_ms` 还含调度与后处理；`ttft` 取所有 prefill 步
   `step_ms` 之和。`n_tokens` 在这一步是正数就表示 prefill 的 token 数（`:129`）。
5. 线程数在 `model.forward` 外面读一次 `torch.get_num_threads()`——`_run_prefill` 换的正是这个
   进程级值（`model_runner.py:718` 与 `:722`），所以每个 prefill 步能取到一个采样点。
6. 期间宿主 load average 在 6 到 13 之间浮动（同一台机器还有别的负载），所以档间 1% 到 3% 的
   差别不可解释；本节只读 10% 以上的差别，以及方向一致的单调关系。

**第一件事实：只要块不小于 256 token，拆几块几乎不花钱。** 同一条 1024 token 的提示：

| `max_num_batched_tokens` | prefill 步数 | 每步 `n_tokens` | 每块 `forward_ms` | 预填合计 ms（3 次中位） | ttft ms | 对一次装完 |
| --- | --- | --- | --- | --- | --- | --- |
| 2048 | 1 | 1024 | 2267.9 | 2274.7 | 2274.8 | — |
| 1024 | 1 | 1024 | 2228.9 | 2244.3 | 2244.3 | −1.3% |
| 768 | 2 | 768 / 256 | 1674.0 / 608.0 | 2282.0 | 2282.1 | +0.3% |
| 512 | 2 | 512 / 512 | 917.6 / 1062.3 | 1915.6 | 1915.7 | −15.8% |
| 256 | 4 | 256 × 4 | 522.2 / 556.1 / 576.1 / 605.3 | 2259.8 | 2259.9 | −0.7% |
| 128 | 8 | 128 × 8 | 338.7 到 480.7 | 3144.5 | 3144.7 | +38.2% |
| 64 | 16 | 64 × 16 | 272.5 到 329.2 | 4304.5 | 4304.8 | +89.2% |

步数就是 `ceil(1024 / 预算)`，最后一块是余数：预算 768 时是 768 + 256，因为
`seq.num_scheduled_tokens = min(num_tokens, remaining)`（`mini_vllm/engine/scheduler.py:96`）。
**4 块 256 与 1 块 1024 的差是 −0.7%，2 块 512 甚至比一次装完便宜 15.8%**——分块预填在这棵树里
不是"多付几倍权重读"的故事，因为一次 1024 token 的 prefill 本来也没跑在权重带宽上（见事实三）。
真正的台阶出现在 256 以下：128 贵 38%，64 贵 89%。第一张表的 7 档预算下，8 个贪心 token
（`34208, 916, 279, 15678, 5562, 13, 576, 3974`）逐档相同，所以这个台阶是纯耗时，不是数值。

**第二件事实：256 这个数出现两次，一次是块的下限，一次是宽池的门槛，它们正好重合。**
`max_num_batched_tokens` 会被 `Config` 抬到不小于块长（`mini_vllm/config.py:70-72`），而宽池的
判据是"这一步的 positions 不少于 256 个 token 且处处 +1"（`_WIDE_PREFILL_MIN_TOKENS = 256`
在 `mini_vllm/engine/model_runner.py:29`，判定在 `:651` 与 `:670`）。于是：

- 默认块长 256 时，除最后一块余数外**每个块都 ≥ 256，因此每个块都走宽池**；
- 块长 32（门禁值）时，预算压到 128 或 64 会切出 128/64 token 的块，`positions.numel() < 256`，
  `wide=False`，走 `mini_vllm/platform.py:102-103` 的 `min(16, physical)`，也就是**比装载值还窄**。

实测的线程宽度与上面对得上：第一张表里 256/512/768/1024 的块全部看到 **24** 线程，128 与 64 的块
全部看到 **16** 线程。余数块也会掉回窄池——300 token 的提示、块长 256、预算 256 切成
`[256, 44]`，两块分别看到 24 与 16 线程，耗时 509.3 + 235.5 = 744.8 ms，而同一提示装进一块
（预算 512）只要 584.5 ms，**贵 27.4%**，全部差价来自那个 44 token 的尾巴。同一个提示、
块长 256、预算 2048 时是一块 1024，看到 24 线程、2297.2 ms。

**第三件事实：每多一步 prefill，要付一笔约 164 ms 与块长几乎无关的固定成本。** 把一条提示
整段装进一步、只变长度（块长 32、关前缀缓存、装载 16 线程）：

| token | 16 线程下的 prefill ms | 24 线程下的 prefill ms | 实际线程 | ms/token（16 线程） |
| --- | --- | --- | --- | --- |
| 32 | 205.8 | 214.7 | 16 | 6.43 |
| 64 | 249.8 | 259.2 | 16 | 3.90 |
| 96 | 283.0 | 290.4 | 16 | 2.95 |
| 128 | 324.4 | 327.4 | 16 | 2.54 |
| 192 | 415.1 | 401.4 | 16 | 2.16 |
| 256 | 511.8 | 487.8 | 24 | 2.00 |
| 384 | 676.7 | 657.4 | 24 | 1.76 |
| 512 | 929.4 | 901.6 | 24 | 1.82 |
| 768 | 1679.6 | 1520.3 | 24 | 2.19 |
| 1024 | 2336.6 | 2206.9 | 24 | 2.28 |

窄池那 5 个点（32 到 192）用 `a + b·n` 拟合是 **a = 163.9 ms、b = 1.308 ms/token**，5 个点的
残差都在 2.3% 以内；用它预测上面那个 44 token 的尾巴是 163.9 + 44 × 1.308 = 221.5 ms，
实测 235.5 ms（高 6.3%）。所以"拆成 N 块"的代价基本就是 (N − 1) × 164 ms：
8 块 128 多付 7 × 164 = 1148 ms，实测比一次装完多 870 ms（38.2%）；16 块 64 多付
15 × 164 = 2460 ms，实测多 2030 ms（89.2%）。

这 164 ms 不是搬权重的下限：唯一权重 2.384 GB 按同一台机器 256 MiB 流式读的 **70.5 GB/s**
（§7.204）只要 33.8 ms。算子级看，64 token 的一步里 **112 次 `aten::mm` 已经要 170.4 ms**
（单次 1.52 µs），占这一步 235.2 ms 的 72%，而 1024 token 时同样 112 次是 1193.0 ms
（单次 10.65 µs）——也就是说小 M 的 GEMM 只跑到大 M 时 **七分之一**的单次效率，固定成本主要长在
这里，不在这棵树自己的面板路径上（prefill 的 M 大于 `_BMM_PANELS`，`mini_vllm/layers/linear.py:81`
把它挡回 `F.linear`；112 = 4 × 28 次 `aten::mm` 正对应每层 qkv、o_proj、gate_up、down）。

**第四件事实：分块只切队首，从不跨请求拼块；但装得下的短提示照样并成一步。** 两个 768 token
的提示与四个 128 token 的提示，各配三档预算：

| 用例 | 预算 | 每步 `n_tokens` | 每步 `n_seqs` | 每步 ms | 线程 | prefill 合计 ms |
| --- | --- | --- | --- | --- | --- | --- |
| 2 × 768 | 768 | 768 / 768 | 1 / 1 | 1780.1 / 1765.6 | 24 | 3545.7 |
| 2 × 768 | 512 | 512 / 256 / 512 / 256 | 1 / 1 / 1 / 1 | 888.9 / 590.1 / 873.0 / 587.7 | 24 | 2939.6 |
| 2 × 768 | 256 | 256 × 6 | 1 | 517.2 到 596.0 | 24 | 3327.1 |
| 4 × 128 | 512 | 512 | 4 | 795.6 | 16 | 795.6 |
| 4 × 128 | 256 | 256 / 256 | 2 / 2 | 542.2 / 535.3 | 16 | 1077.5 |
| 4 × 128 | 128 | 128 × 4 | 1 | 316.2 / 321.0 / 321.9 / 322.6 | 16 | 1281.7 |

两处读法。(1) 2 × 768 在预算 512 时切成 `512 / 256 / 512 / 256`：第二条提示**从不在第一条
没预填完时插进来**，这正是 `scheduler.py:90-92` 那条"只有队首可以拆"的守卫在真实步长上的样子；
预算 256 时是 6 块 256，两条提示各 3 块，`n_seqs` 始终是 1。(2) 4 × 128 在预算 512 时**一步装完
4 条**（`n_seqs=4`、795.6 ms），压到 256 变 +35.4%、压到 128 变 +61.1%——短提示被预算挤成多步时，
每步那 164 ms 是白付的，而 4 条短提示合起来仍小于 256，所以**并批反而拿不到宽池**（16 线程），
这与 `wide_prefill_applies` 只认"positions 处处 +1"的设计一致。

顺带一个反向的观察：把两条 768 装进**同一步**（预算 2048）时 `n_tokens=1536`、`n_seqs=2`，
positions 在每个序列边界重新起算，于是 `wide=False`、看到 16 线程，这一步 3313.1 ms；
而两块 768 各自走宽池，两次运行分别是 3090.3 ms 与 3545.7 ms。也就是说"批进窄池"和
"分开走宽池"的差别在 ±7% 以内且两次运行方向相反，本节只能说**批到宽池之外没有更快**，
不能说谁稳定更快。

**第五件事实：本节所有数字都必须钉在 `dtype="float32"` 上，因为这台机器的 checkpoint 缺省是 bf16。**
`dtype` 留成 `"auto"` 时走 `mini_vllm/config.py:127-128` 的 checkpoint 分支，而
这个 checkpoint 的 `config.json` 写着 `torch_dtype: bfloat16`，于是权重真的是 bf16（`qkv_proj.weight` 的
`dtype` 是 `torch.bfloat16`）；门禁自己钉的是 `float32`（`benchmarks/bench_gate.py:222`）。同一台机器、
同一条 1024 token 的提示，两种 dtype 的量级差是：prefill **2336.6 ms（fp32）对 11557.6 ms（bf16）**，
每 token **2.28 对 11.29 ms**；decode 反过来，bf16 一步 41.2 到 65.6 ms，fp32 一步 56.2 到 70.2 ms
（长度 32 到 1024）。bf16 那一组只换了 `dtype`，其余是 `Config` 缺省（`max_model_len=40960`、
`max_num_seqs=512`），所以只读量级差，不能逐项对比。

顺带把门禁自己摆在分块预填的位置上：三个 perf 用例的提示长度是 128、8 × 128、512
（`benchmarks/golden/golden.json` 的 `perf_cases`），最长的一条 1024 token 也小于
`max_num_batched_tokens=2048`（`benchmarks/bench_gate.py:225`），所以**门禁从不触发分块预填**——
本节记录的是一个门禁进不去的区域，任何只影响"块长小于 256"的改动都不会被门禁的 `perf_index`
看见。

**这条口径抓不到什么**：(1) 只比了贪心 token，没有逐位比 logits：分块与整段的末位差归 §7.156
（那一节量到差一个浮点末位），本节不重复。(2) 只有单条长提示与"2 长 / 4 短"两种批形状，
真实负载里的多请求交错、`preempt`（`scheduler.py:166-171`）与 KV 池压力都没进本节；预算压到
256 时 KV 池还剩多少块也没记。(3) 164 ms 的固定成本只给了量级与一个候选解释（小 M 的
`aten::mm` 单次效率），没有拆到 kernel：要拆得在 profiler 里抓 op 之外的 aten 内部件，
本节只到"112 次 mm 占 72%"这一层；而且 128/64 那一档同时丢了宽池（块 <256 必然窄），
所以"固定成本"与"窄池"这两个原因本节没有分开——要分开得让块小于 256 而线程仍是 24，
这棵树做不到：`prefill_threads(wide=False)` 恒为 `min(16, physical)`
（`mini_vllm/platform.py:102-103`）。(4) 只测 fp32 与"缺省 auto = bf16"两点，没有 fp16，
也没测 bf16 下的分块经济性——bf16 每 token 11.3 ms 的量级下，固定成本的占比会完全不同，
第一张表那条 256 的台阶未必还落在 256。(5) 没测分块与前缀缓存一起打开时跨块的块命中（`hash_blocks` 的
`start` 依赖 `num_cached_tokens`，§7.166 的 caveat 就指着这条），本节全程关前缀缓存。
(6) 没走 HTTP/异步路径：`server/cli.py` 的 `--max-num-batched-tokens` 只落到 `Config`，
本节用的是离线 `generate`，异步引擎里"中途到达的请求能不能插进正在分块的队首"没有量。

## 8. 失败/超时处理

| 场景 | 动作 |
| --- | --- |
| 锁占用 | 立即退出，不排队 |
| 提案全否 | ledger `decision: "rejected", reason=no_approved_proposal`，释放锁 |
| 施工超时 | 保留 WIP commit/分支，ledger `timeout`，不合入 |
| 单测/精度失败 | 不合入，保留分支，ledger 记录失败 gate |
| 性能不达标 | 不合入，保留分支，ledger 记录 `perf_index` |
| 噪声 CV>8% | 门禁不重测：一次 CV>8% 即 `passed=false`、exit 1；重测须人工重跑。判定动词只有 `passed` / `rejected`：产物里写 `inconclusive` 是 `B1-verdict` ERROR（`scripts/check_evidence.py:279`），行里写它留下永久 `A52-ledger-artifact-decision` 警告（`RELEASE_STANDARD.md` §6.1 那 3 行），所以噪声轮一律 `rejected`，把噪声写进 `reason`/`failure_reasons`（`TEAM_PROTOCOL.md` §6） |
| push 失败 | 本地保留 commit 与分支，下轮重试；不影响是否合入的判断（台账无 `pushed` 字段，留痕写 `notes`） |
| 发现越界/改 golden | 立即回滚分支，ledger `policy_violation`，报告用户 |

---

## 9. 调度器 prompt（可直接复用）

> 线上调度任务使用的完整版本见 `docs/SCHEDULED_CYCLE_PROMPT.md`。

> 你是 mini-vllm CPU 优化的 PM。工作目录 `/home/lucasbai/code/mini-vllm`。
> 先读 `docs/CYCLE_RUNBOOK.md` 并严格执行。
> 1) `python scripts/cycle_guard.py start --agent agent1`；`acquired=false` 且 `reason=lock_busy` 才结束（其余 `reason` 见 §1 的分支表）。
> 2) 并行启动 8 个只读 specialist 各交 1 份 JSON 提案（角色见 docs/TEAM_PROTOCOL.md）。
> 3) 把提案原样交给 TL；只有 TL 回复 APPROVED 才能让对应 agent 施工。
> 4) 施工后跑 `scripts/ci_local.sh`（单测+golden+ABBA 门禁）。
> 5) 只有 TL 回复 SIGNED 且门禁全绿，才 commit/push 并合入 prerelease；
>    绝不碰 main。失败也要写 ledger、保留分支、释放锁。
> 6) 最后用一行汇报结果和证据路径。
> 预算 10 分钟；超时就保留分支、标记 timeout、不合入。

---

## 10. 10 分钟预算表

| 阶段 | 预算 | 超时动作 |
| --- | ---: | --- |
| P0 取锁/切分支 | 20s | 结束 |
| P1 八路提案 | 3min | 收已有提案，abstain 补齐 |
| P2 TL 裁决 | 1min | 本轮结束 |
| P3 施工 | 4min | 保留 WIP，不合入 |
| P4 门禁 | 4min | 保留结果，记 `rejected`（无门禁可跑）/ `timeout` |
| P5/P6 Review+merge | 2min | 保留分支，下轮重试 |
| P7 ledger/trend | 1min | 先补记录与派生产物再释放锁（§7 的顺序：ledger → publish → commit → push → release） |

预算总和略大于 10 分钟是允许的；**关键路径是 P0→P4**。如果 P4 预计超过
10 分钟，PM 应只跑 `decode_b1 + decode_b8` 的快检，并在 ledger 的 `reason` 里写明
`partial` 与跳过的那几个 case（行里没有 `partial` 这个字段，`scripts/check_evidence.py:74-75` 的
`REQUIRED` 与 `record_ledger.py` 都不认它），不得当作 accepted 合入。

P7 的超时动作**不是**“先释放锁”：锁是这一轮还在写 `.orchestrator/proposals/<run_id>/`、`benchmarks/ledger/<run_id>.json` 和派生产物的凭据，提前 release 会让下一轮拿同一个 `prerelease` 起跑，两轮同时重建登记表与看板。而且 `prelease_publish.py` 在没有本轮台账行时直接拒绝（`refusing to publish: run scripts/record_ledger.py first ...` / `... its ledger row is missing`，`scripts/prelease_publish.py:742`、`:752`），所以“先释放锁、回头补记录”会把 publish 拖到别人的轮次里。时间不够时按 §7 的顺序把行和产物补完再 release；真来不及就保留分支、由下一轮接手，不要把 release 提前。

### 7.206 一批里的邻居改不了我的 logits：批跑与单跑只差 5e-06–6.9e-05，而 192 个贪心步的最小余量是 1.87；把 dtype 交给 `auto` 这条差立刻变成 0.17

本节接着 §7.204 的 decode 步账和 §7.205 的分块预填账，补的是这两节都没碰的一个组合：
**一个批里有邻居时，某一行的 logits 会不会被邻居改掉**。§7.205 的表全是单序列（每次 sampler 调用恰好 1 行），
§7.204 量的是步长与线程，谁都没量过"同一条 prompt 单独跑"与"和另外几条一起跑"的数值距离，
更没量过这个距离相对于贪心所需的余量有多大。量它的动机是一个真实事故：整轮 pytest 偶发在
`tests/test_engine_e2e.py::test_batched_requests_match_individual_runs` 失败一次（批量贪心第 4 个 token 出 0、
参考 15），本节先把"批处理本身能造成多大差"钉成一个数，好判断那次失败能不能用噪声解释。

口径：

1. 本机 32 逻辑核 / 16 物理核，`torch 2.15.0+cpu`，`set_num_interop_threads(1)`，intra 设成 **16**
   （探针装载值，不是门禁的 8；§7.203 已量过 8 与 16 在 decode 上的差别），fp32。
2. 引擎按门禁契约构造：`dtype="float32"`、`max_model_len=2048`、`max_num_seqs=16`、
   `kvcache_block_size=32`、`num_kvcache_blocks=256`、`enforce_eager=True`
   （`benchmarks/bench_gate.py:222-230`）；**唯一刻意不同的是前缀缓存关着**，否则跨请求的块命中会把
   "邻居"和"缓存"混成一个变量。
3. 提示词取自同一条固定 token 流的截断（`w1 w2 w3 …` 编码后取前 L 个），L ∈ {64, 128, 256, 300, 512}；
   生成用 `temperature=0.0`、`max_tokens=4`，贪心。
4. logits 在 **`Sampler.forward` 入口**采（`mini_vllm/engine/model_runner.py:752` 调用，
   `mini_vllm/layers/sampler.py:109` 定义）：包一层记录 `logits.clone()` 与该次选出的 token，
   不改任何仓库文件。注意力/线性路径都在采样之前，所以这样采到的就是"这一步算出来的整行"。
5. 差值一律取**同一进程内**同一形状 A/B 的 `max |Δlogit|`（绝对量，不是相对量），因为要回答的是
   "贪心会不会翻"，而贪心看的就是绝对差。比较都在同一进程内做同一形状的 A/B：L=64 与 L=300 的
   B=2/4/8 三档复用同一个引擎（每个配置之间引擎不重启，靠块池回收），其余配置每档新起引擎，
   避免复用把上一轮的块序带进来；两批的数值同量，第一张表里能对上。
6. 三组对照：单跑同一条 prompt 两次（确定性基线）、单跑 vs 批跑（邻居效应）、fp32 vs `dtype="auto"`
   （缺省 dtype 的效应，`mini_vllm/config.py:127-128` 把 `auto` 解成 checkpoint 的 bfloat16）。

确定性基线是先要排掉的：同一条 64 token 的 prompt 在同一个引擎里连跑两次，4 步 logits 的
`max |Δ|` 是 **0.0 / 0.0 / 0.0 / 0.0**，token 也逐位相同。也就是说这台机器上 fp32 贪心是
逐位可复现的，后面看到的任何差都来自"这一批里还有谁"。

批跑与单跑的差（表里每个格子是 4 个 decode 步的最大绝对差，单位 logits）：

| 几何 | 步 0 | 步 1 | 步 2 | 步 3 |
| --- | --- | --- | --- | --- |
| L=64，B=2 | 8.0e-06 | 2.77e-05 | 1.19e-05 | 1.76e-05 |
| L=64，B=4 | 8.3e-06 | 1.74e-05 | 1.34e-05 | 1.76e-05 |
| L=64，B=8 | 8.3e-06 | 1.74e-05 | 1.67e-05 | 1.74e-05 |
| L=300，B=2 | 5.2e-06 | 1.67e-05 | 1.22e-05 | 1.19e-05 |
| L=300，B=8（预算 4096） | 6.0e-06 | 1.6e-05 | 1.4e-05 | 1.3e-05 |
| L=128，B=8 | 8e-06 | 1.3e-05 | 2e-05 | 6.9e-05 |
| L=128，B=16 | 8e-06 | 1.3e-05 | 1.9e-05 | 5.1e-05 |
| L=256，B=8 | 9e-06 | 1.4e-05 | 1.3e-05 | 2.1e-05 |

三件事从表里读出来：

第一，**邻居效应是 1e-05 量级，而且不随批大小单调增长**。B=2 与 B=8 在同一档上几乎同量
（L=64：2.77e-05 vs 1.74e-05），说明它不是"邻居越多越脏"的累加，而是"这一批的形状变了、
GEMM 与注意力的分块跟着变"的一次性末位重排。同一批里 8 份**完全相同的 prompt** 的 logits
也不是逐位相同的：B=2/B=4 时行间差 0.0，B=8 时步 1–3 行间差 1.19e-05 / 1.12e-05 / 9.8e-06，
因为 8 条序列的 KV 落在池里不同的块上（`kvcache_block_size=32`、256 块），地址对齐不同。

第二，**相对量比绝对量更说明问题**：这一档 logits 的 `abs().max()` 是 18.1–24.5，6.9e-05 对应
相对 2.8e-06。这正是 fp32 单精度在 K=1024 上做归约时该有的量级（相对量折成 ulp 是几个到三十几个），
不是 bug 的签名。

第三，**把 dtype 交给 `auto` 时，同一个问题换了一个量纲**。同一条 L=64 的 prompt，`dtype="auto"`
（= checkpoint 的 bfloat16）与 fp32 的 logits 差是 **0.1686 / 0.1624 / 0.1965 / 0.1793**，
absmax 是 23.54 / 24.52 / 18.09 / 23.38，相对约 0.8%——比批处理的 2.8e-06 大 **两个半数量级**。
这一次贪心的 4 个 token 恰好还一样（两边都是 `17, 20, 289, 17`），但这只是余量足够大时的运气，
不是 bf16 安全的证据；门禁把 `dtype="float32"` 钉死（`benchmarks/bench_gate.py:222`）的那条理由，
在数值上就是这两个数之间的距离。

那么"批处理会不会翻掉贪心"？把余量摊开看。用单跑在 12 条 48 token 的 prompt 上各走 16 步，
一共 **192 个贪心步**，记录每步的 top1−top2 差：

| 统计量 | 值 |
| --- | --- |
| 最小余量 | 1.871 |
| p5 | 3.293 |
| 中位数 | 7.597 |
| 最大 | 9.248 |
| < 1e-2 的步数 | 0 |
| < 1e-3 的步数 | 0 |

最小余量 1.871 是本节噪声上限 6.9e-05 的 **2.7 万倍**。也就是说：在 fp32 + 这个模型上，
"批里多了一个邻居"要把一个贪心 token 翻掉，需要两步的 logits 在 1e-05 量级上就撞成并列，
而实测 192 步里一次都没有出现小于 1e-02 的余量。批处理噪声翻贪心不是"绝不会"，
而是"需要余量掉到 1e-05 才会"，这在本模型的 logits 尺度上（absmax 18–25）不是常态。

顺带记一条**会骗人的观测**，它是本节第一版探针踩过的坑：8 条 300 token 的 prompt、
`max_num_batched_tokens=2048` 时，8×300=2400 装不进一个 prefill 步，调度器**按序列切批**
（不是按 token 切序列），sampler 在这一轮里被调用 **5** 次，形状依次是 `[6, V]`、`[2, V]`、
`[8, V]`、`[8, V]`、`[8, V]`——前两次是 prefill 的两块（先 6 条、后 2 条，每条 300 token 都是完整的），
后三次才是 decode。把预算放到 4096 就只剩 4 次调用、第一次就是 `[8, V]`。
谁要是把"sampler 第几次被调用"当成"decode 第几步"，就会在分块预填和批同时出现时读到
16.66 这种差（本节确实先读到过），并误判成批处理路径算错了——判据很简单：
**先打印每次调用的形状与行数，行数不等于批大小，就说明这一步是 prefill 的一块**。
这条也解释了为什么门禁从来碰不到这个组合：`decode_b8` 是 8×128=1024 token，一次装完
（§7.205 已量过这点），§7.205 的预算表又全是单序列、每次调用恰好 1 行，两处都不受影响。

最后回到那次偶发失败。本节量到的批噪声上限是 6.9e-05；那次失败位置的差是 **0.56**
（`logit[15]=0.341`、`logit[0]=-0.223`），是本节噪声的约 8000 倍，而且那个位置的
top1−top2 余量是 0.0140（`15` vs `80`），`0` 连 top-5 都不在（第 5 名是 0.287，`0` 是 −0.223）——`0` 被选中只有一种可能：
那一行整体退化了（argmax 落回 0），而不是"被扰动了一点点的正确行"。所以本条记录的是
**证据链的一环**：那次失败不能用批处理噪声解释，必须另开一轮按"退化行"去查
（worker 在 tiny 模型上量到 engine 与 HF 的逐行差 ≤ 2.1e-07，本节没有复核这个数）。

这条口径抓不到什么：

(1) 只测 fp32 与 `dtype="auto"`（bf16）两点，没有 fp16、没有 int8，也没有 bf16 下的批噪声——
bf16 的噪声底是 0.17，那一档里"批处理会不会翻贪心"是另一个问题。(2) 只测
`temperature=0.0` 的 4 步，top-k / top-p / repetition penalty 全没进过采样器
（`mini_vllm/layers/sampler.py:144-146` 的贪心短路直接把后面整段跳过），所以本节对
非贪心采样的批间一致性没有任何断言。(3) logits 在 `Sampler.forward` 入口采，采样器之后的
ban / penalty 路径（`ban_ids`、`repetition_penalties`）没覆盖；本例 penalty=1 也不触发。
(4) 差值量的是"形状效应"而不是时间量，但同一进程内的分配顺序仍会影响块的落地位置，
换一个引擎装载顺序重跑，具体末位数字会变，量级不变。(5) 没有对 Qwen3-0.6B 做逐行 HF 对齐
（只在 tiny 模型上有 worker 的 2.1e-07 这个数），所以"批跑 1e-05 的差里有多少是引擎自己的
归约顺序、有多少是和参考实现之间的系统性偏差"没有分开。(6) 分块预填只看了 8×300 与 8×512
两档，且都撞在"整条序列被完整调度、只切批"的情形上；一条 300 token 之后还要被拆到第二块的
长 prompt（§7.205 尾部那档 300/256 的余数块）在**多序列**下怎么切、切完 sampler 调用几次，
本节没有量。

### 7.207 300 s / 224 次请求的 soak 里 RSS 在 0.1 MB 格点上一格没动（26 个排空点全是 4729.8 MB），但同一条序列把 settling ramp 算进去会给出 2125.2 MB/h 的假泄漏；24 小时窗口真正能钉住的是 0.08 MB/h 的速率上限，而"不 OOM"要到 1.8 GB/h 才会失败

本节补的是 §7.202（VmRSS 与池触碰）、§7.143（块池不变量）、§7.175（itl 尾部不在 metrics）都没覆盖的
那一个维度：**时间**。`docs/RELEASE_STANDARD.md` 的 G7 行要求"连续 3 accepted + 全量 core + 24h soak +
人工审批"，其中 soak 的对象写的是"固定并发 B=8、L=512、持续 24h、无 OOM/泄漏/抢占异常"；在此之前
`grep -c soak docs/CYCLE_RUNBOOK.md` 是 **0**，此前只有 `gates/115006/no_gate.json` 的 note 里留过一句
"'4h soak' … has no harness"。动机很直接：**"无泄漏"不是一个可观测量**，能测的只有"在 T 这么长的窗口里，
速率不超过 X"。

口径：

1. 本机 32 逻辑核 / 16 物理核，`torch 2.15.0+cpu`，`set_num_threads(8)`、`set_num_interop_threads(1)`，fp32。
2. 引擎按门禁契约构造（`benchmarks/bench_gate.py:222-230`）；**唯一刻意不同的是前缀缓存关着**，
   与 §7.206 同一理由，把"跨请求块命中"从变量里去掉。
3. 负载：同一条 512 token 的 prompt 复制 8 份，`temperature=0.0`、`max_tokens=16`，一轮 8 条请求全部
   跑完再起下一轮；共 28 轮 / 224 条请求 / 3584 个 decode token，窗口 300 s。选"每轮排空"而不是
   流水线，是为了在每个排空点采一个**空闲态** RSS：这时池已常驻、瞬时工作集已被减掉，剩下的净增长
   才叫泄漏。
4. 采样：每轮结束采 `VmRSS`（`/proc/self/status`，与 `benchmarks/bench_cpu.py:128` 同口径）、
   `VmHWM`（`:135`）、`stats()` 六键（`mini_vllm/engine/scheduler.py:50-58`），以及本轮 decode 步的
   `step_ms`（trace 回调，`mini_vllm/engine/llm_engine.py:136-145`）。探针在
   `/data/home/lucasbai/dsh_output/084705/cen/soak.py`，原始序列在同目录 `soak.json`。
5. 块代数只从代码复算，不引用文档：`_kv_block_bytes`（`mini_vllm/engine/model_runner.py:211-224`）给
   2×28 层×32 槽×8 KV 头×128 维×4 B = 7.34 MB/块，256 块声明 1879.0 MB（= 1792 MiB）。
6. 斜率用 OLS 在**后 settle 段**上算，并把"含 ramp 的全窗口斜率"并列——两者的差别就是本节的主题。

序列本身（单位 MB，空闲块是排空后的 `num_free_kvcache_blocks`）：

| 时刻 | VmRSS | VmHWM | 累计请求 | 空闲块 |
| --- | --- | --- | --- | --- |
| 装载完成 | 2879.3 | — | 0 | 256 |
| t=10.5 s | 3861.1 | 4283.3 | 8 | 256 |
| t=21.2 s | 4705.1 | 4834.4 | 16 | 256 |
| t=31.2 s | 4729.8 | 4866.2 | 24 | 256 |
| t=299.3 s | 4729.8 | 4868.3 | 216 | 256 |
| t=309.7 s | 4729.8 | 4868.3 | 224 | 256 |

三件事：

第一，**plateau 是真的平**：t=31.2 s 之后 26 个排空点全部是 4729.8 MB，极差 0.0 MB、四分位距 0.0 MB。
也就是说在 0.1 MB 这个读数格点上，278.5 s（224 条请求、3584 个 decode token）里的空闲态净增长是
**0.0 MB**。这比"斜率很小"更强：不是"测不出增长"，是"没有可读出的增长"。

第二，**一个合法台阶就顶掉整个 plateau（1850.5 MB 对 0.0 MB）**：从装载完成的 2879.3 MB 到 plateau 的 4729.8 MB
是 **+1850.5 MB**，其中 1879.0 MB 就是声明的 KV 池（实测/声明 = 0.985），是"池第一次被写"而不是泄漏。
把这段算进 OLS，全窗口斜率是 **2125.2 MB/h**；按 24 h 外推是 51.0 GB，比本机当时可用的 46791.5 MB 还多。
同一条 300 s 序列，一个算法给出"再跑一天必然 OOM"，另一个给出"一位没动"；差别不在精度，在于窗口里
混进了一个合法的一次性台阶。

第三，**plateau 上的 OLS 标准误是假的**：后 settle 段斜率 0.000 MB/h，形式标准误小到 1e-11 量级。
这不是精度高，而是 RSS 在 0.1 MB 上取整后成了一串常数，残差恒为 0，OLS 把"量化格点"当成了"没有噪声"。
任何拿这个标准误去写置信区间的记录都在自欺：**置信区间可以比真实误差小几个数量级**。

所以能写的只有单侧界。取可分辨漂移底噪 D_min = 1 MB（0.1 MB 读数格点，加 §7.202 那五个同形状进程
稳态 2787.3–2787.5 MB 只差 0.2 MB 的实测散布，取 1 MB 是保守值），窗口 T 内能保证的只有 r ≤ 2·D_min/T：

| 窗口 T | r_min（MB/h） | 该窗口能排除的 24 h 漂移 |
| --- | --- | --- |
| 300 s（本节） | 25.9 | 622 MB |
| 1 h | 2.00 | 48 MB |
| 6 h | 0.33 | 8 MB |
| 12 h | 0.17 | 4 MB |
| 24 h | 0.08 | 2 MB |

这张表是本节唯一的产出形态：**下限由窗口长度决定，样本密度不决定**。本节 300 s 给出的 25.9 MB/h
放到 24 h 尺度上毫无用处；但它同时证明了另一半——同一个负载在 4.6 分钟里一位不动，所以"每 60 s 采一个点、
采 1440 个点"并不能把 0.08 MB/h 变成 0.008 MB/h，只有把 T 拉长才行。以"一个季度吃掉一个 KV 池"
（1879.0 MB / 2160 h = 0.87 MB/h）作季度哨兵，能钉住它的最短窗口是 2·1/0.87 = 2.3 h，6 h 档留 2.6 倍余量。

"不 OOM"这条判据完全是另一个量级：与本节同一分钟内读 `/proc/meminfo`，MemTotal 63781.6 MB、
MemAvailable 46791.5 MB，减掉本进程常驻 4729.8 MB 还剩 42061.7 MB，除以 24 h 得 **1752.6 MB/h**。
即"24 h 内不 OOM"只在泄漏快于 1.8 GB/h 时才可能失败，而同一个 24 h 窗口能把泄漏钉到 0.08 MB/h——
两个判据差 **2.1e4 倍**（四个数量级）。结论不是"soak 没用"，而是这条子句里"无 OOM"必须降级为并列条件、
主判据换成斜率；否则一个 24 h 全绿的窗口会被读成"泄漏率为 0"，而它实际只说了"不快于 0.08 MB/h"。

块账本是另一条不需要 24 h 的信道，而且是**零容差**的：28 个排空点，`num_free_kvcache_blocks` 全部等于
`num_kvcache_blocks` = 256，违反 0 次；`preemptions` 28 个点全 0；`kv_cache_usage` 全 0.0。但按块代数，
B=8、L=512、`max_tokens=16` 时每序列 `ceil(528/32)` = 17 块，8 条共 136 块，只占池的 53%——这个形状
**结构上走不到抢占**（§7.143 把 preempt/evict 列为块池唯一会泄漏的路径）。所以这里的 `preemptions = 0`
只等于"这条路没被走过"，不等于"抢占路径无泄漏"；要覆盖它得另加一个把 256 块占满的压力臂。

步长侧没有漂移迹象：420 个 decode 步的 `step_ms` p50 是 152.49、p99 是 193.64、max 是 271.26（max 出现在
第一轮，正是首次触碰池那一步）。按三段分，p50 是 152.4 / 153.4 / 152.1，末段/首段 = 0.998；p99 是
202.8 / 185.7 / 175.6，末段反而更低。这窗口里既没有"越跑越慢"，也没有"分配变慢"的早期症状；
p99 直接从 trace 的 step_ms 算，不经过 metrics（§7.175 提醒过 itl 尾部不进 metrics）。

caveats：

1. 300 s 的窗口只值 25.9 MB/h；本节没有一句话是"24 h 也这样"，表里的 24 h 行是公式外推不是测量。
2. 只跑了一条 512 token prompt 的 8 份副本；prompt 内容/长度不同会不会改变 plateau 位置
   （块复用顺序不同），本节没量。
3. 主臂只用 136/256 块，结构上不触发抢占/驱逐，所以勉强认证的只是 happy path。
4. RSS 看不见两类泄漏：固定大小缓存"不增长但被复用"的泄漏，以及被 torch 缓存分配器吸收的小泄漏
   （进程内 RSS 是 live bytes 的上界而非账本，§7.202 口径第 5 条）。
5. 宿主是共享的，邻居突发可以先把进程 OOM 掉；OOM 归因必须同时看 MemAvailable 序列，
   本节只有一个时点的 MemAvailable。
6. 所有数字绑在 4 B/元素 fp32 与 7.34 MB/块上；换 bf16 减半、换模型线性变，块代数要跟着复算。

### 7.208 抢占要的不是"池子满"而是"池子满的同时还有一条序列正跨 32-token 块边界"：16 条 512-token 请求把 256 块占成 free==0 时，3 种形状共压出 9 次 preempt，66/66 条输出与 solo 逐 token 相同，5/5 次排空都回到 256/256，RSS 平台期极差 0.0 MB；而"16 条 2048 token"这个看起来更狠的形状其实一次也压不出来，只是让 12 条请求饿死

§7.207 的块账本 28 个排空点全绿，但那一节自己写明了它证明不了什么："主臂只用 136/256 块，结构上
不触发抢占/驱逐，所以勉强认证的只是 happy path"，并且点名"要覆盖它得另加一个把 256 块占满的压力臂"。
§7.143 也把 preempt/evict 列为块池**唯一**会泄漏的路径，`docs/RELEASE_STANDARD.md:405` 的 soak 子句
写的是"无 OOM/泄漏/**抢占异常**"。

已经有的那一次抢占是 §7.168 第四、五件事实：4 块池（`max_model_len=16`、块长 4）、两条 8 token 的
tiny 模型请求、手工 `step()` 推进，`preemptions` 从 0 变 1，被抢占那条带着已生成的 token 重预填后
与另一条逐位相同。那节自己的 caveat 写得很清楚："没有覆盖真实模型与真实显存预算下的块池大小"、
"没有量抢占对吞吐的影响"、"没有测 `preemptions` 在长期压力下反复增长的形态，本节只有一次抢占"。
本节补的正是那三条：真模型（Qwen3-0.6B）、门禁形状的 256 块池、`generate()` 公开路径、3 种形状
共 9 次抢占。

**抢占的触发条件是两件事的合取，这是本节最想钉住的一点。** 唯一的抢占点在 decode 回路
（`mini_vllm/engine/scheduler.py:109-121`）：`while not can_append(seq)` 为真时抢占 running 队尾。
而 `can_append`（`mini_vllm/engine/block_manager.py:200-201`）问的不是"池子还有没有块"，是
"这条序列**下一步**要不要开新块"，真正的谓词是 `_needs_new_block`（`:191-198`）——
`len(seq.block_table) < (len(seq) - 1) // block_size + 1`，只有当下一个 token 的索引正好落在块首才成立。
prefill 侧（`scheduler.py:78-86`）是另一套语义：`can_allocate` 返回 -1 就 `break`，整条序列
全有或全无地拒绝准入，**prefill 永远不抢占**，只会让后面的请求排队。于是"池子满"单独不产生抢占，
必须再叠一个正在跨边界的 decode。

这个合取解释了一个反直觉的负结果：把 prompt 拉到 2048 token（16 条 × 64 块 = 1024 块 = 4 倍池）
**压不出任何抢占**——准入只放 4 条进来（4 × 64 = 256，free 归 0），而 `_finish_reason`
（`scheduler.py:176-177`，`length_limit = min(max_tokens, max_model_len - prompt_tokens)` = 0）
让它们在到达最后一条块边界之前就以 `length` 结束，另外 12 条一直饿着，`preemptions` 停在 0。
要压出抢占必须选 `L ∈ [481, 512]`（16 条 × 16 块 = 256，正好 free==0）且 `L + max_tokens > 512`
（有块边界可跨）。也就是说 §7.207 那句"把 256 块占满的压力臂"里，"占满"和"跨边界"缺一不可。

口径：

1. 本机 32 逻辑核 / 16 物理核，`torch 2.15.0+cpu`，`set_num_threads(8)`、`set_num_interop_threads(1)`，fp32。
2. 引擎按门禁契约构造（`benchmarks/bench_gate.py:222-230`）：`max_model_len=2048`、`max_num_seqs=16`、
   `kvcache_block_size=32`、`num_kvcache_blocks=256`、`enforce_eager=True`；**前缀缓存关着**
   （与 §7.206/§7.207 同一理由）。块 7.34 MB，池 1879.0 MB = 8192 个 token 槽。
3. 三个压力形状 + 一个对照臂，全部共用**同一个引擎实例**、同一组 20 条 512 token 的确定性 prompt
   （`[[1000 + (i*37 + j) % 20000 for j in range(512)] for i in range(20)]`）、`temperature=0.0`、
   `ignore_eos=True`：对照（4 条一轮 × 5 轮 = 64/256 块）／ 3 个压力波（`max_tokens=16`，波间排空）／
   密集臂（`max_tokens=40`，跨 512 与 544 两个边界）／ 搅动臂（`max_tokens=128`，768 个 schedule 步，
   每 20 步采一次 RSS）。
4. 采样顺序固定：20 条 solo 基线（每条单独 `generate`，池恒空）→ 对照臂 → 压力波 0/1/2 → 密集臂 →
   搅动臂；每一臂结束都等池排空再起下一臂。
5. 计量点：`scheduler.stats()`（`scheduler.py:50-58`）经 trace 钩子逐 step 采 `num_free_kvcache_blocks`、
   `kv_cache_usage`、`preemptions`、`waiting`/`running`；`Scheduler.preempt`/`add` 在运行时被包一层记
   `seq_id`（不改文件）；每臂排空后读 `/proc/self/status` 的 `VmRSS`/`VmHWM`（与
   `benchmarks/bench_cpu.py:128-136` 同字段）。
6. 判定"抢占异常"用两条独立信道：**输出**（每条与 solo 逐 token 比）与**块账本**（排空后池必须回满、
   `kv_cache_usage` 归 0）。

| 臂 | 一次交多少 | `max_tokens` | 步数 | preempt | 见到的最小空闲块 | 排空后空闲块 | 输出与 solo 相同 | 排空态 VmRSS MB |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 对照（4 条一轮 × 5） | 4 | 16 | 16 | 0 | 188 | 256 | 20/20 | 4645.6 |
| 压力波 0 | 20 | 16 | 32 | 1（seq 56） | 0 | 256 | 20/20 | 4692.3 |
| 压力波 1 | 20 | 16 | 32 | 1（seq 76） | 0 | 256 | 20/20 | 4692.3 |
| 压力波 2 | 20 | 16 | 32 | 1（seq 96） | 0 | 256 | 20/20 | 4692.3 |
| 密集臂（跨 2 个边界） | 20 | 40 | 160 | 2（prompt 14/15） | 0 | 256 | 2/2（被抢占的） | 未采 |
| 搅动臂（768 步） | 20 | 128 | 768 | 4（prompt 12/13/14/15） | 0 | 256 | 4/4（被抢占的） | 4729.0（末 13 个采样） |

抢占**是真的发生了**，不是被调度器绕过去：三个压力波、密集臂、搅动臂的 `min_free_seen` 全部取到 0，
说明 `can_append` 确实返回过 False，走的正是 `scheduler.py:109-121` 那个
`while not can_append: self.preempt(self.running.pop())` 分支，而不是 `scheduler.py:124-131` 的
"池子连一条都装不下"的兜底 `RuntimeError`（该异常 0 次）。受害者是 running 双端队列的尾部，也就是
最近被接纳的那条；这个引擎没有优先级概念，"抢占谁"完全由入队顺序决定，不按剩余长度或年龄挑。

被抢占的序列走的是**重算**路径，不是换出到内存：`scheduler.py:166-171` 把状态改回 `WAITING`、
`is_prefill=True`、块全部 `deallocate`；`block_manager.py:182-189` 的 `deallocate` 再把
`num_cached_tokens` 归零（`:188`），所以下一次 prefill 要把这条序列的 `num_tokens` 全部重算一遍
（512 加上被抢占前已经吐出的 token）。这正好是"抢占正确性"最硬的那一问：重算出来的 KV 必须让后续
greedy 解码逐 token 复现原轨迹。实测 **66/66 条比较全部逐 token 相同**（3 波 × 20 + 密集 2 + 搅动 4），
其中包含全部 **9 个被抢占的序列实例**（3 + 2 + 4），0 处失配；对照臂 20/20 相同，说明"相同"不是因为
压力臂其实没产生压力，而是同一台引擎上压力与否都相同。

块账本这一侧是零容差的，而且是在被真正压到 0 之后回满：**5/5 次排空**（3 个波 + 密集 + 搅动）
`num_free_kvcache_blocks` 全部 = 256 = `num_kvcache_blocks`，`kv_cache_usage` 全部 = 0.0，
`waiting`/`running` 全 0，最终 `preemptions` 累计 9。9 次 deallocate/reallocate 循环里没有一块丢失，
也没有一次守恒违反——§7.143 点名的唯一泄漏路径被真实走过 9 次之后，一块都没漏。

RSS 是第三条信道，而且是三处都平：三个压力波的排空点 `VmRSS` 全是 4692.3 MB（极差 0.0 MB）；
搅动臂 38 个采样里最后 13 个全是 4729.0 MB（极差 0.0 MB；倒数第 14-19 个是 4728.9，全序列最高 4737.7 出现在第 5-6 个采样，都是 0.1 MB 格点上的抖动而不是台阶），`VmHWM` 到 5178.2 MB 只是波峰瞬时值。
搅动臂开头 2787.1 → 4729.0 MB 的 +1941.9 MB 是 KV 池第一次被触碰的一次性台阶（声明池 1879.0 MB
加上分配器余量），不是斜率；§7.207 已经把"把 settling ramp 算进 OLS"这个错误示范过一次。

**抢占次数小是结构性的，不是"这条路只被轻轻走了一下"。** 一次 `preempt` 释放的是整张 16 块块表，
而剩下的 15 条序列每条只需要跨约 1 个边界，所以一口气就能容纳；于是每个形状的抢占数天然是 1-4
而不是几十。搅动臂把步数从 32 拉到 768（24 倍）只把抢占数从 1 提到 4，同一原因。读这个数的时候
不能把"少"读成"浅"。

代价这一侧本节**不给数**：三个压力波的墙钟是 56.74 / 65.71 / 44.29 s，而同一台机器上两次完全相同的
默认配置对照轮次就差 16.9 s 与 26.6 s（1.6 倍宿主抖动，见同一分钟的 allocator 探针）；密集臂 61.91 s、
搅动臂 109.99 s 也都被这个抖动盖住。能说的是：这 5 个形状里 20 条请求全部完成，没有超时、没有异常、
没有第二次抢占落在同一次 `generate` 里。

caveats：

1. 只覆盖了**重算**这一条抢占路径。前缀缓存关着，`hash_blocks` 在 `block_manager.py:207-210` 直接
   early-return，于是 `hash_to_block_id` 永远是空的，`_handoff_hash`（`:77`）/`_retract_hash`（`:100`）
   一次也不执行。§7.143 的哈希索引"僵尸条目"在压满时是什么行为，本节**没有测**；要测它得另开一臂，
   变量从"抢占"变成"前缀缓存"。
2. 抢占数少（每形状 1-4 次），且只在一个缺口上测：缺口正好一条序列（272 对 256）。多个受害者、
   以及"抢占到一条都不剩"的兜底分支（`scheduler.py:124-131`）结构上没被走到，那两段仍是零覆盖。
3. `temperature=0.0` 是 greedy，所以"逐 token 相同"认证的只是**确定性重算**；采样未被固定时，抢占后
   重抽一个 token 是合法行为而不是缺陷，那种情况要另立判据。
4. 输出比较的窗口是 16/40/128 个 completion token，最长的一档也远短于真实长生成；重算 KV 在更长
   生成里是否仍逐位可复现，本节外推不了。
5. 单形状族：B=16、L=512、256 块、fp32 4 B/元素。块代数随 `block_size`、`num_kvcache_blocks`、
   prompt 长度线性变化，换形状"缺口算术"要重算，"恰好 1 次/波"不是普适常数。
6. 墙钟不可解释（宿主抖动 1.6 倍），所以"抢占贵不贵"这个问题本节拒绝回答；RSS 也只给单侧界
   （0.1 MB 格点 + §7.207 的 D_min = 1 MB），不是"泄漏率为 0"。

### 7.209 一个 decode step 不是只抢一条：8 条 32-token 请求配 8 块池，批量请求的第一个 decode step 就连抢 4 条；N 条配 N 块在 4/6/8/10 上分别抢 2/3/4/5 条且全落在那一步——§7.208 那句"抢占数天然是 1-4"只对 16 块/条的受害成立；同一形状换成 16 块池，min_free 同样摸到 0 却一次不抢

§7.208 caveat 2 自己写着"多个受害者、以及『抢占到一条都不剩』的兜底分支（`scheduler.py:123-131`）
结构上没被走到，那两段仍是零覆盖"；它的结论段又把"抢占次数少（每形状 1-4 次）"归因成
"一次 `preempt` 释放的是整张 16 块块表，而剩下的 15 条序列每条只需要跨约 1 个边界，所以一口气
就能容纳"。本节两句都要加限定：受害者持 1 块时，**同一个 decode step 里可以连抢多条**，抢占数不是
"1-4"而是"这一步里有几条在跨边界"的一半。

零覆盖那半（兜底 `RuntimeError`）本节仍然没走到，但把"为什么走不到"从"不知道"变成了一条可验的
论证链，见下面紧池臂与 `config.py:101-108` 那段。

口径：

1. 本机 32 逻辑核 / 16 物理核，`torch 2.15.0+cpu`，`set_num_threads(8)`、`set_num_interop_threads(1)`，fp32。
2. 小池必须同时缩窗口：`config.py:101-108` 拒掉 `0 < num_kvcache_blocks < ceil(max_model_len /
   kvcache_block_size)` 的配置（原文见下表 cfg 行），所以本节全部臂用 `max_model_len=64`
   （= 2 块窗口），池从 2 到 16 块。
3. 请求形状专为"受害者只持 1 块"设计：prompt 恰 32 token = 1 块，`temperature=0.0`、`ignore_eos=True`、
   `max_tokens=4`，于是第一次 decode 写 index 32 正好开新块（`block_manager.py:191-198` 的
   `_needs_new_block`），所有并发请求在**同一步**跨边界。
4. 每个臂一个独立引擎（池大小是构造参数），臂内先用同一引擎跑 solo 基线再跑批量臂；前缀缓存除
   "共享"臂外全部关闭（与 §7.206-§7.208 同一理由）。`Scheduler.preempt` 在运行时包一层，记
   `seq_id`、`num_tokens`、`len(block_table)`、`num_free_blocks`，不改文件。
5. 计量点：`scheduler.stats()`（`scheduler.py:50-58`）经 trace 钩子逐 step 采样，`_needs_new_block`
   只看 `num_free_blocks` 与块表长度，所以"受害持 1 块"和"受害前 free==0"这两列是抢占动作本身的
   入参，不是事后推断。

| 臂 | 池 / 窗口 | 并发 | preempt | 落在几步里 | 单 step 最多 | 受害持块 | 受害前 free | 排空后空闲 | 输出 = solo | 秒 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 饱和 | 8 块 / 64 | 8 | 4 | 1 | 4 | 全 1 块 | 全 0 | 8 = 8 | 8/8 | 6.14 |
| 标度 N=4 | 4 块 / 64 | 4 | 2 | 1 | 2 | 全 1 块 | 全 0 | 4 = 4 | 只记完成 4/4 | 0.94 |
| 标度 N=6 | 6 块 / 64 | 6 | 3 | 1 | 3 | 全 1 块 | 全 0 | 6 = 6 | 只记完成 6/6 | 1.11 |
| 标度 N=8 | 8 块 / 64 | 8 | 4 | 1 | 4 | 全 1 块 | 全 0 | 8 = 8 | 只记完成 8/8 | 1.31 |
| 标度 N=10 | 10 块 / 64 | 10 | 5 | 1 | 5 | 全 1 块 | 全 0 | 10 = 10 | 只记完成 10/10 | 1.51 |
| 宽松 | 16 块 / 64 | 8 | 0 | — | 0 | — | — | 16 = 16 | 8/8 | 5.35 |
| 紧 | 2 块 / 64 | 2 | 1 | 1 | 1 | 1 块 | 0 | 2 = 2 | 2/2 | 3.18 |
| 共享（前缀缓存开） | 2 块 / 64 | 2 | 1 | 1 | 1 | 1 块 | 0 | 2 = 2 | 2/2 | 2.94 |

"单 step 最多"这一列是本节的主结论：**饱和臂的 4 次抢占全部落在同一个 decode step 上**
（`preempts_per_step` 只有一个键，值 4），而 4/6/8/10 四档标度臂各自只有一个键，值是 2/3/4/5。
这不是抖动，是 `scheduler.py:109-121` 那个循环的算术：`can_append` 只要**一块**
（`block_manager.py:200-201`，`len(free) >= _needs_new_block(seq)`，而跨边界这一步
`_needs_new_block` 恰好只多要 1 块）；受害是 `running` 队尾，它此刻只持 1 块，于是释放的 1 块刚好
喂给队头。循环于是"弹队头（要调度）+ 弹队尾（当受害者）"交替推进，`while self.running` 在 running
被掏空时结束，剩下的请求留给下一步——N 条同时跨边界、池恰好 N 块时，这一步的抢占数就是 N/2
（实测 4→2、6→3、8→4、10→5，四档全中）。§7.208 读到的"1-4 次"是它的形状给的：那种形状里
受害者持 16 块，一次抢占就够喂完所有等待者，所以每步都是 1 次。

受害者的身份也有账：饱和臂四个受害的 `num_tokens` 全是 33、`len(block_table)` 全是 1、抢占前
`num_free_blocks` 全是 0 —— 它们正是刚刚跨过 index 32 的那批序列自己在被抢，而不是别处的长序列。
被抢的 4 条（seq 13/14/15/16）回到 WAITING 重预填 33 token（要 2 块），而此刻 4 条在跑的正好占满
8 块，所以它们等到前 4 条生成完（`max_tokens=4`）才被准入；8 条最终全部完成，`waiting`/`running`
排空后为 0，`preemptions` 停在 4，池回满 8/8、`kv_cache_usage` 0.0。

**"宽松"臂是这条结论的对照，也是 §7.208 那个合取条件的复核**：同样的 8 条 32-token 请求，
池给到 16 块，`min_free_seen` 同样取到 **0**，却一次抢占都没有——因为 free 归零发生在最后一条
序列正好拿到它的那块**之后**，没有任何一条在"需要时 free==0"。这跟 §7.208 的"池子满 + 正在跨
边界"是同一个合取，只是这里把两个因子的时序也拆开了：池子满还不够，得"跨边界那一刻池已满"。

**紧池臂与兜底分支。** 2 块池、2 条 32-token 请求：第一次 decode 抢 1 条（受害持 1 块、抢前 free 0），
抢完 `running` 空但 `scheduled_seqs` 非空（队头那条已经排上），所以 `scheduler.py:123-131` 的
`if not scheduled_seqs` 不成立，兜底不触发；随后被抢那条重预填并完成，2/2 与 solo 逐 token 相同。
兜底为什么在这套契约下撞不到，现在有两条可验的理由：(a) "池子连一条都装不下"这个状态在建引擎时
就被 `config.py:101-108` 拒了——实测原文是
`num_kvcache_blocks=8 cannot hold a single sequence of max_model_len=2048 tokens at
kvcache_block_size=32 (needs at least 64 blocks)`，也就是兜底文案建议的"抬高 num_kvcache_blocks"
与"缩 max_model_len"在构造期就已强制执行；(b) decode 侧要走到 `else: preempt(seq); break`
（`scheduler.py:114-116`，即"抢完最后一条仍 `can_append` 为假"），需要受害者的块 `ref_count > 1`
才能"抢了等于没抢"。"共享"臂专门开了前缀缓存让两条同 prompt 共享首块（`ref_count` 2）：
抢 1 条（受害正是持着那个共享块的那条），`deallocate` 只把 `ref_count` 降回 1、一块没放，但因为
`scheduled_seqs` 已非空，兜底依然不触发，而共享块的 KV 也没有被写坏——输出 2/2 与 solo 相同。

块账本与输出两侧照旧零容差：**8 次排空**（饱和、宽松、紧、共享 + 4 档标度）`num_free_kvcache_blocks`
全部回满到池大小、`kv_cache_usage` 全部 0.0；**20/20 条比较**（饱和 8 + 宽松 8 + 紧 2 + 共享 2）
与 solo 逐 token 相同，其中包含饱和臂那 4 条被抢占后重预填的序列。也就是说"同一步连抢 4 条"没有
换来任何一处 KV 错位——重算路径在"受害者只持 1 块"的极限形状下依然逐位可复现。

RSS 这一侧本节只能给一条**警告**，不能给数：四个臂的排空 `VmRSS` 是 2928.0 → 5438.5 → 7814.9 →
10201.6 MB，每换一个引擎涨 2386.7-2510.5 MB，而 0.6B fp32 权重正好是 2383937536 B（2383.9 MB）。
即 `del llm` 加 `gc.collect()` 并没有把上一个引擎还回去（每臂新增一份权重驻留），所以这些读数
**不可跨臂比较**，也不能当"泄漏"证据读。这是本节自己的探针缺陷，如实记在这里：要测每臂内存必须
一臂一进程。

caveats：

1. 小池必须同时缩窗口（`config.py:101-108`），所以本节是 64-token 窗口、32-token prompt、4 token
   生成，**不是**门禁的 2048/512/16 形状。N/2 这个比例是"受害者恰好 1 块"的极限形状给的，真实长
   受害仍然一步一次（§7.208 的 9 次抢占就是这样）；把两者写成同一个数会错。
2. 兜底 `scheduler.py:123-131` 依然 0 次触发。本节给的是"为什么在合法配置 + `ref_count==1` 下撞不到"
   的论证加一处 `ref_count>1` 的对照，不是"测过它是对的"；真要让那段跑起来还得构造分块 prefill 的
   半完成序列，本节没做。
3. 只覆盖重算路径（前缀缓存普遍关闭），`hash_blocks`/`_handoff_hash`/`_retract_hash` 的哈希索引
   在"共享"臂里只被轻轻碰了一次（两条同 prompt 共享首块），§7.143 的"僵尸条目"仍未测。
4. 输出比较窗口是 4 个 completion token，且是 greedy；"逐 token 相同"认证的只是确定性重算。
5. 并发上限 10（`max_num_seqs=16` 以内），块大小固定 32，单块 7.34 MB 的池只到 16 块 = 117 MB；
   比例 N/2 与块大小无关（它只依赖"受害者 1 块"），但没有在别的 `kvcache_block_size` 上验过。
6. 墙钟（0.94-6.14 s）里权重加载占绝对多数，且宿主抖动 1.6 倍（§7.208），所以本节不给抢占代价，
   只给次数与正确性。

### 7.210 分块 prefill 是真的：预算 32 时 128 token 的 prompt 被切成 4 段各 32 token，`num_cached_tokens` 精确走 0→32→64→96→128，2/2 条输出与整段 prefill 逐 token 相同；而"被丢弃的 step"走的是另一条路——`_requeue_unaccounted` 把两条已排上 128 token 的序列原样退回、整套重预填一次，输出 2/2 也相同，但 `preemptions` 停在 0，它数不出这类白干的工作

§7.209 caveat 2 说兜底分支要真跑起来"还得构造分块 prefill 的半完成序列，本节没做"。本节把分块 prefill
这条路走了一遍，结论是它**不**通向那个兜底：分块 prefill 的半完成序列在 `waiting` 里持着自己的块表，
下一次 pass 走的是"已有块表 → 只扣剩余 token"那一支（`scheduler.py:88-89`），不会再问
`can_allocate`，所以撞不出 `can_allocate == -1`。倒是顺手量到了另一条以前只有注释没有数的路径：
`_requeue_unaccounted`（`scheduler.py:141-164`）——一次被丢弃的 step 之后，序列靠它退回 `waiting`
并整套重预填，而不是被当成 decode 一步一步走坏。

口径：

1. 本机 32 逻辑核 / 16 物理核，`torch 2.15.0+cpu`，`set_num_threads(8)`、`set_num_interop_threads(1)`，fp32。
2. 三个臂各自一个新引擎（预算是构造参数）：`max_model_len=160`、`max_num_seqs=4`、
   `kvcache_block_size=32`、`num_kvcache_blocks=16`、`enforce_eager=True`、前缀缓存关；
   唯一变的是 `max_num_batched_tokens`（2048 对 32）。池 16 块 = 512 token 槽，两条 128 token
   的 prompt 各占 4 块，结构性不会触发抢占（`preemptions` 三臂全 0）。
3. 请求：同一组 2 条 128 token 的确定性 prompt（`[[1000 + (i*53 + j) % 20000 for j in range(128)]
   for i in range(2)]`）、`temperature=0.0`、`ignore_eos=True`、`max_tokens=4`。
4. "整段"参照臂用同一引擎跑 2 次 solo（每次 1 个 prefill step + 3 个 decode step = 8 步）；
   分块臂把同样 2 条一次性交给 `generate`（预算 32）；丢弃臂手工调 `scheduler.schedule()` 拿到排好的
   计划后**不做 forward、不做 postprocess**，再改用 `engine.step()` 把剩下的跑完。
5. 计量点：`engine.trace` 每步记 `is_prefill`/`n_seqs`/`n_tokens`；在 `Scheduler.postprocess`
   外面包一层，逐步记每条序列的 `(seq_id, num_cached_tokens, num_scheduled_tokens, num_tokens)`；
   `_requeue_unaccounted` 外面包一层，记调用前后的 `running`/`waiting` 快照。

| 臂 | 预算 | prefill 步 | 每步 n_tokens | decode 步 | 输出与整段相同 | preemptions | 排空后空闲 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 整段（2 次 solo） | 2048 | 2 | 128 / 128 | 3 + 3 | — | 0 | 16 = 16 |
| 分块 | 32 | 8 | 32 ×8 | 3（每步 2 条） | 2/2 | 0 | 16 = 16 |
| 丢弃 step 后修复 | 2048 | 1 | 256 | 3（每步 2 条） | 2/2 | 0 | 16 = 16 |

分块臂的账是逐 token 对齐的，不是"大概分了"。两条 prompt 的 prefill 各 4 段，每段正好
`min(num_tokens - num_cached_tokens, remaining)` = 32（`scheduler.py:96`），实测 `num_cached_tokens`
走 0→32→64→96→128；第 4 段走完 `num_cached_tokens == num_tokens`（`scheduler.py:98`），于是这一步
顺手产出第一个生成 token（`num_tokens` 变 129），这也解释了为什么 `max_tokens=4` 只需要 3 个 decode
step。输出与整段 prefill **2/2 逐 token 相同**——分块 path 的 KV 拼装是对的，不是"能跑但会漂"。

分块是**队首串行**的：`scheduler.py:90-93` 的 `if remaining < num_tokens and scheduled_seqs: break`
只允许 `waiting` 队首被切分，所以 8 个 prefill step 全是 `n_seqs=1`——第一条 prompt 的 4 段走完才轮到
第二条，而不是两条交替各走 32 token。代价是步数：同样 2×128 token，分块用了 8 个 prefill step，
整段只用 2 个；本节不把步数差换算成毫秒（宿主抖动，见 §7.208）。

丢弃臂钉的是正确性而不是性能：手工 `schedule()` 之后两条序列已在 `running` 里、各持 4 块（池
16→8）、`num_scheduled_tokens=128`、`num_cached_tokens=0`，而 forward 从未发生、KV 里什么都没有。
下一次 `schedule()` 开头就调 `_requeue_unaccounted`（`scheduler.py:68`），把两条退回 `waiting`：
实测快照 before `[(7,128),(8,128)]` → after `[(8,0,0,0),(7,0,0,0)]`（`num_scheduled_tokens`、`num_cached_tokens`
都归 0、块表清空），随后同一个 pass 就以完整 128 token 重新准入（`n_tokens=256`），最终
**2/2 输出与整段 prefill 逐 token 相同**，池回满 16/16、`kv_cache_usage` 0.0。
这正是 `scheduler.py:148-152` 注释警告的那个后果（"prompt 一个 token 都没预填却被当 decode 一步步走，
`num_tokens` 会跑到 KV 前面去，毒化之后每一次 `generate()`"）没有发生——修复是真的生效的，不是注释里的
愿望。

**一个可以单独拿走的会计事实：`preemptions` 数不出这类白干。**`_requeue_unaccounted` 刻意不加抢占计数
（`scheduler.py:154-156` 写明"minus the preemption counter, because nothing was preempted"），所以丢弃臂
白扔了一整个 256 token 的前向，`preemptions` 依然停在 **0**——它和正常的干净运行在计数器上完全一样。
读 `scheduler.py:50-58` 那六个字段时，`preemptions` 的含义是"抢占发生了几次"，不是"有多少工作被丢弃"；
要发现丢弃只能看 `n_tokens` 里那次重复的 256，或者看 `num_cached_tokens` 归零后又从头爬。

caveats：

1. 形状小：`max_model_len=160`、prompt 128、池 16 块、预算 32，都远不是门禁的 2048/512/256 块形状；
   这里只说"分块 prefill 的账是对的"，不说它在门禁形状下的步数代价。
2. 分块串行是"只有队首能切"这条规则的直接后果；混合长短请求（短请求能否插到分块之前）本节没测，
   而那条 `break` 的存在理由（`scheduler.py:90-91` 的注释：否则长 prompt 会永远挤在短请求前面）本身
   也没被证伪或证实。
3. 丢弃是用"调了 `schedule` 但不 forward"模拟的；注释里另一个触发点——forward 自己抛异常——
   以及 `generate` 外层那段回滚（`llm_engine.py:184-205`）都没走到。
4. 只覆盖 greedy、4 个 completion token；分块与采样的交互（每段是否重算 logits）不在本节范围。
5. 前缀缓存关着，`hash_blocks` 在分块路径里直接 early-return，所以"每段结束把已完成的块登记进哈希索引"
   这条（`scheduler.py:190`）没被执行过。
6. 三个臂是三个引擎实例，RSS 读数跨臂不可比（每换一个引擎涨约 2383.9 MB，同 §7.209）；
   本节因此不报内存。
### 7.211 中断（abort）和抢占是两条不同的回收路：等待中（0 块）、解码中（5 块）、分块预填一半（4 块）三条入口中断后空闲块分别 +0/+5/+4 并最终排空回满，其余 3/3、4/4、1/1 条输出逐 token 不动；而 `abort_request` 只在 `waiting`/`running` 两个队列里找序列，所以未知 id 与已完成序列是静默 no-op（`finish_reason` 保持 `length` 不被改写成 `abort`），连调两次也不会二次释放

§7.143 把"块从池子里消失"归结为抢占与驱逐两条路，§7.168/§7.209 把抢占那条量穿了。但
`scheduler.py:166-171` 的 `preempt` 不是唯一的 `deallocate` 入口：`scheduler.py:38-48` 的 `abort` 也会
把块还回去，而且它走的是完全不同的语义——不计数、不重排、直接把序列标成 `FINISHED`
（`scheduler.py:47-48`）。这条路以前只有注释和 `llm_engine.py:109-114` 那十行转调，没有数。
本节量它三件事：块有没有漏、别人有没有被扰动、对"不该中断的对象"调它会不会炸。

口径：

1. 本机 32 逻辑核 / 16 物理核，`torch 2.15.0+cpu`，`set_num_threads(8)`、`set_num_interop_threads(1)`，fp32。
2. 每个臂一个新引擎：`max_model_len=160`、`max_num_seqs=4`、`kvcache_block_size=32`、
   `num_kvcache_blocks=24`、`enforce_eager=True`、前缀缓存关、`max_num_batched_tokens=2048`
   （分块臂单独改成 32）。池 24 块 = 768 token 槽；一条 128 token prompt 加 8 个生成 token 占
   `ceil(136/32)=5` 块，4 条共 20 块 < 24，所以对照臂结构性不触发抢占（实测 `preemptions` 全 0）——
   这样"别人没被扰动"才不是抢占掩盖出来的。
3. 请求：同一组 128 token 确定性 prompt（`[[1000 + (i*53 + j) % 20000 for j in range(128)]
   for i in range(5)]`）、`temperature=0.0`、`ignore_eos=True`、`max_tokens=8`。
4. 手工 `llm.step()` 驱动，中断发生在两步之间（`llm.abort_request(seq_id)`），记中断瞬间的
   `status`/`num_cached_tokens`/`num_tokens`/`len(block_table)` 与 `num_free_blocks` 前后值。
5. "没扰动"按**加入顺序**比对输出，不按字典顺序：`state_dict` 风格的字典来自 `postprocess` 的产出顺序，
   和 prompt 顺序无关（§7.210 踩过一次），这里用 `[out.get(seq_id) for seq_id in 加入顺序]`。

| 臂 | 中断对象 | 中断时状态 | 块表 | 空闲块 | 步数 | 其余输出 |
| --- | --- | --- | --- | --- | --- | --- |
| 对照（无中断） | — | — | — | 24 起 24 终 | 8 | 4/4 基准，各 8 token |
| 等待中 | 第 5 条（从未准入） | `WAITING`，未分配 | 0 → 0 | 24 → 24 | 8 | 4/4 与基准逐 token 相同 |
| 解码中 | 第 3 条 | `RUNNING`，cached=129，tokens=130 | 5 → 0 | 4 → 9 | 8 | 3/3 与基准逐 token 相同 |
| 分块预填一半 | 队首那条 | `WAITING`，cached=64 | 4 → 0 | 20 → 24 | 11 | 1/1，8 token |

三条入口的账都是精确的，不是"大概还了"。解码中那条中断前 `num_cached_tokens=129`
（128 token prompt 预填完 + 1 个生成 token 的 KV 已入池）、`num_tokens=130`、块表 5 块、
池只剩 4 块空闲；`abort` 走 `scheduler.py:45-46` 的 `if seq.block_table: deallocate(seq)`，空闲块
4→9 正好 +5，块表归 0。分块臂同理：预算 32 时两条 prompt 是队首串行（§7.210），两步之后
`waiting` 里第一条 cached=64/4 块、第二条 cached=0/0 块、空闲 20；中断队首后空闲 20→24 正好 +4，
`waiting` 2→1，剩下那条照常预填完并产出 8 个 token——中断不只是回收，还把堵在队首后面的那条放了出来。
等待中那条则是 `free` 一动没动（24→24）：它从来没被准入过，`block_table` 为空，
`scheduler.py:45` 的 `if` 直接跳过，`deallocate` 没被调用，这是正确的省事而不是漏账。

"别人不受影响"在等待中臂上是可证的强结论：第 5 条只是躺在 `waiting` 里，池子形状、调度顺序、
批量组成全都没变，所以 4 条幸存者的 8 个 token **4/4 与对照臂逐 token 相同**；解码中臂少了一条
（批量从 4 变 3），fp32 matmul 的分块可能带来数值差，但实测幸存的 3 条 **3/3 仍然逐 token 相同**。
也就是说中断一条请求不会通过"打乱别人的 batch"污染别人的输出——至少在这个形状上不是。

**`abort_request` 的作用域是"两个活队列"，这一点决定了它的健壮性。** `llm_engine.py:109-114`
先在 `waiting` 再在 `running` 里线性找 `seq_id`，找到才转调 `scheduler.abort`，找不到就静默返回。
于是三种"不该中断"的调用都安全，且原因是同一个，不是巧合：

- 未知 id（`abort_request(999999)`）：`waiting`/`running` 计数与六个统计字段一字不动，无异常。
- 已完成的序列：它早已不在两个队列里，`abort_request` 压根没进 `scheduler.abort`，所以
  `finish_reason` **保持 `length`**、空闲块 24→24。反过来说，直接调 `scheduler.abort(finished_seq)`
  会把 `finish_reason` 无条件改写成 `abort`（`scheduler.py:48`）——绕过 `abort_request` 就没有这层保护。
- 对同一条连调两次：第一次 `running` 1→0、空闲 14→19；第二次两个队列都找不到它，空闲**仍是 19**，
  没有二次释放。二次释放的防护来自队列成员资格，而不是 `block_manager` 里的引用计数断言。

另一个可以单独拿走的会计事实：**`abort` 丢的是 KV，不是 token，也不是计数。**中断一条解码中的序列后
`num_cached_tokens` 从 130 归 0（`block_manager.py:182-189` 的 `deallocate` 顺手清零），但
`num_tokens` 仍是 131——序列对象保留着 prompt 与已生成 token，只是 KV 没了；`preemptions`
仍然是 0，因为 `abort` 不碰那个计数器（`scheduler.py:50-58` 那六个字段里没有任何一个会记录
"一条请求被上层掐掉"）。要在监控里发现中断，只能看 `finish_reason == "abort"`，或者看池子空闲块
在一条序列"没跑完"的情况下回升。

caveats：

1. 中断都发生在两个 `step()` 之间。`schedule()` 已经把序列排进 `seqs`、`postprocess` 还没跑的
   那个窗口里中断会怎样（`postprocess` 撞上一个块表已被清空的序列），本节没测；单线程前端下这个
   窗口不存在，多线程 serve 下它是真实竞态，这里不敢替它下结论。
2. 形状小：`max_model_len=160`、池 24 块、`max_num_seqs=4`，远不是门禁的 2048/256 块形状；
   本节只说回收账与不扰动，不说中断在高并发下的调度代价。
3. 只覆盖 greedy、8 个生成 token；采样与中断的交互（已采样的 token 是否被记进 `metrics`）不在范围。
4. 前缀缓存关着，`abort` 里没有任何哈希索引回退动作被执行；开着前缀缓存时块可能被别的序列共享，
   `deallocate` 会走 `ref_count` 那条分支，本节没走。
5. "其余输出不受影响"是在同 prompt 集合、同顺序、同样 greedy 的前提下比出来的；换批量组成后
   fp32 数值差是否出现，本节只能说这个形状没出现，不能说不会出现。
6. 四个臂是四个引擎实例，RSS 读数跨臂不可比（每换一个引擎涨约 2383.9 MB，同 §7.209/§7.210），
   本节不报内存。
### 7.212 `max_num_batched_tokens` 只约束 prefill 一侧：比块大小（32）小的值被 `config.py:70-72` **静默抬到 32**（请求 1/4/8/16/31 实测有效值全是 32，33 仍是 33，所以它是地板不是量化器），而 decode 步的 token 数由 `max_num_seqs` 决定、与预算无关——预算固定 32 时 `max_num_seqs` 16/64/128 的 decode 步分别排 16/64/128 个 token，即 0.5 倍、2 倍、4 倍预算

§7.210 把预算 32 当作"小预算"臂，并据此说分块 prefill 是队首串行。本节顺手量了一下这个预算到底管什么，
结论是它管得比名字窄：**它只约束 prefill pass，而且小到一块装不下时会被悄悄改大**。

口径：

1. 本机 32 逻辑核 / 16 物理核，`torch 2.15.0+cpu`，`set_num_threads(8)`、`set_num_interop_threads(1)`，fp32。
2. 公共形状：`max_model_len=64`、`kvcache_block_size=32`、`enforce_eager=True`、前缀缓存关；
   8 个 token 的确定性 prompt（`[[1000 + (i*37 + j*11) % 20000 for j in range(8)] for i in range(128)]`）、
   `temperature=0.0`、`ignore_eos=True`、`max_tokens=4`（8 token prompt + 4 个生成 = 12 token，一条占 1 块）。
3. 每臂一个新引擎，`trace` 回调逐步记 `(is_prefill, n_seqs, n_tokens)`；"有效预算"直接读
   `engine.config.max_num_batched_tokens`（构造参数之后的值），不是记我们传进去的值。
4. 预算扫描臂：`max_num_seqs=8`、池 16 块、8 条 prompt；对照臂预算 2048（1 个 prefill step + 3 个 decode step）。
   越界臂：预算 32 固定，`max_num_seqs` 取 16/64/128，池取 32/96/160 块，每条 1 块。

| 请求预算 | 有效预算 | 被抬过 | prefill 步 | 单步 prefill token 上限 | decode 单步 token | 输出与对照相同 |
| --- | --- | --- | --- | --- | --- | --- |
| 2048（对照） | 2048 | 否 | 1 | 64 | 8 | 基准 |
| 1 | 32 | 是 | 2 | 32 | 8 | 8/8 |
| 4 | 32 | 是 | 2 | 32 | 8 | 8/8 |
| 8 | 32 | 是 | 2 | 32 | 8 | 8/8 |
| 16 | 32 | 是 | 2 | 32 | 8 | 8/8 |
| 31 | 32 | 是 | 2 | 32 | 8 | 8/8 |
| 32 | 32 | 否 | 2 | 32 | 8 | 8/8 |
| 33 | 33 | 否 | 2 | 32 | 8 | 8/8 |
| 64 | 64 | 否 | 1 | 64 | 8 | 8/8 |

地板是这么写的：`config.py:70-72` 的 `if self.max_num_batched_tokens < self.kvcache_block_size:
self.max_num_batched_tokens = self.kvcache_block_size`，注释给的理由是"一个 prefill 块至少要能填满一个
KV 块"。所以 1/4/8/16/31 五档在引擎里根本不存在——它们全部等于 32，实测有效预算一栏印证；而 33 保持 33，
说明这不是"向上对齐到 32 的整数倍"的量化，只是一条下限。这个改写**不留任何痕迹**：没有 warning，
构造参数不被回写，只有读 `engine.config.max_num_batched_tokens` 才看得见。顺带解释了 §7.210 为什么选 32 当
"小预算"：在 `kvcache_block_size=32` 下 32 就是能设的最小值，再小会被抬回来。

prefill 侧预算是**精确**生效的，不是近似：8 个 token 的 prompt 配 32 token 预算，每步正好 4 条
（4 × 8 = 32），8 条 prompt 用 2 个 prefill step；预算 64 时一步吞吐全部 8 条（`n_tokens=64`）。
逐条累加的账就是 `scheduler.py:81` 的 `remaining = self.max_num_batched_tokens - num_batched_tokens`，
`remaining == 0` 时 `break`（`scheduler.py:82-83`）。九档预算下的输出**全部 8/8 与对照逐 token 相同**，
池子排空回满 16/16、`preemptions` 全 0——预算只改变步数与批形，不改变算术。

decode 侧则完全不看预算。`scheduler.py:110` 的循环条件是 `while self.running and
len(scheduled_seqs) < self.max_num_seqs`，`num_batched_tokens` 在这个分支里一次都没被读。预算固定 32，
把 `max_num_seqs` 抬到 16/64/128，实测 decode 步的 token 数就是 16/64/128：

| 预算 | max_num_seqs | 池 | prefill 步 | decode 每步 token | 相对预算 |
| --- | --- | --- | --- | --- | --- |
| 32 | 16 | 32 | 4 | 16 | 0.5 倍 |
| 32 | 64 | 96 | 16 | 64 | 2 倍 |
| 32 | 128 | 160 | 32 | 128 | 4 倍 |

预算是同一个 32，decode 步却能排到它的 4 倍——因为这一步的批量只受 `max_num_seqs` 限制，而 prefill
那边 4 条/步的节奏没有变（prefill 步数 4/16/32 正好是 prompt 条数除以 4）。所以"给一个小预算就能压住
长批量"是错的：要压 decode 批量得调 `max_num_seqs`；要压单步 prefill 的 token 数才调这个预算，而且下限是
块大小。这条对门禁口径有直接含义：`benchmarks/bench_gate.py:222-230` 传的是
`max_num_batched_tokens=2048`、`max_num_seqs=16`，B=8 形状下 decode 一步 8 个 token，两个闸都没被顶到，
所以门禁测出来的 ITL 与本节这些越界形状无关。

caveats：

1. 形状小：`max_model_len=64`、8 token prompt、池 32-160 块，远不是门禁的 2048/256 块形状；本节只量
   "预算在哪一侧生效"与"抬到多少"，不把 decode 批量的倍数换算成毫秒。
2. 地板值绑定 `kvcache_block_size`（32）。换块大小（16/64）时地板会跟着动，本节没测；也没有验证
   `max_num_batched_tokens` 与 `max_model_len` 之间是否有第二条耦合上限。
3. 越界臂的池刻意取成"一条一块"（`max_num_seqs` 块 + 余量），每条序列占 1 块、`preemptions` 全 0，
   所以这里没有抢占混进来；长序列占多块时 decode 批量与池压力的相互作用不在本节。
4. 只覆盖 greedy、4 个生成 token；采样路径与预算无关（采样在 postprocess 之后按序列做）。
5. 前缀缓存关着，decode 侧没有"共享块免块"的分支要算。
6. 每臂一个新引擎，RSS 读数跨臂不可比（每换一个引擎涨约 2383.9 MB，同 §7.209-§7.211），本节不报内存。
### 7.213 停止条件的账：stop token 是**先写进输出再停**（`scheduler.py:200` 在 `_finish_reason` 之前 append），所以 `generate()` 交回的 `token_ids` 末位就是它；`length` 优先于 `stop`（第 3 个 token 是 stop 时 `max_tokens=3` 报 `length`、`max_tokens=4` 才报 `stop`）；`min_tokens` 不是事后否决而是**采样前的 logits 屏蔽**（`model_runner.py:617-650`），屏蔽 17 后贪心改选 16，轨迹因此整条改道——`min_tokens=4` 配 `max_tokens=12` 时原定的 stop 根本不出现、只能跑到 `length`；长度上限是 `min(max_tokens, max_model_len - prompt)`，60 token prompt 配 `max_model_len=64` 只给 4 个 token

§7.211 记到 `finish_reason` 只有 `stop`/`length`/`abort` 三种取值，但没量它们各自的语义边界。本节把
`_finish_reason`（`scheduler.py:174-185`）的判定顺序、stop token 的归属、`min_tokens` 的实现层次量了一遍，
三处结论都和"读名字能猜到的"不一样。

口径：

1. 本机 32 逻辑核 / 16 物理核，`torch 2.15.0+cpu`、`set_num_threads(8)`、`set_num_interop_threads(1)`，fp32。
2. 形状：`max_model_len=128`（夹逼臂改成 64）、`max_num_seqs=4`、`kvcache_block_size=32`、
   `num_kvcache_blocks=16`、`enforce_eager=True`、前缀缓存关、`max_num_batched_tokens=2048`；
   16 token 的确定性 prompt（夹逼臂用 60 token 的同族 prompt）、`temperature=0.0`（贪心）、`ignore_eos=True`。
3. 参照臂 `max_tokens=12` 拿到 12 个贪心 token：`[198, 220, 17, 15, 17, 18, 12, 15, 19, 12, 16, 15]`，
   里面**没有** `eos`（`llm.scheduler.eos` 那个 id），所以本节走的是 stop-token 分支而不是 eos 分支。
4. 各臂一个新引擎，手工 `llm.step()` 到 `is_finished()`，记每个 `StepOutput.token_id`、`finished`、
   `finish_reason`、序列的 `num_tokens`/`num_completion_tokens`/`finish_reason` 与池子回收。

| 臂 | 参数 | 生成 token | 条数 | finish_reason | 与参照前缀相同 | 被禁 id 出现在输出里 |
| --- | --- | --- | --- | --- | --- | --- |
| 参照 | `max_tokens=12` | 198 220 17 15 17 18 12 15 19 12 16 15 | 12 | `length` | 基准 | — |
| A | 停 17（第 3 个），`max_tokens=12` | 198 220 17 | 3 | `stop` | 是 | 是（17） |
| B | 同上，`max_tokens=3` | 198 220 17 | 3 | `length` | 是 | 是（17） |
| C | 同上，`max_tokens=4` | 198 220 17 | 3 | `stop` | 是 | 是（17） |
| D | `min_tokens=4`，停 17 与 15 | 198 220 16 13 16 13 16 13 16 13 16 13 | 12 | `length` | 否 | 否 |
| E | `min_tokens=4`，停 17，`max_tokens=4` | 198 220 16 13 | 4 | `length` | 否 | 否 |
| G | `min_tokens=4`，停 16，`max_tokens=4` | 198 220 17 15 | 4 | `length` | 是 | 否 |
| I | `min_tokens=12`，停 17，`max_tokens=12` | 198 220 16 13 16 13 16 13 16 13 16 13 | 12 | `length` | 否 | 否 |
| F | 60 token prompt + `max_model_len=64`，`max_tokens=32` | 279 1809 11 537 | 4 | `length` | — | — |

**第一处：stop token 属于输出。** `postprocess` 先把 token 写进序列（`scheduler.py:200` 的
`seq.append_token(token_id)`）再问 `_finish_reason`（`:201`），所以被"停止"的那个 token 已经在
`token_ids` 里了：A 臂 `[198, 220, 17]` 的末位正是触发停止的 17，`num_tokens=19`（16 prompt + 3），
不是 18。这不是内部细节——公共 API 也一样：`generate()` 交回的 `token_ids` 是 `[198, 220, 17]`，
`finish_reason="stop"`，`includes_stop_token=true`。同一个响应里 `text` 只有 2 个字符（`'\n '`）而
`token_ids` 有 3 项，文本与 token 数不必相等（增量 detokenizer 的合成结果），这一点只作观察，本节不解释。

**第二处：`length` 先判。** `_finish_reason` 的第一支是长度（`scheduler.py:176-177`），长度上限
`min(params.max_tokens, self.max_model_len - seq.num_prompt_tokens)`，判的是**append 之后**的
`num_completion_tokens`。于是同一组 token、只改 `max_tokens`：B 臂（`max_tokens=3`）报 `length`，
C 臂（`max_tokens=4`）报 `stop`——第 3 个 token 明明是 stop token，但长度闸先扣下，`finish_reason` 就
写成 `length`。要区分"正好卡在边界"与"真被 stop 拦住"，只能看 `max_tokens` 与 token 数是否相等，不能
只看 `finish_reason`。F 臂是同一支的另一半：`length_limit` 不只由 `max_tokens` 决定，60 token prompt 配
`max_model_len=64` 时上限被压到 4，`max_tokens=32` 也只给 4 个 token，`num_tokens` 停在 64。

**第三处：`min_tokens` 是采样前的屏蔽，不是事后否决。** `_finish_reason` 里那段
`if seq.num_completion_tokens < params.min_tokens: return None`（`scheduler.py:179-180`）看起来只是"先别停"，
但真正生效的机制在采样器：`model_runner.py:617-650` 的 `prepare_bans` 在窗口内把 eos/stop id 收进
`ban_ids`，`sampler.py:134-146` 用 `index_put(-inf)` 把它们的 logits 打成负无穷**然后**才走贪心
`argmax`。所以被禁的 id 不是"抽到了再丢掉"，而是**根本抽不到**，贪心会改选次优——E 臂把参照第 3 个 token
17 禁掉后，输出变成 `198 220 16 13`：17 不见了，位置被 16 顶上，之后整条轨迹跟着改道（参照第 4 个是 15，
E 的第 4 个是 13）。G 臂是这条的反证：改成禁 16，轨迹**逐 token 与参照相同**（`198 220 17 15`），说明屏蔽
是按 id 精确生效的，不是把整行 logits 打乱；17 与 16 正是那一步的头两名，禁一个就落到另一个。

这条改道的后果是"原定的停止条件可能永远不出现"：D 臂同时停 17 与 15、`min_tokens=4`，本意是"第 4 个 token
15 处停"，但前 3 步 17 被禁、轨迹改走 `16 13 16 13…`，15 再没出现过，最后跑到 `max_tokens=12` 报
`length`。I 臂把它推到极端：`min_tokens=12` 与 `max_tokens=12` 相等时，屏蔽窗口覆盖全部 12 步，
`stop` 在结构上不可能发生（实测 12 个 token 里没有任何被禁 id，`finish_reason=length`）。窗口边界也由此
确定：`prepare_bans` 用 `num_completion_tokens + 1 >= min_tokens` 放行（`model_runner.py:630-632`），比
`_finish_reason` 的 `num_completion_tokens < min_tokens`（`:179`）早一格，两处是同一个窗口的两种写法。

caveats：

1. eos 分支（`scheduler.py:183-184`）本节**没走到**：参照臂 12 个 token 里没有 `eos`，所有 stop 都由
   `stop_token_ids` 触发。`ignore_eos=False` 下模型自然收尾的行为没有数。
2. `stop`（字符串停止）走的是另一条路：`llm_engine.py:224-230` 在 detokenizer 发现 stop 字符串时
   `scheduler.abort(seq)` 并把 `finish_reason` 改写成 `stop`——那是 §7.211 的 abort 路径，本节没测。
3. 只覆盖贪心。核采样下屏蔽同样存在（`sampler.py:148-153` 才走缩放、top-k/top-p 与 softmax），但"改选次优"变成
   "重新归一化"，轨迹改变的幅度没法用逐 token 相同来判定。
4. 形状小：16 token prompt、12 个生成 token、池 16 块；`min_tokens` 与长生成（几百 token）的交互、
   以及屏蔽对采样分布的实际影响都没量。
5. F 臂的 token 序列与参照臂不可比（prompt 不同），它只用来量长度上限。
6. 每臂一个新引擎，RSS 跨臂不可比（同 §7.209-§7.212），且各臂 `preemptions` 全 0、池子排空回满 16/16，
   所以抢占没有混进这些数字。
### 7.214 eos 分支和 `stop_token_ids` 是**同一支判定**：同一个 id 走两条入口得到逐 token 相同的结果（1 个 token、`stop`、`num_tokens` 11），唯一开关是 `ignore_eos`（同一个 token 在 `ignore_eos=True` 下只是普通 token，跑满 8 个后报 `length`）；但 eos 在自然生成下几乎不可达——8 个 prompt × 16 token 与 3 个 prompt × 96 token 的贪心扫描 0 命中；另外 `token_ids` 与 `text` 可以完全对不上：特殊 token 作停止时 `token_ids=[151667]` 而 `text` 是空串

§7.213 的 caveat 1 说 eos 分支"没走到"，因为参照臂 12 个 token 里没有 eos。本节把这条补上：先扫自然生成能不能撞到 eos，
再用**注入 eos**（把 `llm.scheduler.eos` 在探针里改成一个模型确实会生成的普通 token）把分支本身走通，最后对照
`stop_token_ids` 入口，确认两者是不是同一支。

口径：

1. 本机 32 逻辑核 / 16 物理核，`torch 2.15.0+cpu`、`set_num_threads(8)`、`set_num_interop_threads(1)`，fp32。
2. 形状：`max_model_len=256`、`max_num_seqs=2`、`kvcache_block_size=32`、`num_kvcache_blocks=32`、
   `enforce_eager=True`、前缀缓存关、`max_num_batched_tokens=2048`；`temperature=0.0` 贪心。
3. 自然生成扫描（`eos_scan.json` / `eos_scan2.json`）：8 个不同类型的 prompt（英文句子、数字序列、
   代码、chat 模板、空行、问答、重复短句）各 16 个贪心 token，再加 3 个 prompt（chat 模板、
   数字序列、重复短句）各 96 个贪心 token，检查输出里有没有 `eos`（词表索引 151645）。
4. 注入方式：新建引擎后把 `llm.scheduler.eos` 赋成参照轨迹的第一个 token（`576`），不改源码、
   不改 `config.eos`。这一条很重要，理由见下面第四条事实。

| 臂 | eos 从哪来 | `ignore_eos` | 生成 token | 条数 | finish_reason | `num_tokens` |
| --- | --- | --- | --- | --- | --- | --- |
| 参照 | 真 eos | True | 576 3974 13876 38835 374 264 3668 304 | 8 | `length` | 18 |
| A | 注入 576 | False | 576 | 1 | `stop` | 11 |
| B | 注入 576 | True | 576 3974 13876 38835 374 264 3668 304 | 8 | `length` | 18 |
| C | 注入 576，`min_tokens=3` | False | 576 3974 13876 38835 374 264 3668 304 | 8 | `length` | 18 |
| D | 真 eos 走 `stop_token_ids=[151645]` | False | 576 3974 13876 38835 374 264 3668 304 | 8 | `length` | 18 |
| E | `stop_token_ids=[576]`（不做注入） | False | 576 | 1 | `stop` | 11 |
| F | 255 token prompt，只够 1 个 token | True | 916 | 1 | `length` | 256 |

**第一条：两条入口是同一支。** A 臂（把 `scheduler.eos` 注入成 576）得到 `[576]`、`stop`、`num_tokens=11`；
E 臂不碰 eos、直接把 576 放进 `stop_token_ids`，得到**逐 token 完全相同**的结果（`same_as_A=true`）。
这不是巧合，两处判定挨着写：`scheduler.py:181-182` 先查 `stop_token_ids`，`:183-184` 再查
`not params.ignore_eos and token_id == self.eos`，同一段代码、同一个 `return "stop"`。

**第二条：`ignore_eos` 是唯一的开关。** B 臂保持注入但把 `ignore_eos=True`，同一个 576 就只是普通 token，
序列跑满 `max_tokens=8` 才报 `length`，`num_tokens=18`。也就是说"是不是 eos"这件事完全由这个布尔值决定，
id 本身没有特殊地位。

**第三条：自然生成下 eos 几乎不可达。** 11 个 prompt、192 个贪心 token 里 `eos` 一次都没出现
（扫描结果落在 `eos_scan.json` 与 `eos_scan2.json` 的 `eos_pos: null`）。这个 0.6B base 模型倾向于
续写而不是收尾——chat 模板那个 prompt 会吐 `<|im_end|>`（151667）也不吐 eos。所以 A/B/C/E 这些臂只能靠注入，
而门禁的 12 个精度用例与 B8 吞吐路径上 eos 分支实际上不走；§7.213 之所以"没走到"，不是构造失误，是这条路径
本来就冷。

**第四条：eos id 在代码里有两份拷贝，注入只改了其中一份。** `scheduler.py:22` 的
`self.eos = config.eos` 是判停用的那份；采样器的屏蔽读的是另一个对象——`model_runner.py:627` 的
`eos, vocab_size = self.config.eos, self.config.vocab_size`。C 臂就是这条的证据：注入 576 之后
`min_tokens=3` 本应在前两步把 576 从 logits 里屏蔽掉，但实测第一个 token 仍然是 576——因为
`prepare_bans`（`model_runner.py:617-650`）盯的还是真正的 151645，它把 576 当普通 token 放行；
停止之所以没发生，靠的是 `scheduler.py:179-180` 那句 `num_completion_tokens < min_tokens` 的事后否决，
于是跑满 8 个报 `length`。换句话说 §7.213 写的"两层实现"（采样前屏蔽 + 判停时否决）在这条臂里各自独立地
工作了一次，而且指向了不同的 id。

**第五条：`token_ids` 与 `text` 可以完全对不上。** chat prompt 配 `stop_token_ids=[151667]`
（`<|im_end|>`，一个 special token）时，公共 API 交回 `token_ids=[151667]`、`finish_reason="stop"`，
而 `text` 是**空串**——增量 detokenizer 默认 `skip_special_tokens=True`（`detokenizer.py:30`、`:72`），
特殊 token 不进文本。同一节 §7.213 里普通 token 作停止时 `text` 是它的字面（`'\n '`）。所以"文本里看不见
停止 token"不代表它不在 `token_ids` 里，反过来也成立。

F 臂是上下边界那一条的复核：255 token 的 prompt 配 `max_model_len=256`，`length_limit` 被压到 1，
`max_tokens=8` 也只生成 1 个 token、`num_tokens` 正好停在 256（`scheduler.py:176-177`）。

caveats：

1. 注入 eos 是探针级实验，改的是 `scheduler.eos` 这个属性，不是模型行为；真实 eos 的平台期（模型自发收尾）
   本节只给"11 个 prompt 没撞到"这个上界，不能说它永不发生——换 instruct 版模型或换 chat 模板就会变。
2. `temperature` 分支本节顺带试了 1e-5 与 1.1e-5 两档，token 与贪心相同，但相同 token 不能反推"走了哪条
   分支"（`sampler.py:144-146` 的 `greedy = temperatures <= 1e-5` 只是代码事实），所以本节不下结论。
3. 注入时只改了 `scheduler.eos`、没改 `config.eos`，这个不对称是**故意**的（它暴露了第四条事实），
   但它也让 C 臂不能当作"min_tokens 对 eos 生效"的证据；要看那条得同时改两处，本节没做。
4. 只覆盖贪心；核采样下 eos 是否被抽出、`skip_special_tokens` 与停止字符串的交互都没量。
5. 形状小：prompt 10 token、8 个生成 token、池 32 块；`preemptions` 全 0、池子排空回满，抢占没有混进来。
6. 每臂一个新引擎，RSS 跨臂不可比（每换一个引擎涨约 2383.9 MB，同 §7.209-§7.213），本节不报内存。
### 7.215 前缀缓存开着才有共享：关掉时哈希索引恒空、两个同 prompt 请求各拿一套块；开着时第二个请求只付一个新块、共享块 ref=2；但"最后一个块永远不共享"，而且共享能让一个本来装不下的请求进队——12 块池子里 7 块长的请求已经吃掉 5 块空闲，关缓存时第二个请求只能排队等前一个结束

§7.197 与 §7.200 讲过 preempt/evict 是唯一泄漏路径，但都只在前缀缓存关掉的形状下测的。本节把 `enable_prefix_caching`
两档摆在一起，看共享到底改变了什么账。

口径：

1. 本机 32 逻辑核 / 16 物理核，`torch 2.15.0+cpu`、`set_num_threads(8)`、`set_num_interop_threads(1)`，fp32。
2. 形状：`max_model_len=320`（池子那组 256）、`max_num_seqs=4`、`kvcache_block_size=32`、
   `num_kvcache_blocks=32`（池子那组 12）、`max_num_batched_tokens=2048`、`enforce_eager=True`、`temperature=0.0` 贪心。
3. 用 `add_request` + 手推 `step()` 在请求**还活着**的时候读 `scheduler.block_manager`，`generate()` 返回时块已经还完了，
   只能看到"全部空闲"，那不算数。
4. prompt 是 40 token（2 块）的重复英文句；池子那组用 224 个 token id 的合成 prompt（7 块）。

| 臂 | 缓存 | 场景 | s1 block_table | s2 block_table | 共享块 ref | 空闲块 | 哈希条数 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A | 关 | 两个同 prompt 同时活 | [0, 1] | [2, 3] | 全 1 | 28 | 0 |
| B | 开 | 同上 | [0, 1] | [0, 2] | 0 号 2 | 29 | 1 |
| C | 开 | 前一个已结束再发同 prompt | [0, 3] | — | 0 号 1 | 30 | 1 |
| D | 开 | 共享首块、尾巴不同（46 token） | [0, 4] | — | 0 号 1 | 30 | 1 |
| E | 开 | 12 块池 / 224 token（7 块） | [0..6] | [0..5, 7] | 0-5 号 2 | 5 → 4 | 7 |
| E' | 关 | 同上 | [0..6] | 空（先被拒，s1 结束后才进来） | 全 1 | 5 → 12 | 0 |

**第一条：关缓存时哈希索引是死的。** A 臂两个 40 token 的同 prompt 请求拿到完全不相交的块表 `[0,1]` 与 `[2,3]`，
每条 ref 都是 1，`hash_to_block_id` 始终是 0 条（`block_manager.py:207-210` 的 `hash_blocks` 在
`enable_prefix_caching=False` 时直接 return）。跑完也还是 0 条——它不是"用了但没命中"，是根本没建过索引。

**第二条：开着时共享是**同一批块**、ref 加一。** B 臂里 s2 的块表是 `[0, 2]`：0 号块与 s1 共用、ref 从 1 变 2，
只有第二块是新分配的，所以空闲块只掉 1 个（30 → 29）。C 臂更彻底：s1 结束之后块回到空闲表但**KV 不擦**
（`_deallocate_block` 只做 `_handoff_hash` + 归还 id），下一个同 prompt 请求直接拿回 0 号块（`[0, 3]`）、
`processed` 一步就跳到 40 个 token（32 个缓存 + 8 个新算），ref 记 1。

**第三条：最后一个块永远不共享。** 40 token 的 prompt 有 2 块，但索引里只有 1 条（0 号块，哈希
7680134629294998021），因为 `can_allocate`（`block_manager.py:143-166`）的循环只走到 `num_blocks - 1`：
最后一块可能只填了一半，它的 KV 不能代表整块。C/D 两臂的 `processed` 都是 40，也说明缓存的只是首块那 32 个 token。

**第四条：共享会让"装不下"变成"装得下"。** E 臂是最能说明问题的形状：12 块池、224 token 的 prompt 占 7 块，
第一个请求之后只剩 5 块。开缓存时第二个请求共享 6 块、只要 1 个新块（7 号），于是 refs 变成 `0-5 号 = 2`、
7 号 = 1，空闲块 5 → 4，两个请求同时在跑。关缓存的对照组（E'）同一个 step 里第二个请求拿不到块：
`can_allocate` 返回 -1（要 7 块、只有 5 块），它留在 `waiting`、`block_table` 是空的，直到第一个请求结束、
12 块全部归还才被放进来。也就是说前缀缓存不是"省内存的优化"，它改变的是**准入判定**。

**第五条：索引的生命周期跟着块走，不跟着请求走。** 两档跑完后对比：开缓存那组所有人结束后 `free=12`、
`n_hashes` 仍是 7（块空闲但哈希条目和 KV 都留着，供后来者命中）；关缓存那组 `n_hashes=0`。
这也是 `_handoff_hash` / `_retract_hash` 存在的理由：条目只记一个 owner，而 owner 可能先被回收，
判定"这个前缀还在不在"要看去重后的 live 孪生块——§7.211 的 abort 只还块不擦 KV，在这里就表现为
被 abort 的请求留下的前缀仍可被下一个请求命中。

caveats：

1. 这里读的是内部状态（`block_manager.blocks[*].ref_count`、`hash_to_block_id`），不是公共 API；公共 API 只看得到
   `finish_reason` 与 token；同一个 40 token prompt 在开/关两档下输出逐 token 相同
   （8 个 token：`576 3974 13876 38835 34208 916 279 15678`，`finish_reason` 都是 `length`），所以"共享与否"只能从内部账看出来。
2. `num_cached_tokens` 这个字段是**两用**的：`block_manager.py:160` 用它记"有多少 token 是命中前缀"，
   `scheduler.py:192` 又拿它做 prefill 进度（每次 `+= num_scheduled_tokens`）。本节所有 `processed` 都是后者的含义，
   读它的时候要分清是哪一次写进来的。
3. 只测了"完全相同的 prompt"与"共享首块"两种前缀关系；中间块相同、尾部不同、以及块对齐到一半的情况没量。
4. 池子那组用合成 token id（1000..1223），不保证是合法词表里的常见 token，只用来压块数；`preemptions` 全 0。
5. 每臂一个新引擎，RSS 跨臂不可比（每换一个引擎涨约 2383.9 MB，同 §7.209-§7.214），本节不报内存。
6. 共享块的内容正确性只由"输出逐 token 相同"间接支撑，没有逐块比对 KV 张量。
### 7.216 哈希索引只有**一个 owner**：同一步进队的两个同 prompt 请求各占一套块、后登记的那个拿走索引（0 与 2 号块同哈希、索引指向 2）；owner 被 abort 时条目**当场移交给还活着的孪生块**（→ 0），第三个请求因此能共享 0 号块（ref=2、只付一个新块）；而条目若落在空闲块上，同样的前缀就一分钱折扣都没有——1 块空闲、2 块长的请求，条目指向空闲块判 -1（拒绝），指向活块判 1（进得去）

§7.215 说共享块 ref 加一、缓存块结束后仍可命中，但没碰"索引条目只有一个 owner"这件事。`_handoff_hash`
（`block_manager.py:77-99`）和 `_retract_hash`（`:100-108`）就是为它写的，本节把它们的触发条件量出来。

口径：

1. 本机 32 逻辑核 / 16 物理核，`torch 2.15.0+cpu`、`set_num_threads(8)`、`set_num_interop_threads(1)`，fp32。
2. 形状：`max_model_len=320`、`max_num_seqs=4`、`kvcache_block_size=32`、`num_kvcache_blocks=32`、
   `max_num_batched_tokens=2048`、`enforce_eager=True`、`enable_prefix_caching=True`、`temperature=0.0` 贪心。
3. prompt 40 token（2 块），`max_tokens=6`；用 `add_request` + 手推 `step()` 在请求活着时读块表。
4. 两个同 prompt 请求在**同一个 `schedule()` 里**进队（一次 `add_request` 之后不 step，再 `add_request`），
   这样两边分配块时都还没有任何哈希，走不到 `can_allocate` 的共享分支。

| 时点 | 空闲块 | 索引指向 | 有哈希的块 | refs |
| --- | --- | --- | --- | --- |
| A 两个请求都活着 | 28 | 2 号 | 0、2（同哈希） | 0/1/2/3 全 1 |
| B abort 掉 owner（s2） | 30 | **0 号** | 0、2 | 0:1, 1:1 |
| C 第三个同 prompt 进队 | 29 | 0 号 | 0、2 | **0:2**, 1:1, 4:1 |
| D 全部结束 | 32 | 0 号 | 0、2 | 空 |

**第一条：同一步进队不让共享，但两份块都登记同一个哈希。** A 臂里 s1 拿 `[0, 1]`、s2 拿 `[2, 3]`，
ref 全是 1，可 0 号与 2 号块的 `hash` 都是 7680134629294998021——`hash_blocks` 按 seq 逐个登记，
后跑的那个把 `hash_to_block_id[h]` 覆盖成自己的块号，所以**索引只能指向一个 owner**（这里是 2 号，s2）。

**第二条：owner 死掉时条目移交给活着的孪生块。** B 臂 abort s2，`deallocate` 把 2、3 号块还回空闲表
（28 → 30），`_deallocate_block` 先调 `_handoff_hash`：2 号块是条目 owner，而 0 号块哈希相同且 `ref_count > 0`，
于是索引改指 0 号。注意 2 号块的 `hash` 与它的 KV 都没被擦（`hash_of_block` 里 2 号还在），
只有索引换了个 owner——这正是 `_deallocate_block` 注释里那段推理：块进空闲表后 `can_allocate` 仍会读到它的 id、
匹配 token ids、数一个缓存块，却因为"owner 不在 `used_block_ids` 里"不给折扣。

**第三条：移交的直接收益是第三个请求能共享。** C 臂再发一个同 prompt，块表是 `[0, 4]`：0 号块与幸存者共用、
ref 从 1 变 2，只新分配 4 号块一个（空闲 30 → 29），`processed` 一步就到 40（32 缓存 + 8 新算）。
如果索引还指着已被 abort 的 2 号块，`can_allocate` 就不会给这一块的折扣（见第四条）。

**第四条：折扣的有无完全取决于 owner 是死是活。** E 臂把空闲表压到只剩 1 块，拿一个 2 块长的 prompt 问
`can_allocate`：条目指向空闲的 0 号块时返回 -1（需要 2 块、只有 1 块 → 拒绝）；把同一个 0 号块标成 live
（放进 `used_block_ids`）后返回 1（共享 1 块、只要 1 个新块 → 进得去）。同一个前缀、同一个空闲表，
差别只在 `block_manager.py:158-159` 那句 `if block_id in self.used_block_ids: num_new_blocks -= 1`。
E 臂是**故意构造**的（手动改 `used_block_ids`），不是自然调度路径，只用来单独称这一句代码的权重。

**第五条：索引活到最后一个块被回收，不跟请求走。** D 臂所有请求结束后空闲 32、`used` 空，
索引仍是 1 条、指向 0 号块，0 号与 2 号块的哈希都还在（2 号是已回收的旧 owner，条目已不在它身上）。
`_retract_hash` 只在块被真正回收（`_allocate_block` 从空闲表取走）时才删条目，或者在有活孪生时再移交。

caveats：

1. E 臂手动动过 `used_block_ids` 与 `free_block_ids`，只用来说明折扣的判据；A–D 四臂是真实调度路径。
2. 只测了"首块相同、其余不同"这一种孪生关系；多块前缀、部分块相同、以及三个以上孪生的移交顺序没量。
3. `hash_to_block_id` 是内部字典，公共 API 看不到；A/B/C 三臂的可见输出相同（`finish_reason` 都是 `length`）。
4. 前缀缓存关掉时本节所有机制都不存在（`hash_blocks` 直接 return、索引恒空），见 §7.215。
5. 每臂一个新引擎，RSS 跨臂不可比（每换一个引擎涨约 2383.9 MB），本节不报内存；`preemptions` 全 0。
6. abort 用的是 `abort_request(seq_id)`，走 `scheduler.abort`（§7.211 的路径），不是外部超时。
### 7.217 前缀哈希条目活到"块被**真正回收**"那一步为止：40 token 的 prompt 结束后条目还留在索引里（空闲表里 0 号块仍是 owner），池子 churn 到第 4 个 96 token 请求把 0 号块取走时条目才消失，紧接着同一个 prompt 要重新付两块；回收**非 owner** 的孪生块不碰索引（活着的共享前缀照旧命中）；合成臂把 `_retract_hash` 的三条分支摆开——有活孪生则移交、没有则删除、孪生自己也是空闲（ref 0）则删除

§7.216 讲的是 owner 被 abort（`_deallocate_block` 的 `_handoff_hash`）；本节讲另一条路：块回到空闲表之后被 `_allocate_block` **取走重用**，
`_retract_hash`（`block_manager.py:100-108`）在这时才真正处理条目。两者的区别很实际：abort 只还块、KV 不擦、条目留着；
回收会覆盖 KV，条目必须停在这块上。

口径：

1. 本机 32 逻辑核 / 16 物理核，`torch 2.15.0+cpu`、`set_num_threads(8)`、`set_num_interop_threads(1)`，fp32。
2. 形状：`max_model_len=256`、`max_num_seqs=4`、`kvcache_block_size=32`、`num_kvcache_blocks=10`、
   `max_num_batched_tokens=2048`、`enforce_eager=True`、`enable_prefix_caching=True`、`temperature=0.0` 贪心。
3. prompt 40 token（2 块，重复英文句）；churn 用 96 token 的合成 prompt（3 块）与 64 token 的（2 块），
   每个请求 `add_request` 后只推**一个** `step()`（prefill 完成、还没解码）就 `abort_request(seq.seq_id)`，
   这样每轮只占一次分配、块按确定顺序轮换，不需要等解码。
4. 只读内部状态（`block_manager.blocks[*].hash`、`hash_to_block_id`、`free_block_ids`、`ref_count`），
   在请求活着时读；`generate()` 返回时块已全还，看不到这些。

| 时点 | 空闲块 | 空闲表头 | 哈希条数 | 索引里的首块哈希 | 0 号块的 hash |
| --- | --- | --- | --- | --- | --- |
| A 40 token 请求跑完 | 10 | 2,3,4,5,6,7 | 1 | → 0 号 | 7680134629294998021 |
| B1 第 1 个 96 token（2,3,4） | 7 | 5,6,7,8,9,1,0 | 4 | → 0 号 | 同上 |
| B2 第 2 个 96 token（5,6,7） | 7 | 8,9,1,0,4,3,2 | 7 | → 0 号 | 同上 |
| B3 第 3 个 96 token（8,9,1） | 7 | 0,4,3,2,7,6,5 | 10 | → 0 号 | 同上 |
| B4 第 4 个 96 token（**0**,4,3） | 7 | 2,7,6,5,1,9,8 | 10 | **删除** | 3732952564346722491 |
| C churn 后再发同 prompt | 8 | 6,5,1,9,8,3 | 9 | → 2 号（新家） | 3732952564346722491 |
| D 只 churn 无关块后再发同 prompt | 8 | 5,6,7,8,9,1 | 3 | → 0 号 | 7680134629294998021 |

**第一条：请求结束不等于条目消失。** A 臂跑完 40 token 请求，`free=10`、`used` 空，索引里仍有 1 条
7680134629294998021 → 0 号块，0 号块的 `hash` 与 `token_ids` 都还在；1 号块没有哈希——它只装了 8 个 token，
是"最后一个块永远不共享"（§7.215）的另一面：2 块长的 prompt 只登记首块。空闲表头是 `2,3,4,5,6,7`，
0 号在表尾——`deallocate` 按 `reversed(block_table)` 归还，所以 0 号排在 1 号后面。这就是"块在空闲表里但 KV 还在"，
下一个同 prompt 请求可以命中（§7.215 的 C 臂）。

**第二条：条目只在块被取走重用时才消失。** B 臂连续 4 个 96 token 请求，每个占 3 块、用完就 abort 还回去，
空闲表按"先进先出 + 反向追加"轮换：第 1 轮拿 2,3,4，归还后 0 号仍在队尾；第 3 轮拿 8,9,1（顺手给 1 号块
登记了它自己的哈希 8712410201812546274）；第 4 轮队头终于轮到 0 号，拿的是 `[0,4,3]`。就在这次 `_allocate_block` 里，
0 号块被 `popleft` 出来，`_retract_hash` 发现条目 owner 正是自己、又没有活孪生，于是把 7680134629294998021 从索引里删掉；
随后 `block.reset()` 把 hash 清成 -1，`hash_blocks` 再按新内容登记 3732952564346722491。同一轮里 4 号与 3 号也各自
换掉了旧哈希（旧条目 17715691252449249529 → 4、8742183952715018507 → 3 都消失），所以"3 次回收 = 3 条删除"，条数没变。

**第三条：缓存变冷的代价是下一轮多付一块。** C 臂在第 4 轮 churn 之后再发同一个 40 token prompt，块表是 `[2,7]`——
两块都是**新分配**的（空闲 10 → 8），没有任何共享，`ref` 都是 1；也就是说前缀缓存对这次请求只省了 0 块，
而 §7.215 的 C 臂（块没被回收）同样形状能省 1 块。它的 prefill 之后 `hash_blocks` 又把同一个前缀登记到 2 号块上
（索引重新出现 7680134629294998021 → 2），所以"同一条哈希换了家"不是说前缀没了，而是 KV 被覆盖过、只能重算。

**第四条：回收非 owner 的孪生块不动索引。** E 臂：两个同 prompt 请求同时活（块表 `[0,1]` 与 `[2,3]`，索引归 2 号），
abort 掉前者——0 号块被还回空闲表但 `hash` 仍是 7680134629294998021（`_handoff_hash` 看索引已在 2 号，什么都不做）。
接着把池子压到只剩 1,0 两块空闲（两个 96 token 请求各占 4,5,6 与 7,8,9 后 abort），再发一个 64 token 请求拿 `[1,0]`：
0 号块被回收，`_retract_hash` 先试移交（索引指向 2 号而不是自己 → 返回 False），再试删除（同样不是自己 → 不删），
最后 0 号块的 hash 被换成 11806723074695305884，索引里 7680134629294998021 仍指向 2 号。活着的共享前缀因此不受
"另一份拷贝被 churn 掉"的影响；反过来也说明孪生块之间**没有前缀级的引用计数**，只有块级 `ref_count`。

**第五条：合成臂把三条分支单独称一遍。** 直接用 `BlockManager(6, 32, True)`，把 0 号块写成"装有 32 个 token、
hash 已登记、自己在索引里、ref 0、排在空闲表头"，再手动摆孪生块：

| 臂 | 孪生块 2 号的状态 | `_allocate_block()` 返回 | 索引 | 0 号块 |
| --- | --- | --- | --- | --- |
| F1 | live（ref 1，在 used 里） | 0 | 改指 2 号（条数不变） | reset：ref 1、hash -1 |
| F2 | 无 | 0 | **删除**（条数 1 → 0） | reset |
| F3 | 空闲（ref 0） | 0 | **删除**（条数 1 → 0） | reset |
| F4 | live，但索引本来就指向 2 号 | 0 | 不动（仍 → 2 号） | reset |

F1 与 F2 的差别就是 `_handoff_hash` 那句 `other.ref_count > 0`：移交只交给**活**的孪生，F3 里孪生自己也在空闲表上，
条目照删。F3 会留下一个"孤儿"——2 号块的 `hash` 与 `token_ids` 还在，但索引里没有它，`can_allocate` 只走索引，
所以这个孤儿永远不会被命中，等它自己被回收时 `_retract_hash` 也找不到条目可删（无害）。F4 是 E 臂的合成版。

caveats：

1. 本节全部结论来自内部状态，没有比对可见输出；同形状下开/关缓存的输出逐 token 相同已在 §7.215 量过
   （8 个 token：576 3974 13876 38835 34208 916 279 15678），这里不重复。
2. churn 的顺序依赖空闲表的实现细节（`popleft` 取头、`deallocate` 反向追加），换 `block_size`、换池子大小、
   或者中间夹解码步都会变；"第 4 个请求才轮到 0 号"只是这个 10 块池子的数，不是普遍常数。
3. 合成臂手动改过 `blocks[*]`、`free_block_ids`、`used_block_ids`，只用来单独称 `_retract_hash` 的分支；
   A–E 五臂是真实调度路径。
4. 96/64 token 的 prompt 用合成 token id（1000.. 与 2000.. 区间），不保证是常见 token，只用来压块数；
   所有臂 `preemptions` 全 0，抢占没混进来。
5. 只测"首块相同"这一种前缀关系；多块前缀被部分回收、三个以上孪生、以及块边界不对齐的情况都没量。
6. 每臂一个新引擎，RSS 跨臂不可比（每换一个引擎涨约 2383.9 MB，同 §7.209-§7.216），本节不报内存。
### 7.218 抢占撞上共享块：10 块池子里 4 个同 prompt 请求跑 284 步、触发 10 次抢占；第 91 步一口气抢掉两个各持 3 个共享块（ref=3）的牺牲者，`preemptions` 从 3 跳到 5 而空闲块**一点没涨**（0 → 0）——共享块只减引用不还池，还回来的两块立刻被幸存者吃掉；代价的另一面是重预填几乎免费：被抢占的请求重新进队时 `[0,1,6]` 共享到 64 个 token，只重算 1 个 token

§7.216/§7.217 讲的是所有者与回收，§7.29/§7.86/§7.143 讲抢占/驱逐的泄漏路径，但都没让**抢占**和**前缀缓存**在同一次运行里碰面。
本节让 4 个完全相同的 40 token 请求去挤一个 10 块池子，看抢占的"回收量"在共享块面前还成不成立。

口径：

1. 本机 32 逻辑核 / 16 物理核，`torch 2.15.0+cpu`、`set_num_threads(8)`、`set_num_interop_threads(1)`，fp32。
2. 形状：`max_model_len=256`、`max_num_seqs=4`、`kvcache_block_size=32`、`num_kvcache_blocks=10`、
   `max_num_batched_tokens=2048`、`enforce_eager=True`、`enable_prefix_caching=True`、`temperature=0.0` 贪心、
   `max_tokens=200`、`ignore_eos=True`；4 个 prompt 完全相同（40 token，2 块）。
3. 4 个请求在**同一个 step 之前**全部 `add_request`，所以首轮准入时索引还空（§7.216 第一条），四套块互不相交；
   共享是后来 `hash_blocks` 登记出来的。
4. 每步读 `scheduler.stats()` 与 `block_manager` 的内部状态，只在 `preemptions` 增加的那一步记前后快照。

| 步 | preemptions | 牺牲者（抢占前块表） | 空闲块 前→后 | 抢占后 refs |
| --- | --- | --- | --- | --- |
| 25 | 0 → 1 | 4 号 `[6,7]`（全私有） | 2 → 1 | 0/1/2/3/4/5/7/8/9 全 1 |
| 58 | 1 → 3 | 3 号 `[4,5,7]`、4 号 `[0,1,6]`（0、1 共享 ref 2） | 0 → 2 | 0、1 掉回 1 |
| 91 | 3 → 5 | 3 号 `[0,1,8,5]`、4 号 `[0,1,8,4]`（0、1、8 共享 ref 3） | **0 → 0** | 0、1、8 掉回 1 |
| 123 | 5 → 6 | 2 号 `[2,3,9,7,5]`（全私有） | 0 → 4 | 只剩 0/1/4/5/6/8 |
| 156 | 6 → 8 | 3 号、4 号（0、1、8、6 共享 ref 4） | 1 → 1 | 0、1、6、8 掉回 2 |
| 189 | 8 → 10 | 2 号、3 号（0、1、8、6、4 共享 ref 3） | 0 → 2 | 0、1、4、6、8 掉回 1 |

**第一条：抢占的回收量按"私有块"算，不按块表长度算。** 第 91 步是最清楚的一格：两个牺牲者各持 4 块
（3 个共享 + 1 个私有），`preempt` 走 `deallocate`（`block_manager.py:182-189`），共享块只把 `ref_count`
从 3 减到 1、块继续留在 `used_block_ids` 里，只有私有块 5、4 真正回到空闲表——然后两个幸存者立刻各要一个新块，
正好把它们拿走。结果就是 `preemptions` 从 3 加到 5、`kv_cache_usage` 记的空闲块还是 0：**抢占次数与回收量脱钩**。
对照第 123 步（牺牲者 5 块全私有）同一件事一次拿回 4 块空闲，第 25 步拿回 2 块却又被三个并发的 `may_append` 吃掉 3 块，
净剩 1。

**第二条：共享块不会成为"被抢占的代价"。** 第 58 步 4 号被抢时它和 1 号共有 0、1 两块；抢占后 refs 从 `0:2` 变 `0:1`，
两块仍归 1 号使用，KV 与索引条目都没动（`_deallocate_block` 里的 `_handoff_hash` 只在 owner 离开时才改指针）。
第 156、189 步同理：共享块 0/1/8/6/4 的 ref 一路从 4 掉到 1，块本身始终留在池子里。也就是说**共享的块被抢占"豁免"了**，
真正被抢占惩罚的是那些只服务一个请求的私有块。

**第三条：代价的另一面是重预填几乎免费。** 第 25 步被抢的 4 号在第 26 步重新进队，块表拿到 `[0, 1, 6]`：
0、1 与 1 号共享（refs `0:2`、`1:2`），`can_allocate` 命中 2 个整块 = 64 个 token，于是 65 token 的 re-prefill
只**重算 1 个 token**（`num_tokens=66`，`processed` 一步从 0 到 65）。这正是 §7.215 的"共享改变准入"在抢占路径上的样子：
牺牲者丢掉的 KV 有一份还活在别人的块里。

**第四条：关掉前缀缓存的对照组没有这份便宜。** 同一形状下把 `enable_prefix_caching=False`：400 步只抢了 5 次、
到最后仍有 1 个请求在跑（`free=5`、`running=1`、`waiting=0`），被抢的请求只能等空闲块凑够 `ceil(num_tokens/32)` 块
才重新进队，而且 re-prefill 要把 65 个 token **全部重算**——`hash_to_block_id` 恒空，没有任何一份 KV 可以借。
两组的 `preemptions` 不能直接比（步数上限不同、完成度不同），但"re-prefill 要算多少 token"是结构性的差别：
一组是 1 个 token，一组是全部。

**第五条：抢占没有泄漏，跑完池子仍然干净。** A 组 284 步跑完 4 个请求，`preemptions=10`、`waiting=0`、`running=0`、
`free=10`、`kv_cache_usage=0.0`，索引留 7 条（0、2、4、5、6、9 号块各自的前缀，其中 2、4、9 号块与 6、7 号块共享哈希），
和 §7.215/§7.216 的"请求结束只还块不擦 KV"一致。10 次抢占没有把块丢掉，也没有把索引搞乱。

caveats：

1. 4 个 prompt 完全相同是**故意**的极端形状，它把"共享"放大到了每个牺牲者身上；真实负载里共享率低，第一节的
   "回收量与块表长度脱钩"会弱化，但机制不变。
2. B 组（关缓存）与 A 组步数上限不同（400 vs 284），完成度差异不能单独归因于前缀缓存；本节只把"re-prefill 重算多少 token"
   当作可比的量，其余只作观察。
3. 抢占次数包含同一步内连抢两个的情形（第 58、91、156、189 步各 +2），所以"10 次抢占"是 10 个 `preempt` 调用、
   不是 10 个被抢的请求-步。
4. 只测贪心、只测 `max_num_seqs=4`；`temperature>0`、更深的块表（6 块以上）、以及 `max_num_batched_tokens` 触发的
   分块预填与抢占叠加都没量。
5. 内部状态（`ref_count`、`used_block_ids`、`hash_to_block_id`）是读出来的，可见输出没比对；同 prompt 的输出一致性见 §7.215。
6. 每臂一个新引擎，RSS 跨臂不可比（每换一个引擎涨约 2383.9 MB，同 §7.209-§7.217），本节不报内存。
### 7.219 `kvcache_block_size=1` 是最苛刻的边界：块表长度恒等于 `num_tokens - 1`，每生成一个 token 就新开一块（20 token prompt + 12 token 生成 = 31 块、占掉 80 块池子的四成），`hash_blocks` 每步都登记一条（31 条）；共享退化成"每个 token 一块"的整段前缀（20 块共享 19 块、ref 全 2），最后一 token 那块照旧不共享；关缓存时块表长得一模一样、索引恒空

`_needs_new_block`（`block_manager.py:191-199`）的注释点名了 `block_size == 1`：用 `len(seq) % block_size == 1` 判"要不要新块"在 1 上永远不成立，
块表会停在 prompt 长度，前缀缓存开着时 `hash_blocks` 会 IndexError、关着时静默覆写 KV。本节把这条边界真跑一遍，看它现在对不对、代价多大。

口径：

1. 本机 32 逻辑核 / 16 物理核，`torch 2.15.0+cpu`、`set_num_threads(8)`、`set_num_interop_threads(1)`，fp32。
2. 形状：`kvcache_block_size=1`、`max_model_len=64`、`num_kvcache_blocks=80`、`max_num_seqs=4`、
   `max_num_batched_tokens=2048`、`enforce_eager=True`、`temperature=0.0` 贪心；prompt 20 token（重复英文句）。
3. 每步读 `block_manager`（`block_table` 长度、`num_free_blocks`、`hash_to_block_id` 条数）。
4. 对照组 D 用同 prompt 但 `kvcache_block_size=32`（池 10 块）。

| 时点 | `num_tokens` | 块表长度 | 空闲块 | 哈希条数 |
| --- | ---: | ---: | ---: | ---: |
| A step 0（prefill + 1 token） | 21 | 20 | 60 | 20 |
| A step 5 | 26 | 25 | 55 | 25 |
| A step 10 | 31 | 30 | 50 | 30 |
| A 结束（12 token 生成完） | 32 | 31 | 80 | 31 |
| B 第二个同 prompt 请求进队后 | 各 21 | 20 / 20 | 59 | 20 |
| C（关缓存）step 5 | 25 | 24 | 56 | 0 |
| D（块 32）step 0 | 21 | 1 | 9 | 0 |

**第一条：块表不再"冻结"，每 token 一块。** A 组每一步 `块表长度 = num_tokens - 1`：20 token prompt 一进来就占 20 块，
之后每生成一个 token 在下一步的 `may_append` 里多开一块。`len(seq) % 1 == 1` 这个写法在 1 上确实永远为假，
而 `_needs_new_block` 用的是 `len(block_table) < (len(seq) - 1) // block_size + 1`，等价于"索引 `len-1` 是否已开块"，
所以 1 上照样每步涨一块——注释里担心的两种坏结局（`hash_blocks` IndexError、静默覆写）在 A/C 两组都没出现。

**第二条：`hash_blocks` 每步登记一条，索引随 token 数线性长。** A 组跑完 `n_hashes=31`，正好等于最终块数；
每一步的条数都等于当步块表长度（20 → 31）。原因还是 `hash_blocks` 的 `start = num_cached_tokens // block_size`、
`end = (num_cached_tokens + num_scheduled_tokens) // block_size`（`block_manager.py:207-217`）——`block_size=1` 时
每个 token 都落在自己的块边界上，于是每个新 token 都算"新完成了一块"。

**第三条：1 块/token 的池子几乎不装东西。** A 组 32 个 token 吃掉 31 块，80 块的池子（= 80 个 token 槽）被一个请求占掉
39%；同样 32 个 token 在块 32 下只要 1 块（D 组 `块表长度=1`、池 10 块只掉 1 块）。`num_kvcache_blocks=80` 与
`max_model_len=64` 的搭配也说明这个形状的容量是按"块数 ≥ 序列 token 数"算的，不是按字节。

**第四条："最后一个块不共享"在 1 上变成"最后一个 token 不共享"。** B 组先让一个请求 prefill 完（20 块），
再发一个完全相同的 prompt：`can_allocate` 的循环走 `num_blocks - 1 = 19` 块，19 块全部命中（refs 0-18 都是 2），
第二个请求只新分配 1 块（空闲 60 → 59），块表 `[0..18, 20]`。整段前缀共享的比例在块 1 下是 19/20，
在块 32 下（20 token = 1 块）是 0/1——共享粒度越细越接近"全共享"，代价是块表长度线性于 token 数。

**第五条：关缓存只影响索引，不影响块表形状。** C 组（`enable_prefix_caching=False`）每一步的块表长度与 A 组逐格相同
（21/20、22/21、…），空闲块同速下降，`hash_to_block_id` 始终 0 条；跑完 `free=80`、`used` 空。
A 组跑完索引仍留 31 条（§7.215 的"只还块不擦 KV"），C 组 0 条。

caveats：

1. 只跑了 20–32 个 token 的小形状：块表 31 条、池 80 块；更长的序列（几百 token、块表几百条）没量，
   `hash_blocks` 的 O(块数) 遍历与 `_handoff_hash` 的线性扫描在块 1 下会被放大多少，本节没有计时。
2. `block_size=1` 下每条哈希的键仍是 64 位 xxhash + `token_ids` 复核，本节没构造碰撞；`can_allocate` 里
   `blocks[block_id].token_ids != token_ids` 那道复核在块 1 下等价于"单 token 相同"。
3. 注释里描述的两个坏结局（IndexError / 静默覆写）**没有被复现**，但本节也没有回退那段代码去证明"改了就会坏"——
   只能说现行实现对 1 正常，不能说"注释描述的现象不存在于任何版本"。
4. 池子容量的结论只对 `num_kvcache_blocks=80`、`max_model_len=64` 这个具体搭配成立；块字节数由
   `_kv_block_bytes`（`model_runner.py`）按"每块固定槽数"算，块 1 下每块仍占同样的字节，所以内存利用率极低，
   这一点本节只按块数记账、没有量 RSS。
5. 每臂一个新引擎，RSS 跨臂不可比（每换一个引擎涨约 2383.9 MB，同 §7.209-§7.218），本节不报内存；`preemptions` 全 0。
6. 只测贪心与单请求/双请求两种并发，`max_num_seqs=4` 但实际只用到 2；分块预填与抢占没混进来。

### 7.220 生成长度的下界不是 0：`max_tokens=0`、`min_tokens>max_tokens`、`prompt == max_model_len` 三种写法全在门口被拒（`sampling_params.py:143-145` 与 `llm_engine.py:77-81` 两处 `ValueError`），真正能跑到的 `length_limit` 最小值是 1——31 token prompt 配 `max_model_len=32` 只生成 1 个 token 就以 `length` 收尾；生成 1 个 token 与"`stop` 只出现在 prompt 里"两臂都正常收尾并一块不剩地还清池子

§7.152 留了一条明写的空白：那张 `_finish_reason` 的表是**直接调函数**量出来的，`max_tokens=0` 以及 `min_tokens` 大于
长度上限的组合"从来没有走 `SamplingParams`/`Config` 端到端跑过"（本文件第 6936 行附近）。本节把这条空白补上，结论是
那两个分支在公开 API 上**够不到**：不是实现里有保护，而是根本进不到 `_finish_reason`。

**第一条：五组非法组合全被 `SamplingParams.__post_init__` 拒掉，一行都没进引擎。** 探针只在构造参数对象这一步就
拿到异常，`LLM(...)` 都没建：

| 写法 | 结果 |
| --- | --- |
| `max_tokens=0` | `ValueError: max_tokens must be >= 1` |
| `max_tokens=0, min_tokens=3` | 同上（先撞 `max_tokens` 那道） |
| `max_tokens=-1` | 同上 |
| `max_tokens=3, min_tokens=5` | `ValueError: min_tokens must be in [0, max_tokens]` |
| `max_tokens=2, min_tokens=-1` | 同上 |

对应代码是 `sampling_params.py:143-145`：先 `max_tokens < 1` 两道，再 `min_tokens < 0 or min_tokens > max_tokens`
一道。所以"`max_tokens=0` 会立刻 `length`"这个分支，以及"`min_tokens` 比长度上限还大、eos 禁令永远解不掉"这个分支，
在 `LLM.generate()` 这条路径上都是死代码——它们只可能被绕过参数对象直接 `_finish_reason(...)` 的内部调用碰到，
也就是 §7.152 那种测法。

**第二条：`prompt == max_model_len` 也被拒，而且判的是 `>=`。** `llm_engine.py:77-81` 在 `add_request` 里先算
`len(prompt) >= self.config.max_model_len` 再抛 `ValueError: prompt has 32 tokens, max_model_len is 32`；把 prompt
加到 40 个 token（`max_model_len` 仍是 32）得到同样一句 `prompt has 40 tokens, max_model_len is 32`。注释里写得很
直白：调度器永远放不下一个装不进 `max_model_len` 的序列，"它会先抢占再死锁"，所以这层必须自己拦。

这条 `>=` 恰好把 `_finish_reason` 里 `length_limit = min(params.max_tokens, self.max_model_len - seq.num_prompt_tokens)`
的 `0` 值也一起封死了：prompt 最多 `max_model_len - 1` 个 token，于是 `length_limit >= 1` 恒成立。换句话说，
**可达的 `length_limit` 下界是 1，不是 0**。

**第三条：真的跑到下界，就只生成一个 token。** 三臂都是 31 token prompt + `max_model_len=32`（`length_limit=1`）：

| 臂 | `max_tokens` | 其它 | 生成 | 收尾 | `num_tokens` |
| --- | --- | --- | --- | --- | --- |
| E | 4 | — | 1 个 | `length` | 32 |
| F | 1 | — | 1 个 | `length` | 32 |
| G | 1 | `ignore_eos=True` | 1 个 | `length` | 32 |

三臂都在**同一个 step 内**跑完（`num_tokens` 从 31 直接到 32、状态 `FINISHED`），跑完 `free=8`（池子 8 块全部
回到空闲表）。也就是说序列最长只能占到 `max_model_len` 个 token 的位置（31 + 1），多一个都没有。
`ignore_eos` 在这里不起作用：长度先到，eos 根本没机会参与判断（`_finish_reason` 的顺序是 length → min_tokens →
stop_token_ids → eos）。

采样点是 postprocess 之后，所以三臂抓到的那一行 `block_table` 已经是空表——序列 finish 时同一步就 `deallocate`
了，瞬时占用的那块在外部看不见。这不是"没占块"，是"占完立刻还"。

**第四条：`max_tokens=1, min_tokens=1, ignore_eos=True` 也正好一个 token。** 20 token prompt、`max_model_len=64`，
生成 `[576]`、`finish_reason=length`、`num_tokens=21`，同样一个 step 收尾、`free` 回到 32。`min_tokens=1` 与
`max_tokens=1` 相等是允许的（`min_tokens` 的上界就是 `max_tokens`），此时 eos 禁令只覆盖第 1 个 token，而长度上限
也在第 1 个 token 上，两条约束在同一点重合，不冲突。

**第五条：`stop` 串只出现在 prompt 里，不会触发停止。** prompt 是 `hello world stop here`（4 个 token）、
`stop=["hello"]`、`max_tokens=6`：生成 6 个 token（`271, 32313, 11, 773, 279, 1196`）、`finish_reason=length`、
`num_tokens=10`，跑完 `free=32`。停止串匹配只看**生成**出来的文本增量，回看 prompt 不算命中——这一点与
`IncrementalDetokenizer` 的持有窗口（holdback）设计一致：它维护的是输出侧缓冲，不是"prompt 尾巴 + 输出"的拼接。
本臂没有构造"停止串跨 prompt/输出边界"的情况（那需要生成文本恰好以 prompt 末尾的字符开头），留作后续。

caveats：

1. 只跑了 `Qwen3-0.6B` + 贪心（`temperature=0.0`）+ `block_size=32` + `enforce_eager=True`；采样型（`temperature>0`）
   下 `length_limit=1` 的行为没测，理论上一样但没量。
2. `max_model_len=32`、池 8 块、prompt 31 token 是刻意挑的最小可跑形状；更长序列下 `length_limit` 的边界行为
   （比如 `max_model_len=2048`、prompt 2047 token）没跑，本节只证明"最小值是 1"这个端点。
3. 两处 `ValueError` 都按消息文本核对过，但只测了这五种写法；`min_tokens` 与 `stop_token_ids`、`stop` 与
   `ignore_eos` 的其它组合没穷举。
4. HTTP 层有自己的一份重复守卫（`server/api_server.py:421`、`:569` 同样的 `prompt has N tokens` 文案），本节没有
   起服务、只走 `LLM` 进程内路径，那一份没被覆盖。
5. 每臂一个新引擎，RSS 跨臂不可比（每换一个引擎涨约 2383.9 MB，同 §7.209-§7.219）；`preemptions` 全 0。
6. §7.152 那张直接调 `_finish_reason` 的表**不因此作废**：它描述的是函数本身的分支顺序，本节说的是那些分支在
   公开 API 上够不到；两者合起来才是完整结论——`length_limit=0` 的分支存在、可测、但不可达。

### 7.221 `min_tokens` 对停止串不是"拦"，而是"推迟到窗口外下一个出现位置"：贪心 20 token 的续写里同一句 `The capital of` 出现在字符 8/38/70，`min_tokens` 从 0 一路加到 20，收尾 token 数按 5 → 12 → 19 → 20（`length`）四档跳；保护窗按**字符**算而不是按 token，判据是匹配的**起点**（`min_tokens=3` 只保护 11 个字符，却把字符 8 处的第一次出现一起吃掉）；而 `stop_token_ids` 走的是另一条路——窗口内被采样器禁掉、换了 token、整段续写从此分叉

`SamplingParams.min_tokens` 有两套实现：`stop_token_ids`/eos 走 `Scheduler._finish_reason` 与
`ModelRunner.prepare_bans`（§7.195 一带），字符串 `stop` 走 `IncrementalDetokenizer`。本节量的是后者，
结论是它**不做"窗口内禁止停止"**，而是把搜索起点抬到保护窗之后，于是第一个落在窗内的出现被跳过，
请求继续跑到**下一个**出现位置才停——`detokenizer.py:83-118` 的 `_floor` 注释把这条设计写得很清楚：
"匹配不能被拒绝，否则窗口后那个合法匹配会被前面的非法匹配遮住，请求就永远不停了"（filter-the-minimum 的坏处）。

**第一条：一套固定的贪心续写，三个停止串出现位置。** prompt 是 `The capital of France is`，
`temperature=0`、`max_tokens=20`、不配任何 stop 时生成 20 个 token：
`[12095, 13, 576, 6722, 315, 15344, 374, 21718, 13, 576, 6722, 315, 17689, 374, 24081, 13, 576, 6722, 315, 5616]`，
解码文本 ` Paris. The capital of Italy is Rome. The capital of Spain is Madrid. The capital of China`。
停止串取 `The capital of`（14 字符），在这段文本里从**字符 8、38、70** 三处开始（`full.find` 逐次后移得到）。

**第二条：`min_tokens` 每加一档，停的位置就往后跳一次出现。** 九个臂只差 `min_tokens`：

| `min_tokens` | 保护前缀（`decode(ids[:min_tokens])`） | 保护字符数 | 收尾 token 数 | `finish_reason` | 返回文本里是否还含 `The capital of` |
| --- | --- | --- | --- | --- | --- |
| 0 | —（不设防） | 0 | 5 | `stop` | 否 |
| 2 | ` Paris.` | 7 | 5 | `stop` | 否 |
| 3 | ` Paris. The` | 11 | 12 | `stop` | **是** |
| 4 | 同 3（首 4 token 解出同一串） | 11 | 12 | `stop` | 是 |
| 5 | ` Paris. The capital of` | 22 | 12 | `stop` | 是 |
| 6 | 同 5 | 22 | 12 | `stop` | 是 |
| 8 | ` Paris. The capital of Italy is Rome` | 36 | 12 | `stop` | 是 |
| 12 | ` Paris. The capital of Italy is Rome. The capital of` | 52 | 19 | `stop` | 是 |
| 16 | ` Paris. The capital of Italy is Rome. The capital of Spain is Madrid.` | 69 | 19 | `stop` | 是 |
| 19 | 同 16 再加 ` The capital of`（到第 19 个 token） | 84 | 20 | `length` | 是 |
| 20 | （= `max_tokens`，全程都在窗内） | 90 | 20 | `length` | 是 |

读法：`min_tokens=0/2` 时字符 8 处的第一个出现合法（8 ≥ 7 或 0），在生成 5 个 token 时停下，
返回文本被截到 `' Paris. '`、**不含**停止串。`min_tokens=3` 时保护前缀是 `' Paris. The'`（11 字符），
停止串虽然从字符 8 开始、但**起点落在窗内**，于是被跳过，请求继续生成到字符 38 处的第二次出现，
在 12 个 token 时停下，返回文本 `' Paris. The capital of Italy is Rome. '` —— **里面完整保留了第一次出现的
`The capital of`**。`min_tokens=12` 的保护前缀长 52 字符，把前两次出现（8、38）都盖住，只能停第三次（70），
收尾 19 个 token。`min_tokens=16` 与 19 是这条边界的两个端点：保护前缀分别长 **69** 与 **84** 个字符，而第三次出现的起点是 **70**——
69 ≤ 70 所以 `min_tokens=16` 还能停在第 19 个 token，84 > 70 所以 `min_tokens=19` 一个合法位置都没有、跑满 20 个。
一个字符之差就换了一个 `finish_reason`。

`min_tokens=20` 与 `max_tokens` 相等，每一步 `len(token_ids) < min_tokens` 都成立，
`_floor` 直接返回 `len(text)`（`detokenizer.py:85-90`），整个请求没有任何合法停止位置，最后被
`_finish_reason` 的 length 分支收走，`finish_reason=length`、20 个 token。

**第三条：保护窗是字符窗，判据是匹配起点，不是"整段匹配都在窗外"。** 上表第 3 行最能说明问题：
`min_tokens=3` 只保护三个 token，解出来却是 11 个字符（`' Paris. The'`，一个 token 经常带前导空格、
或是多字符词片），而停止串的第一个字符落在第 8 位，于是"匹配跨越了窗边界（8..22）但起点在窗内"就被判为非法。
`detokenizer.py:121-123` 的 `_first_stop(text, floor)` 就是 `text.find(s, floor)`：**起点 ≥ floor 才算命中**，
结束位置不参与判断。所以 `min_tokens` 的语义不是"至少生成 N 个 token 才允许停"，而是"停止串的起点必须落在
前 N 个 token 解出的文本之后"——两者在"一个 token = 一个字符"的玩具分词器上恰好等价（§7.152 用的是 tiny 模型），
在真分词器上不等价。

**第四条：`_floor` 用的是"孤立解码 vs 上下文解码"的公共前缀，本组里两者恰好相等。**
`detokenizer.py:91-118` 把 `decode(token_ids[:min_tokens])` 单独解一次作为保护前缀，再取它和真实累积文本
（`_text`）的公共前缀长度当 floor，注释点名 `clean_up_tokenization_spaces` 把 `" ."` 压成 `"."` 这类改写会让
孤立解码更长。本节九个臂里两者逐字符相同（表里"保护字符数"就是 `len(prefix)`），所以这条只有在会改写边界的
分词器上才有区别，本节没有构造出来。

**第五条：`stop_token_ids` 是另一套语义——窗口内被采样器禁掉，换 token，续写分叉。**
同一个 prompt、`stop_token_ids=[576]`（576 正是第一条里第 3 个 token）：

| arm | `min_tokens` | 收尾 token 数 | `finish_reason` | 生成 id |
| --- | --- | --- | --- | --- |
| E | 0 | 3 | `stop` | `[12095, 13, 576]` |
| D | 8 | 13 | `stop` | `[12095, 13, 15920, 315, 279, 2701, 12239, 374, 4396, 30, 362, 13, 576]` |

`min_tokens=0` 时第 3 个 token 就是 576，立刻停。`min_tokens=8` 时 `prepare_bans` 在窗内把 576 压成 `-inf`，
第 3 个位置退而求其次选了 **15920**，于是整段续写从那里开始就与无约束的贪心流完全不同（` The capital of Italy...`
变成了另一句），一直到第 13 个 token、出了保护窗才真的生成 576 并停止。对比第二条：字符串 stop 的窗内出现
**不改变生成流**，只是"看见了但不许停"；id stop 的窗内出现**改变了生成流**，因为它在采样阶段就被抹掉了。
同一个 `min_tokens`，两种 stop 的观测结果（收尾长度、文本内容、续写分叉与否）都不同。

**第六条：停止串判定只存在于 `generate()` 的循环里，手写 `step()` 循环完全绕过它。**
这一点是本轮探针自己踩出来的：第一版探针按老习惯 `add_request` + 循环 `llm.step()`，
同一个 `stop=['The capital of']` 配 `min_tokens=0`，请求老老实实跑满 20 个 token、`finish_reason=length`，
看起来像"停止串失效"。原因是判定写在 `llm_engine.py:221-228`：`detokenizer.update(...)` 之后
`if detokenizer.finished_by_stop and not output.finished: self.scheduler.abort(seq)`，而这段只在 `generate()`
的 `for output in outputs` 循环里跑；`step()` 只做调度 + 前向 + `postprocess`，不碰 detokenizer。
所以任何"我只想逐步观察、所以自己调 step"的探针都不该用来测 stop 字符串（测 `stop_token_ids` 反而没问题，
那条路在 `_finish_reason` 里）。改用 `llm.generate(...)` 后同一组参数立刻得到 5 个 token、`finish_reason=stop`。

caveats：

1. 只跑了贪心（`temperature=0`）；采样路径下第一个 token 就不同，三个出现位置全部失效，本节结论不外推。
2. 只有一个停止串（14 字符、3 次出现）和一个 prompt；多停止串时 `_first_stop` 取 `min(positions)`（`:121-123`），
   "短串先到 vs 长串先到"的先后关系没构造，`_holdback`（`max(len)-1`，`:60`）对更长停止串的影响也没量。
3. 第三条的"字符窗 vs token 窗"结论依赖真分词器的前导空格与多字符词片；换 `clean_up_tokenization_spaces`、
   换 BPE 边界重写的分词器会改变"保护前缀长度"，第四条只说明本节九个臂里孤立解码与上下文解码逐字符一致。
4. 窗口末端只扫了 16/19/20 三点，落在"69 vs 70"这条一字符边界两侧；更细的 `min_tokens=17`、`18` 没跑，"prefix 恰好等于 70"那一格（`min_tokens` 使前缀长度与匹配起点完全相等）也没构造。`min_tokens > max_tokens` 进不来（§7.220）。
5. 第六条只对比了 `step()` 与 `generate()`；HTTP/SSE 层会另建 detokenizer、另有自己的停止判定时序，本节没起服务。
6. 每臂一个新引擎，RSS 跨臂不可比（每换一个引擎涨约 2383.9 MB，同 §7.209-§7.220）；`preemptions` 全 0、
   每臂跑完 `free=32`（池子全还）。

### 7.222 开新块的判据是"这一步要写的 token 的下标是否打开新块"，所以短路落在**决策时刻**的 `n = bs·k + 1`：`block_size=4` 时 prompt 5 token 预填就占 2 块，之后每次开块都发生在 `n=9/13/17`（观测到的行是 10/14/18），21 token 一共 5 块、空闲 30→27；`block_size=32` 的同一段 21 token 全程 1 块；两个相同的 5 token prompt 并发时只有**填满的**第 0 块被共享（ref=2），第 1 块起各拿各的

`block_manager.py:191-199` 的 `_needs_new_block` 只有一行：`len(seq.block_table) < (len(seq) - 1) // block_size + 1`。
注释解释了为什么不用更直观的 `len(seq) % bs == 1`：`block_size == 1` 时那个取模永远取不到 1（§7.219 就是这个形状），
块表会冻在 prompt 长度上，缓存开着时 `hash_blocks` 抛 IndexError、关着时静默覆写 KV。本节量的是这行在普通块大小下
到底什么时候触发——结论是它按"**这一步要写的那个 token 的下标**是否落进新块"算，而那个下标是 `len(seq) - 1`，
也就是"最后一个块永远留着一个空槽"，所以开块时刻比"每满 bs 个 token"要早一格。

**第一条：`block_size=4`、5 token prompt，预填完就是 2 块。** 5 个 token 的 prompt 在预填那一步同时生成第 1 个
token（`postprocess` append），之后逐步记录（`pc` 关）：

| 观测到的 `num_tokens` | 块表长度 | 空闲块 |
| --- | --- | --- |
| 6 | 2 | 30 |
| 7 | 2 | 30 |
| 8 | 2 | 30 |
| 9 | 2 | 30 |
| 10 | **3** | 29 |
| 11–13 | 3 | 29 |
| 14 | **4** | 28 |
| 15–17 | 4 | 28 |
| 18 | **5** | 27 |
| 19–20 | 5 | 27 |
| 21（收尾） | 0（已释放） | 32 |

块表在观测值 `n = 10/14/18` 处跳，而那一跳是**上一步**决策时算出来的：写第 `n-1` 个 token 时
`(len(seq)-1)//4 + 1` 超过现有块数才分配。把两边的偏移对齐，开块的决策点是 `n = 9/13/17`，也就是
`bs·k + 1` 的形状（9 = 4·2+1、13 = 4·3+1、17 = 4·4+1），**不是** `bs·k`。
21 个 token 最终只见 5 块而不是 6 块：按公式逐点推，`n=21` 时 `(20)//4 + 1 = 6`，但请求恰在 `n=21` 那一刻
`length` 收尾并 `deallocate`，第 6 块根本没有被申请。这正好说明"最后一个块的空槽"是给**下一步**要写的 token
准备的：收尾那一步没有下一步，空槽也就没用上。

**第二条：`block_size=32` 下同一段 21 个 token 全程 1 块。** 5 token prompt + 16 生成 = 21 token，
`(21-1)//32 + 1 = 1`，块表从第一步到最后一步都是 1，空闲块从 32 掉到 31 就再没动过（收尾回到 32）。
块 4 与块 32 的差别不是"少分配几次"，而是"整个请求是否只碰一个块"：块 4 下 21 个 token 要 5 次分配、吃 5 块，
块 32 下 1 次分配、1 块。按每块固定字节算，同样的 token 数在块 4 下占的 KV 字节是块 32 下的 5 倍——
这是空间账，不是速度账（本节没有计时）。

**第三条：前缀缓存开着不改变块表形状，只让每一块多一条哈希。** `pc` 开时逐行数据与 `pc` 关**完全相同**
（2/2/2/2/3/3/3/3/4/…/5），唯一差别是跑完 `hash_to_block_id` 有 5 条（一块一条），关的时候 0 条。
"开缓存会让块表更短"是错觉：共享只发生在**第二个**请求上（§7.215、§7.216），单请求下缓存只是记账。

**第四条：两个相同的 5 token prompt 并发，只有第 0 块被共享。** 先发 s1，跑两步后发 s2（`pc` 开、`bs=4`）：

| 步 | `n1` | `n2` | s1 块表 | s2 块表 | 引用计数 | 空闲 |
| --- | --- | --- | --- | --- | --- | --- |
| 0 | 7 | 6 | `[0, 1]` | `[0, 2]` | `0:2, 1:1, 2:1` | 29 |
| 3 | 10 | 9 | `[0, 1, 3]` | `[0, 2]` | `…3:1` | 28 |
| 4 | 11 | 10 | `[0, 1, 3]` | `[0, 2, 4]` | `…4:1` | 27 |
| 7 | 14 | 13 | `[0, 1, 3, 5]` | `[0, 2, 4, 6]` | `…5:1, 6:1` | 25 |
| 14 | 21(收尾) | 20 | `[]` | `[0, 2, 4, 6, 8]` | `0:1, 2:1, …` | 27 |
| 15 | 21 | 21(收尾) | `[]` | `[]` | `{}` | 32 |

第 0 块装的是前 4 个 token（prompt 的前 4 个），两个请求共享它（`ref=2`）；第 5 个 token 所在的第 1 块
**不共享**——s1 拿 1、s2 拿 2，正是 `can_allocate` 的循环只走 `num_blocks - 1`（`block_manager.py:143-166`，
"最后一个块永远不共享"，§7.215 在块 32 上量过，这里在块 4 上复现）。之后每一步新块按到达顺序交替分配
（3 给 s1、4 给 s2、5、6、7、8），说明空闲表是队首先进先出，两个请求谁也不插队。两条输出都是 16 个 token、
`finish_reason=length`，跑完 `free=32`。

caveats：

1. 只喂了一个 prompt（5 token）和一条 16 token 的贪心续写，`bs=4` 与 `bs=32` 两点；`bs=8/16`、更长序列、
   多块并发下"第 4k+1 个 token 开新块"的规律没有逐点扫。
2. 第一条把"观测行偏移一步"当成决策时刻的依据（观测 `n=10` ↔ 决策 `n=9`），依据是 `_needs_new_block`
   读 `len(seq) - 1` 而 `postprocess` 在 `_finish_reason` 之前 append（§7.213）；没有在每个 step 里打
   `schedule()` 的内部变量来直接验证这一次分配发生在哪一步。
3. 第二条的"5 倍 KV 字节"是按块数线性外推的，本节没有量每块字节、也没有量 RSS；块 4 下每块仍占
   `_kv_block_bytes` 算出的固定槽数，利用率损失这里只按块数记账。
4. 第三条只说单请求下 pc 开关的块表形状相同；共享发生在并发时（第四条），而第四条只有一对并发、
   `max_num_seqs=4` 里实际只用到 2。
5. 第四条里 `ref=2` 的是第 0 块、且它的 4 个 token 正好填满一块；如果 prompt 长度不是块大小的整数倍，
   "共享几块"会少一块（§7.215 的 7 token 例子只省 3 个 token），本节没构造非对齐 prompt。
6. 每臂一个新引擎，RSS 跨臂不可比（每换一个引擎涨约 2383.9 MB，同 §7.209-§7.221）；`preemptions` 全 0。

### 7.223 抢占循环的两个分支都摸到了：`running` 里还有别人时抢**队尾**（最新进队那个），只剩自己时**抢自己**——2 条请求的形状里每次都走后者；被抢的请求回到 waiting 队首、块表清空，但因为它腾出的块恰好差自己需要的那一块而被"停"在那里，等赢家跑完才重预填；代价是 35 步 vs 无压力时 20 步，`preemptions` 只记 1 次

`scheduler.py:109-121` 的 decode 段里有个 `while not can_append(seq)` 循环：能抢别人就 `preempt(self.running.pop())`，
`running` 空了就 `preempt(seq)` 再 `break`。此前多轮探针只观察到"有别人"那一支（§7.218 的 4 条同 prompt 请求），
`else: preempt(seq); break` 一直没被触到。本节用 `block_size=1` 造压力，两条分支都跑出来了。

**第一条：`block_size=1`、池 33、`max_model_len=32`、2 条 12 token prompt，空闲块按 2/步 线性掉到 1。**
两条请求完全同步（同 prompt 长度、同 `max_tokens=20`），每步各开一块：

| 步 | 两条的 `num_tokens` | 各持块数 | 空闲 |
| --- | --- | --- | --- |
| 0 | 13 | 12 | 9 |
| 1 | 14 | 13 | 7 |
| 2 | 15 | 14 | 5 |
| 3 | 16 | 15 | 3 |
| 4 | 17 | 16 | **1** |
| 5 | r1=18 / r2=17（等待） | r1 17 | 16 |

块数就是 `num_tokens - 1`（§7.219 的公式），33 块的池子在两条并发下撑到 `n=17`。

**第二条：第 5 步的抢占是"抢自己"。** 那一步 decode 段先弹出 r1：`can_append` 需要第 17 块，空闲正好 1 块 →
r1 拿到、空闲归 0。接着弹出 r2：`can_append` 失败，而此时 `self.running` **已经空了**——r1 被弹出后进了本次
`schedule()` 的 `scheduled_seqs`，没有回到 `running` 队列。于是走 `else: preempt(seq); break`，牺牲者就是 r2 自己：
`preempt`（`:166-171`）把它置回 `WAITING`、`is_prefill=True`、`deallocate` 掉 16 块、`appendleft` 到 waiting 队首、
`num_preemptions += 1`。第 5 步结束时 r1 在跑（`n=18`、17 块）、r2 在等待（`num_tokens` 仍是 17）、空闲 16 = 33 − 17。
**这就是此前一直没触发的那个分支：`running` 空时不是"没人可抢"，而是"抢发起者自己"。**

**第三条：被抢的请求不会立刻回来——它腾出的块恰好差自己需要的那一块。** r2 重新进队需要 `can_allocate` 放得下
17 token 的序列，也就是 16 块（`len(seq)-1`，`block_size=1`）。第 5 步结束时空闲正好 16，但抢占发生在 decode 段，
同一轮的 prefill 段已经过去了；到第 6 步 prefill 时 r1 又拿走一块，空闲 15 < 16 → `can_allocate` 返回 -1 → `break`，
r2 继续排队。此后 r1 每步占一块、空闲 15→14→…→3，r2 一直差至少一块，**只能等赢家跑完**：

| 步 | 在跑 | 在等 | 空闲 |
| --- | --- | --- | --- |
| 6 | r1 `n=19` | r2(17) | 15 |
| 18 | r1 `n=31` | r2(17) | 3 |
| 19 | —（r1 收尾 `n=32`） | r2(17) | 33 |
| 20 | r2 `n=18`、17 块 | — | 16 |
| 34 | —（r2 收尾 `n=32`） | — | 33 |

第 20 步 r2 是**整段重预填**：`preempt` 已经把它的 `block_table` 清空、`num_cached_tokens=0`，本节 pc 关，
所以 17 个 token 一个不省地重算，然后才继续生成。全程 `preemptions=1`，总步数 **35**；同一形状（池 200）的
无压力对照 **20** 步就跑完两条、`preemptions=0`。差距全部来自那一次抢占：15 步的停顿 + 17 token 的重预填。

**第四条：3 条请求（`max_num_seqs=3`）把另一支也逼出来了。** 池 33 装不下第三条：从第 0 步起 r6 就在 waiting 里
（`num_tokens=12`、0 块），因为 `can_allocate` 对 12 token 要 11 块、剩余空闲不够。

| 步 | 事件 | 在跑 | 在等 | 空闲 | `preemptions` |
| --- | --- | --- | --- | --- | --- |
| 0–17 | r4、r5 同步长到 31 | r4, r5 | r6(12) | 9 → 1 | 0 |
| 18 | **抢自己**（r4 先拿到最后一块，r5 弹出时 `running` 空） | r4 `n=31` | r5(17), r6(12) | 3 | 1 |
| 19 | r4 收尾 `n=32` | — | r5(17), r6(12) | 33 | 1 |
| 20 | r5、r6 一起被重新接纳 | r5(18), r6(13) | — | 4 | 1 |
| 22 | 两条各再占一块 | r5(20), r6(15) | — | **0** | 1 |
| 23 | **抢队尾**（r5 弹出时 `can_append` 失败、`running` 里还有 r6 → `preempt(running.pop())` 抢掉 r6） | r5(21) | r6(15) | 13 | 2 |
| 51 | r6 收尾 | — | — | 33 | 2 |

第 18 步是"抢自己"（`running` 空），第 23 步是"抢队尾"（`running` 里还有 r6，`pop()` 拿到的正是 r6）。
两条分支在同一个引擎实例里先后出现，说明它们的差别只是"弹出失败者之后 `running` 还剩下谁"，不是两条不同的代码路径。
第 23 步的 r6 刚在第 20 步被重新接纳、跑了 3 步（`n` 12 → 15）就被抢掉，这 3 步的 KV 全部作废、要重预填；
`preemptions` 从 1 加到 2，总步数 52（无压力对照 20）。

**第五条：`preemptions` 数的是"牺牲者事件"，不是"重预填代价"。** 本节两种形状分别只有 1 次和 2 次抢占，
但每次抢占都对应一整个请求的重预填（17 token、以及 15 token）；计数器上"1"看起来很小，步数账上是 35 vs 20、
52 vs 20。§7.218 里 `preemptions=10` 的那组之所以没这么惨，是因为它的请求共享前缀，重预填时 `can_allocate`
能命中缓存、只重算 1 个 token；本节 pc 关，一次抢占就是一次全量重算——**同一个 `preemptions` 数字，在
共享前缀下几乎免费，在无共享下等于从头再来**。

caveats：

1. 全组 `block_size=1`（为了让每个 token 都触发一次分配、快速把池子压到 0）；块 32 下同样的抢占要长 32 倍才
   出现，本节没有跑那个形状，"块越大抢占越少"只是推论。
2. `enable_prefix_caching=False`；pc 开时被抢的请求可能命中自己的旧前缀（§7.218 的 1 token 重算），
   "抢占 = 全量重预填"只在无缓存下成立。
3. 只用了贪心、`max_tokens=20`、2～3 条请求；`max_num_seqs` 更大、请求长度不一时"谁先被弹出"的顺序
   （`running` 是 FIFO、`popleft` 拿最早进队的）没有系统扫，本节只观察到同步长度的对称结果。
4. 第三条"差一块就停住"是 `block_size=1` 下"释放量 = 自己块表 = 需求量"的算术结果；块 32 下释放量通常大于
   需求量，被抢的请求很可能下一步就被重新接纳，那种"抢占—重入"抖动本节没有构造。
5. `preemptions` 增量与总步数用时只按 step 计数，没有计时（`bs=1` 每步开销很小，步数差不等于墙钟差）。
6. 每臂一个新引擎，RSS 跨臂不可比（每换一个引擎涨约 2383.9 MB，同 §7.209-§7.222）。

### 7.224 长的停止串只推迟**中间增量**、不推迟**判定**：`_holdback` 取全表最大长度减一，但 `_first_stop` 搜的是完整的 `_text`，命中那一步又是一次性补齐——所以给一条短停止串配一条 20 字符的哨兵，前 4 步一个字都不吐、每步恒定少 15 字符，收尾却和短串单跑一模一样（20 token、85 字符、`stop`）

`detokenizer.py` 里三处对 `stop` 的处理各用各的长度口径：`_holdback = max(len(s))-1`（`:60`）、
`_first_stop(text, floor)` 在**完整** `self._text` 上 `text.find(s, floor)` 取最小下标（`:121-123`）、
命中后 `update` 走冻结分支直接 `_emit(self._text[:index])`（`:205-210`），**不经过 `_safe_prefix`**。
于是"最长停止串"只该影响发射节奏，不该影响停在哪、也不该影响停得早不早。本节把这个推论量化。

形状：prompt `The capital of France is`，贪心 `max_tokens=20`（`ignore_eos=True`），沿用 §7.221 的已知续写
ids `[12095,13,576,6722,315,15344,374,21718,13,576,6722,315,17689,374,24081,13,576,6722,315,5616]`，
解出来 90 字符 `" Paris. The capital of Italy is Rome. The capital of Spain is Madrid. The capital of China"`。
`China` 在 85、` Italy` 在 22、`Italy` 在 23；哨兵 `SENTINEL-DO-NOT-EMIT`（20 字符）全文不出现。
A 组把 ids 逐 token 喂 `IncrementalDetokenizer`，每步记 `len(emitted)`；B 组同一组 `stop` 走
`LLMEngine.generate()`，比对文本与 token 数。

| 停止串 | `_holdback` | 判定于第几个 token | 结果字符数 | 引擎 token 数 / reason | 文本一致 |
| --- | --- | --- | --- | --- | --- |
| `["China"]` | 4 | 20 | 85 | 20 / stop | 是 |
| `["China", 哨兵]` | 19 | 20 | 85 | 20 / stop | 是 |
| `[哨兵, "China"]` | 19 | 20 | 85 | 20 / stop | 是 |
| `[" Italy"]` | 5 | 6 | 22 | 6 / stop | 是 |
| `["Italy", " Italy"]` | 5 | 6 | 22 | 6 / stop | 是 |
| `[" Italy", "Italy"]` | 5 | 6 | 22 | 6 / stop | 是 |
| `["China", "Italy"]` | 4 | 6 | 23 | 6 / stop | 是 |
| `["Italy", "China"]` | 4 | 6 | 23 | 6 / stop | 是 |

**第一条：判定步与 `_holdback` 无关。** 前两行同样的 20 步、85 字符，`stop` 也落在同一步；把哨兵写在
`China` 前面（第三行）逐位一模一样——`_first_stop` 用 `min(positions)`，与 `stop` 列表顺序无关，
§7.221 里那条"列表顺序"疑虑在这里可以用同形数据关掉。

**第二条：中间增量恰好少 `_holdback` 的差值。** 每步 `len(emitted)`：

| n | 1 | 2 | 3 | 4 | 5 | 10 | 15 | 19 | 20 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `["China"]`（hb 4） | 2 | 3 | 7 | 15 | 18 | 37 | 64 | 80 | 85 |
| `["China", 哨兵]`（hb 19） | 0 | 0 | 0 | 0 | 3 | 22 | 49 | 65 | 85 |
| 差 | 2 | 3 | 7 | 15 | 15 | 15 | 15 | 15 | 0 |

差在 n=1..4 不是 15 而是"整段被吞"（`19 > len(text)` 时 `_safe_prefix` 返回空串），从 n=5 起到 n=19
恒等于 `19-4=15`，第 20 步归零。也就是说 **长停止串的代价是"流式延迟"而不是"少吐字"**：中间每步少吐的
正好是 holdback 差值，判定那一步一次补齐（该步 delta `20` 对 `5`），最终 `emitted` 完全相同。
`holdback` 是 `max` 而不是逐串生效，所以一条永不出现的长哨兵能拖慢**所有**增量——这是
"`stop` 越多越慢"的真实机理（每步 `_safe_prefix` 的裁剪位置），不是判定成本。

**第三条：` Italy` 与 `Italy` 差一个空格 = 差一个字符。** 第四节行（22）与第七节行（23）：`" Italy"`
在 22、`"Italy"` 在 23，`min` 取到带空格那个，于是结果尾巴是 `...capital of`（不带空格）；只写 `"Italy"`
时尾巴是 `...capital of `（带空格）。两种写法都"对"，但**截断点差一个字符**，而 `stop` 是调用方给的字符串，
引擎不替它剥空白。把两个都写进列表并不能让结果变成"最干净的那个"——仍是 `min`，即 22。

**第四条：长度上限与停止串撞在同一步时，长度上限输。** 第 20 个 token 正好是 `max_tokens=20` 的最后一个，
`scheduler._finish_reason` 又是先查长度（§7.220），按理会记 `length`。实测 A 组在第 20 步 `_frozen=True`、
`emitted=85`；`generate()` 里 `results[...]["reason"]` 写的是
`"stop" if detokenizer.finished_by_stop else ...`（`llm_engine.py:229-231`），而 `finalize` 对**停止串**
不看 `reason`（只有 `stop_token_ids` 那条路才用 `reason` 把关）：直接 `finalize(ids, reason="length")`
仍然得到 85 字符、`finished_by_stop=True`，无 `stop` 的对照是 90。所以同一份 20 token 输出，带 `stop=["China"]`
报 `stop` 且砍掉尾部 5 字符，不带就报 `length` 且全文保留——**"长度优先"这条规则只对停止 token id 生效，
对停止字符串不生效**。

caveats：

1. 只有一条 20 token 的固定续写、一个 prompt；"判定步相同"是在这条轨迹上量到的，不是对所有轨迹的证明。
2. 哨兵选 20 字符是为了让差值 15 明显；`_holdback` 是 `max(len)-1`，没有扫 1..N 各长度，也没测
   `stop` 里带空串（`_first_stop` 用 `if s` 过滤空串，本节未构造）。
3. 只观察 `emitted`/`delta` 长度与最终文本，没有测每步 `update` 的墙钟；"越长越慢"是裁剪位置的推论。
4. B 组每臂一个新引擎（RSS 跨臂不可比，同 §7.209-§7.223），A 组不建引擎。
5. `min_tokens > 0` 与长 `_holdback` 的叠加本节没跑（§7.221 只扫了单停止串的 `min_tokens`）；
   `_floor` 与 `_holdback` 是两个独立口径，叠加后的边界仍待测。
6. 探针落 `/data/home/lucasbai/dsh_output/171700/holdback/{holdback_probe.py,holdback_probe.json}`。

### 7.225 `min_tokens` 的保护窗是**起点**判据而不是重叠判据：`_floor` 是"token 数换来的字符偏移"，`find(s, floor)` 只问停止串**从哪开始**，所以起点在窗内、终点在窗外的停止串被整段跳过；而窗内的命中不会消失——它留在正文里，调用方拿到的 text 可以**原样包含**自己的停止串

`_floor`（`detokenizer.py:74-118`）用 `decode(token_ids[:min_tokens])` 的长度当受保护字符数，
`_first_stop(text, floor)` 是 `text.find(s, floor)`（`:121-123`）。两个口径一个是**字符**、一个是**token**，
所以窗边界落在哪儿与停止串的边界无关。本节把这个错位量出来。

形状同 §7.221/§7.224：prompt `The capital of France is`、贪心 `max_tokens=20`、
ids `[12095,13,576,6722,315,15344,374,21718,13,576,6722,315,17689,374,24081,13,576,6722,315,5616]`，
解得 90 字符 `" Paris. The capital of Italy is Rome. The capital of Spain is Madrid. The capital of China"`。
`capital` / `capital of` 出现在 12、42、74；`capital of Italy` 只出现在 12（长度 15，占 12..26）。
token 边界对应的字符长度：1→6、2→7、3→11、4→19、5→22、6→28、7→31、8→36、9→37、10→41、
11→49、12→52、13→58、14→61、15→68、16→69、17→73、18→81、19→84、20→90。

| `min_tokens` | `_floor` | `stop="capital of"` 判定于 | 截断处 | 结果是否含停止串 |
| --- | --- | --- | --- | --- |
| 0 | 0 | 5 | 12 | 否 |
| 1 | 6 | 5 | 12 | 否 |
| 2 | 7 | 5 | 12 | 否 |
| 3 | 11 | 5 | 12 | 否 |
| 4 | 19 | 12 | 42 | **是** |
| 5 | 22 | 12 | 42 | 是 |
| 10 | 41 | 12 | 42 | 是 |
| 11 | 49 | 19 | 74 | 是 |
| 12 | 52 | 19 | 74 | 是 |

**第一条：窗边界正好压在停止串身上时，整段跳过。** `min_tokens=4` 的 floor 是 19，`"capital of"` 占
12..22——起点 12 在窗内、终点 22 在窗外。`find(s, 19)` 找不到，于是跳到下一个出现在 42 的那次；
本可以第 5 个 token 就停，实际拖到第 12 个。判据是"起点 ≥ floor"，不是"与窗不重叠"。

**第二条：`find(s, floor)` 对起点恰好等于 floor 是**放行**的。** `stop=" capital"`（起点 11）配
`min_tokens=3`（floor=11）时第 4 个 token 就停、截断 11——floor 是 `>=` 而不是 `>`。所以同一个字符串
在 `min_tokens=3` 下停、在 `min_tokens=4` 下不停，差别只是一次字符偏移从 11 跳到 19。

**第三条：窗内的命中不会消失，它留在正文里。** 上表 mt=4~10 的 `contains_stop` 都是"是"：
截断在 42，于是 `... The capital of Italy is Rome.` 那句里的 12 处停止串被原样返回。
调用方写 `stop=["capital of"]` 却拿到一段**含有** `capital of` 的文本——因为只有窗外那次才算数。
`min_tokens` 的语义是"至少生成这么多 token 之后才允许被字符串截断"，不是"这段文本里不会出现停止串"。

**第四条：只有一次出现的停止串在窗内时，等于没设。** `stop="capital of Italy"`（只在 12，占 12..26）：
`min_tokens=0..3`（floor 0/6/7/11）时第 6 个 token 停下、截断 12；`min_tokens≥4`（floor ≥ 19）时
`frozen=None`、跑满 90 字符、以 `length` 收尾——**停止串从未生效**，且正文里带着它。
§7.221 那张表里 mt=19/20 的 `length` 行就是这个机理的尾部。

**第五条：`_holdback` 仍然不参与判定。** 同组形状加一条 20 字符哨兵（`_holdback` 4→19）后，
每个 `min_tokens` 的判定步与截断处逐位相同（mt=0/3 仍 4 步、mt=4~10 仍 11 步、mt≥11 仍 18 步），
只有中间增量变短（§7.224）。即"两个独立口径"这里可以确认：`_floor` 管**能不能停**，`_holdback` 管**吐多快**。

caveats：

1. 一条固定 20 token 轨迹、一个 prompt；"floor 落在哪"依赖 `decode` 的字长，别的 tokenizer/文本会错位到别处。
2. 只扫 `min_tokens=0..12`；更大的值（13..20）只在 `stop=" capital"` 那一组扫到 12，没扫到"跑到 20 步仍不停"的全区间。
3. 停止串都是单个、无重叠；`stop` 列表里同时有长串和短串时"短的窗内、长的窗外"这种组合没跑。
4. 只有字符串停止；停止 token id 的窗口由 `scheduler._finish_reason` 与 `prepare_bans` 把关（§7.220/§7.221），
   与本节这个字符偏移不是同一套判据。
5. 引擎侧只抽了 `stop=" capital"` 的 6 个 `min_tokens`（0/3/5/6/8/12）复核，文本与 token 数全部与
   detokenizer 单人跑一致；straddle 那组（`capital of`）只跑了 detokenizer，没走 `generate()`。
6. 探针落 `/data/home/lucasbai/dsh_output/175249/floor/{floor_probe.py,floor_probe.json,straddle_probe.json}`。

### 7.226 前缀缓存的"孪生"共享只在**跨步**成立：同一批里一起进队的 3 条同 prompt 请求各自占满 4 块（`ref=1`、空闲 28），隔步进队则只共享 3 个**满块**（`ref=3`、第 4 块各自私有）；空闲链表是**尾部追加、头部取用**，所以刚释放的孪生块最后才被复用

§7.222 用两条同 prompt 请求看到过"只共享满块 0、第 1 块私有"，但那是 1 个满块。本节把块数拉到 3 个满块、
请求数拉到 3 条，并把"一起进队"与"隔步进队"两种时序分开测。形状：`block_size=4`、`num_kvcache_blocks=40`、
`max_num_seqs=4`、pc 开、prompt 13 token（3 个满块 + 第 4 块只放 1 个 token）。

**第一条：同一批里进队的孪生请求完全不共享。** 先 `add_request` 三条再 `step()`，三条在同一批 prefill：

| 请求 | block_table | 各块 `ref` | 空闲块 |
| --- | --- | --- | --- |
| 1 | `[0,1,2,3]` | 全 1 | 28 |
| 2 | `[4,5,6,7]` | 全 1 | |
| 3 | `[8,9,10,11]` | 全 1 | |

三条的块 0/1/2 内容完全相同，但 `ref` 都是 1、块 id 互不相同；索引里 `6392→8`、`94506→9`、`29114→10`
（最后注册者持有）。原因是 `hash_blocks` 在**这一步的 prefill 之后**才登记满块（`block_manager.py:207-217`），
而三条的 `can_allocate` 都在登记之前就跑完了——同批请求看不到彼此的前缀。缓存不是"这批里谁先算完谁被共享"，
而是"上一批算完的块，下一批才能命中"。

**第二条：隔一步进队就共享到满块为止。** 改成 A 先 `step()` 一次、再 add B、再 add C：

| 阶段 | 空闲 | 有引用的块（id, ref, token 数） | block_table |
| --- | --- | --- | --- |
| A 已 prefill | 36 | (0,1,4) (1,1,4) (2,1,4) (3,1,0) | A `[0,1,2,3]` |
| B 进队 | 35 | (0,2,4) (1,2,4) (2,2,4) (3,1,0) (4,1,0) | A `[0,1,2,3]`、B `[0,1,2,4]` |
| C 进队 | 34 | (0,3,4) (1,3,4) (2,3,4) (3,1,0) (4,1,0) (5,1,0) | C `[0,1,2,5]` |

B、C 直接拿到 A 的块 id 并把 `ref` 加到 2、3——共享是**同一批块加引用**，不是拷贝。共享止于第 3 块：
13 token 里只有前 12 个落在满块内，第 13 个 token 所在的块永远私有（`can_allocate` 里
`for i in range(seq.num_blocks - 1)`，最后一块不参与匹配）。所以 3 条孪生请求的实际占用是
3 个共享块 + 3 个私有块 = 6 块，不是 3 块也不是 12 块。

**第三条：空闲链表是 FIFO，刚释放的块最后被复用。** 三条都跑完（每条 `max_tokens=6`）后 `ref` 全回 0、
空闲 40，索引仍留着 4 条（`6392→0`、`94506→1`、`29114→2`、`60460→5`）——块被释放但 KV 与哈希保留，
这正是"跑完的 prompt 还能被下一次命中"的机制。此时空闲链表头是 `[9,10,11,12,...]`：`deallocate` 按
block_table **逆序**把 8,7,…,0 追加到**尾部**，而 `_allocate_block` 从**头部** `popleft`。
接着提交一条**不同** prompt 的 13 token 请求，它拿到的正是 `[9,10,11,12]`——头部那些从未用过的块，
而不是刚释放的 0~5。也就是说：孪生块刚空出来时排在队尾，要等前面 30 多个块用完才会被回收，
这段时间里它们的前缀一直可命中。

caveats：

1. 只有一种 prompt 长度（13 token / `block_size=4`）与一种并发度（3 条）；"同批不共享"是 `hash_blocks`
   在 prefill 之后登记的推论，没有扫不同 `max_num_batched_tokens` 下"同批但分两次 schedule"的形状。
2. 第二条的 `num_cached_tokens` 三条都记 13，而共享块只覆盖 12 个 token，这个字段的口径（是否含被
   `_needs_new_block` 计入的那一个）本节没有追，只按原值记录。
3. `all_done` 时三个内容相同的私有块（3、4、5，`token_ids` 都是 4 个）只有块 5 拿到哈希（`60460`），
   块 3、4 的 `hash` 仍是 -1：`hash_blocks` 的 `start/end` 窗口按 `num_cached_tokens` 与本次调度 token 数算，
   解码期跨块时哪条请求登记到并不对称。本节只记录这个不对称，没有把它归因到具体一行。
4. pc 关的情况没测（§7.222 已有 pc 关的对照）；`block_size` 只有 4，块 32 下"满块共享"要 32 个 token 才跨一块。
5. 空闲链表的 FIFO 结论只验了一条不同 prompt 的请求取到头部 ids；没有构造"头部耗尽后回收到孪生块"的完整一轮。
6. 每臂一个新引擎（RSS 跨臂不可比，同 §7.209-§7.225）；探针落
   `/data/home/lucasbai/dsh_output/181154/twin3/{twin3_probe.py,twin3b_probe.py,twin3_probe.json,twin3b_probe.json}`。

### 7.227 被抢占的请求**拿不回**自己的前缀：`preempt` 把 `num_cached_tokens` 清零、block_table 清空，重新入队走的是**全新前缀匹配**，能命中几个满块只取决于抢占方有没有从空闲链表头部把这些块取走——初始空闲 0/1/2 时分别命中 2/3/4 块、重算 9/5/1 个 token；空闲 ≥3 就根本不发生抢占

§7.226 证明了"块被释放但哈希与 KV 保留"，于是自然会问：一条**跑到一半被抢占**的请求，回来时能不能命中自己刚才那块 KV？
直觉是"能，它自己的块就在那儿"，实测是"不一定，而且清零发生在抢占那一刻"。形状：`block_size=4`、
`max_model_len=32`（至少 8 块，`config.py:103` 的下界）、`max_num_seqs=3`、3 条互不相同的 13 token prompt
（各占 4 块）、`max_tokens=8`、pc 开。三条一起进队后，第 4 步各自 16 token 仍占 4 块，第 5 步的长度 17 需要第 5 块——
这一块就是抢占的触发点。

| 池大小 | 初始空闲 | 第 5 步谁被抢占 | 抢占方拿到的块 | 受害者回来时命中块 / `cached_at_admission` | 重算 token 数 | 重新入队的 block_table |
| --- | --- | --- | --- | --- | --- | --- |
| 12 | 0 | seq 3（`[8,9,10,11]`） | seq 1←11、seq 2←10 | 2 块 / 8 | 9 | `[8,9,11,3,2]` |
| 13 | 1 | seq 7（`[8,9,10,11]`） | seq 5←12（空闲块）、seq 6←11 | 3 块 / 12 | 5 | `[8,9,10,12,3]` |
| 14 | 2 | seq 11（`[8,9,10,11]`） | seq 9←12、seq 10←13（都是空闲块） | 4 块 / 16 | 1 | `[8,9,10,11,12]` |
| 15 | 3 | 无（3 条各要 1 块，刚好够） | — | — | — | — |

**第一条：抢占把"自己算过多少"抹掉了，回来的路径和一条新请求完全一样。** `preempt` 只做三件事：置 WAITING、
`block_manager.deallocate(seq)`、`waiting.appendleft`（`scheduler.py:166-171`）；而 `deallocate` 在释放块的同时
把 `seq.num_cached_tokens` 归零、把 `block_table` 清空（`block_manager.py:188-189`）。于是重新调度时走进的是
`if not seq.block_table` 那条分支（`scheduler.py:83-87`），调 `can_allocate` 拿**整条序列**（prompt+已生成，
这里是 17 token）去索引里做前缀匹配，再由 `allocate` 写回 `num_cached_tokens = num_cached_blocks * block_size`
（`block_manager.py:180`）。所以"恢复"不是恢复，是**重新命中**——命中多少完全看索引此刻还认不认它的块。

**第二条：命中是靠 `allocate` 的 `else` 分支从空闲链表里把块抢回来的。** 受害者回来时池子是空的（所有块都空闲），
它的块 8、9 正躺在空闲链表里，但 `hash_to_block_id` 还指向它们，于是 `allocate` 走
`block.ref_count = 1; free_block_ids.remove(block_id)`（`block_manager.py:173-176`）把块从空闲链表里**摘回来**。
这就是抢占了还能命中的全部机制：块一旦被 `_allocate_block` 真正回收（`popleft` + `_retract_hash` +
`reset`，`block_manager.py:114-121`），哈希条目先被删掉、随后由新主人用自己的前缀重新登记，旧主人的链就断在那一块上。

**第三条：断在哪一块，由"抢占方从头部取走了几块"决定，正好是一格一格的阶梯。** 池 12 时受害者被抢占前空闲为 0，
它释放的 4 块逆序进队尾（`deallocate` 按 block_table 逆序遍历，`block_manager.py:183`），队列变成
`[11,10,9,8]`，两个抢占方各要 1 块，正好把 **11、10** 取走——受害者的第 4、3 块没了，索引里它的前两条链
（`8→`、`9→`）还在，第 3 条指向的 10 已被重新登记成 seq 2 的前缀，于是匹配停在 2 块。池 13 多一个从未用过的块 12，
排在被释放块**前面**，seq 5 拿 12、seq 6 仍要拿 11，只剩第 4 块断掉，命中 3 块。池 14 有两个富余块，两个抢占方都拿富余块，
受害者的 4 块一根链条都没断，回来时命中 4 块、只重算最后 1 个 token。**池 15 起空闲 3 ≥ 需求 3，压根不抢占**——
所以"抢占是否伤及受害者自己的前缀"只在空闲块 < 本步需求时才成问题，而这个窗口正是池子最紧的时候。

**第四条：回来那一步是 prefill 批，不是 decode 续跑。** 直接把 `scheduler.schedule` 包一层记录每步的调度计划，
再次入队那一步是 `is_prefill=True`、`scheduled` = 9 / 5 / 1（对应上表），`num_tokens=17`、
`cached_at_admission` = 8 / 12 / 16。也就是说丢掉的块不是"少写一个 token 然后继续 decode"，而是
**把 17 token 的前 8/12/16 个当已缓存、剩下的当 prompt 重新前填**。受害者从第 5 步等到第 8 步（两个抢占方
`max_tokens=8` 跑完释放），第 9 步才回来；回来后的 `num_cached_tokens` 记为 17 是"8 + 9"或"12 + 5"或"16 + 1"的
算术结果，**17 这个数本身不能证明前缀恢复了**——要证明只能看 `cached_at_admission` 与重算宽度。

caveats：

1. 只有一种形状（13 token prompt、`block_size=4`、3 条并发、`max_num_seqs=3`）；"空闲 0/1/2 → 命中 2/3/4 块"
   是在"释放 4 块、需求 2 块"这一组数字上得到的阶梯，换块数/需求数应当平移，但没有扫。
2. 抢占的受害者是 `self.running.pop()`，即**队列尾**（`scheduler.py:113`）；本节三条同形同长，抢占谁对结论无影响，
   但长短混排时"尾"是不是最该被抢的那条没测。
3. `_requeue_unaccounted`（`scheduler.py:141-164`）走的是和 `preempt` 几乎一样的三步，但不加抢占计数；
   本节只覆盖真抢占，没有覆盖"某步被丢弃后重新入队"的路径（§7.x 未测）。
4. 全部 pc 开；pc 关时 `can_allocate` 直接返回 0（`block_manager.py:143-144`），受害者的 17 个 token 会整段重算——
   这是显然推论，没有实测。
5. `max_model_len=32` 是为了让 12 块池合法（`config.py:103` 要求 ≥ 8 块）；池 12 时 `ml=64` 会直接 `ValueError`，
   本节第一版探针就撞在这上面。
6. 每臂一个新引擎（RSS 跨臂不可比，同 §7.209-§7.226）；探针落
   `/data/home/lucasbai/dsh_output/185331/readmit/{readmit_probe.py,readmit_probe.json,run.log,run2.log}`，
   `run2.log` 是加了 `schedule` 包装（记录 `cached_at_admission` / `scheduled`）的那一版。

### 7.228 哈希索引每个前缀只留**一个**条目，所以同内容的三个块里只有"最后注册的那块"能被命中：让**持有者**先收尾，条目会交棒给 **id 最小**的活孪生（8,9,10 → 0,1,2），接着来的同 prompt 请求便共享 0,1,2；让**非持有者**先收尾，条目一动不动，新请求仍共享 8,9,10——被释放的孪生块在持有者活着时**完全不可达**

§7.226 记录了"同批进队不共享"，§7.227 记录了"抢占后的前缀恢复"，两处都绕不开同一个前提：`hash_to_block_id`
每个前缀哈希只有**一条**记录。3 条同内容请求同批进队时，三个块内容一模一样，索引只能指向其中一个。本节问的是：
持有者与非持有者分别先收尾时，这条记录怎么走？走的路上谁来命中？形状沿用 §7.226：`block_size=4`、池 40、
13 token prompt（3 个满块 + 第 4 块 1 token）、pc 开、`max_num_seqs=4`；A/B/C 同批 `add_request` 后一次 `step()`：

| 请求 | block_table | 各块 `ref` | 块 0/1/2 的 `hash` | 空闲块 |
| --- | --- | --- | --- | --- |
| A（seq 1） | `[0,1,2,3]` | 全 1 | 6392 / 4506 / 9114 | 28 |
| B（seq 2） | `[4,5,6,7]` | 全 1 | 6392 / 4506 / 9114 | |
| C（seq 3） | `[8,9,10,11]` | 全 1 | 6392 / 4506 / 9114 | |

索引是 `6392→8, 4506→9, 9114→10`——指向**最后注册**的 C（`hash_blocks` 在本步 prefill 之后按序登记，
`block_manager.py:207-221`）。三块内容相同、哈希相同，只有 C 的块被索引"认领"，A、B 的块是孪生。

**第一条：持有者先收尾，条目交棒给 id 最小的活孪生。** 让 C 的 `max_tokens=2`（先结束）、A=8、B=6，
C 收尾后索引变成 **`6392→0, 4506→1, 9114→2`**：交棒指向 A 的块，而不是中间孪生 B 的 4、5、6。
`_handoff_hash` 遍历 `self.blocks`（列表下标即块 id）、取**第一个** `ref_count > 0` 的同哈希块
（`block_manager.py:94-97`），所以"最低 id 的活孪生"是这个遍历顺序的直接结果，不是显式排序。
紧接着提交第 4 条同 prompt 请求 D，它拿到的正是 `[0,1,2,12]`：共享 A 的 3 个满块（`ref` 0/1/2 各 +1 → 2），
第 4 块私有——共享照旧止于满块（`can_allocate` 的 `range(num_blocks-1)`）。

**第二条：非持有者先收尾，条目一动不动，被释放的孪生块不可达。** 换成 A 的 `max_tokens=2`（先结束）、
C 最晚，A 收尾后索引仍是 `6392→8, 4506→9, 9114→10`：A 的块 0、1、2 已经回到空闲链表、`hash` 与 `token_ids`
都还在，但 `_handoff_hash` 的第一句守卫 `hash_to_block_id.get(block.hash) != block.block_id` 直接返回
（`block_manager.py:92-93`）——条目还在 C 名下，没有任何东西要交。此时提交 D，拿到的是 `[8,9,10,12]`：
共享的是 C 的块。也就是说，同样内容的两份空闲 KV 躺在池子里，只要持有者还活着，`can_allocate` 就**只能**
看见持有者那一份；孪生块要等持有者收尾（或自己被回收）才会重新变得可达。

**第三条：整轮结束后内容仍然可命中，且命中的是同一批块 id。** 无论走哪一支，全部请求跑完（`free=40`、
所有 `ref=0`）后索引里都留着 3 条 prompt 哈希，外加 2 条解码期才变满的块哈希（见 caveat 3）。再提交第 5 条同
prompt 请求 E：两支分别拿到 `[0,1,2,15]` 与 `[8,9,10,15]`——前 3 块是**从空闲链表里按索引摘回来**的
（`allocate` 的 `else` 分支，`block_manager.py:173-176`），第 4 块新分配。所以"跑完的 prompt 还能被再次命中"
在 3 孪生、错峰收尾的时序下依然成立，前提只是那 3 条索引记录没有被回收路径 `_retract_hash` 删掉
（`block_manager.py:100-112`：只有在交棒失败、且条目仍指向自己时才删）。

caveats：

1. 只有 3 个孪生、一种 prompt 长度（13 token）、一种块大小（4）；"交棒给最低 id"是遍历顺序的结果，
   没有构造"最低 id 的孪生在 `ref_count=0`、次低 id 活着"的形状来验证跳过逻辑（本节第一支里中间孪生 B 活着但 id 更大，
   只证明了取第一个活的）。
2. 没测"持有者与非持有者**同时**收尾"（同一步里多条 `postprocess` 释放）时的交棒次数；本节两支都是错开一步以上。
3. 收尾后索引多出 2 条解码期哈希（`0460→3`/`2534→13` 与 `0460→11`/`2534→14`，两支块 id 不同）：第 4 块在 13 token 时
   只放了 1 个 token，`hash_blocks` 只登记**满块**，所以它要等解码把它填满才登记；而三个孪生的第 4 块内容相同，
   却只有一块拿到 `0460`、另一条 `2534` 属于更靠后的块——这与 §7.226 caveat 3 是同一个不对称，本节仍未归因到具体一行。
4. 全部 pc 开；pc 关时索引为空，本节全部现象都不存在（显然推论，未实测）。
5. 每臂一个新引擎（RSS 跨臂不可比，同 §7.209-§7.227）；探针落
   `/data/home/lucasbai/dsh_output/192028/handoff3/{handoff3_probe.py,handoff3_probe.json,handoff3b_probe.py,handoff3b_probe.json,run.log,runb.log}`，
   `handoff3_probe.py` 是"持有者先收尾"那一支，`handoff3b_probe.py` 是"非持有者先收尾"的对照。

### 7.229 `min_tokens` 只**屏蔽检测**、不保证输出长度：当"有效长度上限"（`min(max_tokens, max_model_len - prompt)`）小于 `min_tokens` 时，窗口永远不可能被满足，`finalize` 把地板从 `len(text)` 降回 **0**，于是同一批 token 既被剪掉、`reason` 还从 `length` 翻成 `stop`——`min_tokens=8` 返回空串 + `stop`，`min_tokens=4` 返回 19 字符 + `length`

`SamplingParams` 只校验 `min_tokens <= max_tokens`（`sampling_params.py:145-146`），但真正决定截断的是
`length_limit = min(params.max_tokens, max_model_len - seq.num_prompt_tokens)`（`scheduler.py:176`）。prompt 足够长时，
这个有效上限可以**小于** `min_tokens`——`min_tokens=8, max_tokens=8` 完全合法，而实际只跑 4 个 token。
在这种状态下 §7.225 那条"窗口内的命中不消失"就反过来了。词表探针的文本沿用 §7.224/§7.225：
20 个 token、90 字符，` capital` 出现在 11 / 41 / 73，token 边界字符长度为 6/7/11/19/22/28/31/…

**第一条：流式阶段一个都不检测。** `min_tokens=8` 只喂 5/6/7 个 token 时，`_floor` 走 `len(ids) < min_tokens`
那条分支返回 `len(text)`（`detokenizer.py:83-92`），`_first_stop(text, floor)` 自然找不到——三步 `frozen_at` 全是
`None`，`emitted` 一直长到 11 字符（第一个 ` capital` 之前的部分）。

| `min_tokens` | 喂入 token | 流式检测 | `finalize` 用的地板 | 文本长度 | `finalize` 后 emitted | 被剪 | 含停止串 | `finished_by_stop` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 8 | 5 | 无 | **0** | 22 | 11 | 是 | 否 | **是** |
| 8 | 6 | 无 | **0** | 28 | 11 | 是 | 否 | **是** |
| 8 | 7 | 无 | **0** | 31 | 11 | 是 | 否 | **是** |
| 4 | 5 | 无 | 19 | 22 | 22 | 否 | **是** | 否 |
| 4 | 6 | 无 | 19 | 28 | 28 | 否 | **是** | 否 |
| 4 | 7 | 无 | 19 | 31 | 31 | 否 | **是** | 否 |

**第二条：同一段文本、同一批 token，只因为 `min_tokens` 跨过 token 数，结果正好相反。** 上表两半的输入文本一字不差
（`n=5/6/7` 逐行对应），差别只有 `min_tokens`：4 时地板是 `decode(ids[:4])` 的公共前缀长度 19，起点在 11 的
` capital` 落在**窗内**，`find(s, 19)` 找不到 → 文本原样返回、`finished_by_stop=False`（这正是 §7.225 的机制）；
8 时地板被 `finalize` 主动降到 **0**（`detokenizer.py:265-274`，注释写明"窗口永远不可能被满足，但仍不该把停止串之后的
文本发给客户端"），于是同一个 ` capital` 被剪在 11 字符处、`finished_by_stop=True`。

**第三条：`finished_by_stop` 会覆盖 `reason`，"长度截断"的请求对外报 `stop`。** 端到端：prompt `The capital of France is`
（5 token），自由续写前 4 个 token 的文本是 `" Paris. The capital"`（19 字符），取 `stop=[" Paris"]`，把
`max_model_len` 压到 9（有效上限 = `min(8, 9-5)` = 4）：

| `min_tokens` | 有效上限 | 完成 token 数 | 是否达到 `min_tokens` | `reason` | 返回文本 |
| --- | --- | --- | --- | --- | --- |
| 8 | 4 | 4 | **否** | **`stop`** | `""`（0 字符） |
| 4 | 4 | 4 | 是 | `length` | `" Paris. The capital"`（19 字符） |

两行是**同一次取样、同一个上限**：`min_tokens=8` 时 `finalize` 用 0 地板、在位置 0 命中 ` Paris` 剪成空串并把
`finished_by_stop` 置 True，而 `generate` 的收尾是 `reason = "stop" if detokenizer.finished_by_stop else ...`
（`llm_engine.py:229`），于是调度器给的 `finish_reason="length"` 被覆盖成 `stop`，客户端看到"0 字符、stop"。
`min_tokens=4` 时长度上限恰好等于窗口，地板 = `decode(ids[:4])` = 全文长度 19，`find(s, 19)` 落空 → 19 字符全留、
`reason` 保持 `length`。所以 `min_tokens` 在这条路径上不是"至少生成 N 个 token"的保证，而是**只在窗口内屏蔽检测**：
窗口一旦被长度上限放弃，它既放行剪切、又把 reason 改写成 `stop`。

**第四条：不配停止串时这条路径是诚实的。** 同一个紧 `max_model_len=17`、13 token prompt、`min_tokens=8` 的引擎级
对照（`max_tokens=8`，无 `stop`）：`finish_reason="length"`、4 个完成 token、`reached_min_tokens=False`，
文本 21 字符原样返回——没有停止串就没有 `finished_by_stop`，`reason` 不会被改写。
另外 `min_tokens=9, max_tokens=8` 仍然被 `ValueError: min_tokens must be in [0, max_tokens]` 拒绝，
说明校验只挡住了"min > max"，挡不住"min > 有效上限"。

caveats：

1. 只测了 `stop` 字符串这一种机制；`stop_token_ids`/`eos` 的裁剪在 `finalize` 里以 `reason in (None, "stop")` 为门槛
   （`detokenizer.py:238-241`），`length` 截断时不会走那条分支，本节没有交叉验证两者同时配置的形状。
2. `finalize` 的 `floor=0` 分支只看 `len(token_ids) < min_tokens`，不看"为什么没到"；本节只构造了
   `max_model_len - prompt` 这一种"到不了"的原因（`max_tokens >= min_tokens` 已被校验排除），
   没有覆盖 `abort()` 提前收尾的请求（§7.x 未测）。
3. 文本只有一种停止串（` capital` / ` Paris`）与一个模型续写；`_holdback` 在这里不起作用（检测被整个屏蔽），
   本节没有把长停止串再叠进来。
4. 端到端只测 `temperature=0.0, ignore_eos=True` 的贪心续写；采样路径下"前 4 个 token 的文本含停止串"不是可复现前提。
5. 每臂一个新引擎（RSS 跨臂不可比，同 §7.209-§7.228）；探针落
   `/data/home/lucasbai/dsh_output/194340/flooropen/{flooropen_probe.py,flooropen_probe.json,flip_probe.py,flip_probe.json}`，
   `flooropen_probe.py` 是词表级对照 + 引擎级"这条路径存在"，`flip_probe.py` 是 reason 翻转的端到端取证。

### 7.230 `min_tokens` 的 ban 是**先于 `top_k`/`top_p` 的整行赋值**，所以它不移除候选、只把排名整体下移：raw top-2 全被 ban 时 `top_k=2` 仍返回 2 个 token（raw 排名 2/3，质量按被放行 logit 归一化）；"先截断后 ban"在同一输入上会剩下 **0 个**有限项。反过来，在全 `-inf` 退化行的兜底里 `top_k`/`top_p` 完全不生效，支撑集是"未 ban 的 15 个 id"

`ModelRunner.prepare_bans`（`model_runner.py:617-660`）把"这一行现在不能抽"的 id 拼成扁平 `(row, id)` 对，
`Sampler.forward` 在**贪心短路之前**、`_apply_top_k` / `_apply_top_p` **之前**用 `index_put` 把这些位置写成 `-inf`
（`sampler.py:126-140`）。顺序是这里唯一重要的事：ban 是"先把位置写成 `-inf`"，不是"从候选集里删掉"，
所以后面所有算子看到的都是一行**已经被 ban 过**的 logits。词表级探针（`vocab=16`，`eos=1`，`stop=7`，
logits 依次 `1 > 7 > 3 > 5 > 9 >` 其余 11 个并列 `-6.0`），每臂 2000 次抽样（贪心臂 1 次、`top_k=1` 臂 50 次）：

**第一条：被 ban 的 argmax 让贪心下移一位，而不是报错。** 无 ban 抽 `eos`（raw 排名 0）；ban `eos` 后抽 id 7（raw 排名 1）；
只 ban `stop`（排名 1）时 `eos` 照旧（排名 0）——ban 是逐 id 赋值，不是"从窗口起点往后连锁排除"。

**第二条：`top_k` 的切点落在被 ban 的行走，所以保留集大小恒为 k，与 ban 掉几个无关。** `top_k=2` 时：

| 臂 | 保留 id（raw 排名） | 观测计数 | 解析概率 |
| --- | --- | --- | --- |
| 无 ban | `eos`(0) / `stop`(1) | 1623 / 377 | 0.8176 / 0.1824 |
| ban 掉 raw top-2 | id 3(2) / id 5(3) | 1626 / 374 | 0.8176 / 0.1824 |
| `top_k=3` + ban raw top-2 | id 3(2) / id 5(3) / id 9(4) | 1529 / 388 / 83 | 0.7856 / 0.1753 / 0.0391 |

前两行概率一样是巧合（相邻 logit 间距都 1.5）；第三行才是关键：**保留集不是均匀的**，质量按被放行的 logit 归一化，
所以"ban 之后 `top_k` 仍取 k 个"不等于"补进来的是等概率的替补"。

**第三条：反事实是 0 个有限项，不是少 2 个。** 同一行 logits 上做算术对照：
`_apply_top_k(raw, 2)` 在**未 ban** 的行上保留 `{eos, stop}`，再把 ban 盖上去，剩 **0 个**有限项
（`finite_entries_left=0`），`softmax` 得到整行 `NaN`；而实际代码因为 ban 在前，保留集是 `{3, 5}`。
这就是 `sampler.py:126-140` 那句注释"removed BEFORE the greedy short-circuit"的实际含义：
把 ban 放在 `top_k` 之后，一个 `top_k=2` 的请求会整行 `-inf`，只能靠退化兜底随机挑一个——那正好把 `top_k` 也一起废掉。

**第四条：`top_k=1` 在被 ban 的行走上仍然确定，但落在 raw 排名 1。** ban `eos` + `top_k=1`，50 次全是 id 7——
`top_k=1` 的语义是"取被 ban 行的最大者"，不是"取全词表最大者"。`top_p` 同理，而且**头部 token 恒被保留**
（`_apply_top_p`：`drop = (cumsum - probs) > top_p`，头 token 的 `cumsum - probs = 0`）：

| `top_p=0.45` 臂 | 保留 | 观测 |
| --- | --- | --- |
| 无 ban | `eos`（p=0.776 已超 0.45） | 2000/2000 |
| ban `eos` | `stop`（p=0.780） | 2000/2000 |
| ban `eos` + `stop` | id 3（p=0.786） | 2000/2000 |

所以 `top_p` 不可能被 ban 弄成空集，它永远保留最好的**被放行** token；能弄空一行的只有 ban 本身覆盖整行。

**第五条：退化兜底里 `top_k`/`top_p` 全部失效，支撑集是"有限 logits"再"去掉被 ban 的"。** 整行 `-inf` 的输入
（合法来源是 §`test_sampler_degenerate_row_fallback` 里 `repetition_penalty=1e-40` 的 fp32 溢出）走
`sampler.py` 的 `degenerate` 分支：`support = isfinite(scaled)` → 计数 0 → `empty` → 兜底用 `allowed = ~blocked`：

| 臂（全 `-inf` 行） | 抽到的不同 id | `top_k=1` 是否被遵守 | `eos` 是否出现 |
| --- | --- | --- | --- |
| 无 ban，`top_k=1` | 16（每个约 50/800） | 否 | 是 |
| ban `eos`，`top_k=1` | **15**（43–61/800） | **否** | **否** |
| ban 全部 16 个 id | 16 | 否 | 是（最后兜底） |

注意第二行：这是一个 `top_k=1` 的请求，兜底却均匀抽了 15 个 id 中的任意一个——因为 `top_k` 作用在同一行全 `-inf` 的
logits 上，切完还是全 `-inf`，兜底不重放 `top_k`/`top_p`。这符合注释写的"fail closed inside the row's own support"，
但代价是**这个 token 可能不在 top_k 里**；它仍然是"未被 ban 的 id"，所以 `min_tokens` 的保证（前 N 个 token 不放
eos/stop）没有被破坏。

**第六条：`prepare_bans` 的窗口与批内逐行。** 一个 8 行混合批（`vocab=16, eos=1`）：

| 行 | `nct` | `min_tokens` | `ignore_eos` | `stop_token_ids` | 结果 |
| --- | --- | --- | --- | --- | --- |
| 0 | 0 | 3 | False | `[7]` | 出 `{1,7}` |
| 1 | 1 | 3 | False | `[7]` | 出 `{1,7}`（`1+1 < 3`） |
| 2 | 2 | 3 | False | `[7]` | **不出**（`2+1 >= 3`，窗口已关） |
| 3 | 0 | 0 | False | `[7]` | **不出**（`min_tokens=0` 无窗口） |
| 4 | 0 | 5 | True | `[]` | **不出**（`ignore_eos` 去掉 eos 后为空） |
| 5 | 0 | 5 | False | `[7, 99, -1]` | 出 `{1,7}`（越界/`-1` 被**过滤**，不是 clamp） |
| 6 | 0 | 5 | False | `0..15` | **不出**（`len(banned) >= vocab_size` 被跳过） |
| 7 | 1 | 5 | False | `[7,7]` | 出 `{1,7}`（重复 id 合成一对） |

扁平对实际是 `[[0,1],[0,7],[1,1],[1,7],[5,1],[5,7],[7,1],[7,7]]`，`rows=[0,1,5,7]`、`ids=[1,7]`。
第 6 行说明**第五条的"ban 覆盖整词表"兜底在窗口路径上到不了**——`prepare_bans` 在行级就把它跳过了，
所以采样器里那个 `fallback` 是纯防御；没有窗口的批（`nct=9/mt=3` + `mt=0`）返回 `(None, None)`，不分配张量。

caveats：

1. 合成词表 16、单一手写 logits；真实 `vocab_size=151936` 下的近似并列（`top_k` 的 tie-fill 分支）没有被走到——
   本节的 `top_k` 切点都落在 5 个互异 logit 之上，11 个并列 `-6.0` 的 id 只作为"被切掉"的背景。
2. 固定 `temperature=1.0`；`-inf / temp` 对任何 `temp > 0` 仍是 `-inf`，但 `temperature<=1e-5` 的贪心分支在
   第四条之外没有单独扫过。
3. 没有和 `repetition_penalty` 叠加：惩罚在 ban **之前**做（`sampler.py:126` 先 penalty 后 ban），
   对被惩罚成 `inf` 再被 ban 成 `-inf` 的 id 应该是幂等的，本探针没有构造这一臂。
4. `min_tokens` 的端到端行为（"前 N 个 token 里不出现 eos/stop"）由既有测试覆盖，本节只测采样器算术，
   没有再跑引擎级对照。
5. 抽样均走全局流（`seeds=None`），2000 次下观测与解析概率差 ≤0.003；`degen_ban_eos_topk1` 的 15 个 id
   在 800 次里是 43–61，均匀性没有做统计检验。
6. 探针落 `/data/home/lucasbai/dsh_output/200533/bansampler/{bansampler_probe.py,bansampler_probe.json}`；
   `ModelRunner.prepare_bans` 用 `Stub` 伪 `self`（只提供 `config.eos/vocab_size` 与 `_to_device`）直接调用，
   没有起引擎，所以本节不产生任何性能数字。

### 7.231 停止**token id** 的裁剪被 `reason` 门控、停止**字符串**的裁剪没有：同一段 7 个 token、同一个 ` press` 标记，`max_tokens=7` 时 reason=`length` → 41 字符**标记文本照发**；`max_tokens=11` 时 reason=`stop` → 35 字符被裁；把同一个标记改写成 stop 字符串，`max_tokens=7` 也裁成 35 且 reason 翻成 `stop`

`Scheduler._finish_reason` 的判定顺序是长度优先（`scheduler.py:176-182`：先比
`num_completion_tokens >= length_limit`，再比 `stop_token_ids`），而它是在 token 已经 append 之后被调用的
（`postprocess` 在 `:200-201` 先 `append_token` 再算 reason）。于是"最后一个允许的 token 恰好是一个配置的
停止 id"这条路径是可达的，且 reason 是 `length` 而不是 `stop`。`IncrementalDetokenizer.finalize` 对 id 的裁剪
要求 `reason in (None, "stop")`（`detokenizer.py:237-263`），对字符串的裁剪没有这个门（`:265-274`）：

| 收尾原因 | 配置形式 | 标记的文本 | `finished_by_stop` | `generate` 报的 reason |
| --- | --- | --- | --- | --- |
| `stop` | `stop_token_ids=[X]` | **裁掉** | 否 | `stop` |
| `length` | `stop_token_ids=[X]` | **照发** | 否 | `length` |
| `stop` | `stop=["<X 的文本>"]` | 裁掉 | 是 | `stop` |
| `length` | `stop=["<X 的文本>"]` | **裁掉** | 是 | **翻成 `stop`** |

也就是说：**同一个标记、同一批 token，只因为"谁先触发"不同，客户端要么看到它、要么看不到它**；
而且"看不见"这件事只对字符串形式无条件成立——id 形式要靠 reason 恰好是 `stop`。

**第一条：词表级三个标记，全部复现。** Qwen3 词表里 `###`=14374、`\n\n`=271、` Paris`=12095 都是单 token，
`base_text = decode(CONT_IDS[:10])` 41 字符，接上该 id 后 44 / 43 / 47 字符：

| 标记 | id 收尾 + `stop` | id 收尾 + `length` | 字符串收尾 + `length` | 字符串收尾 + `stop` | 无任何 stop 配置 + `length` |
| --- | --- | --- | --- | --- | --- |
| `###` | 41，`fbs=False` | **44（`…The###`）** | 41，`fbs=True` | 41，`fbs=True` | 44 |
| `\n\n` | 41，`fbs=False` | **43（`…The\n\n`）** | 41，`fbs=True` | 41，`fbs=True` | 43 |
| ` Paris` | 41，`fbs=False` | **47（`…The Paris`）** | **0**，`fbs=True` | **0**，`fbs=True` | 47 |

第三列的 ` Paris` 行是 0 而不是 41：字符串裁剪扫的是"文本里第一次出现"（`_first_stop`），而 ` Paris` 正是
`base_text` 的第一个字符（`CONT_IDS[0]` 就是 12095），所以整段被剪空——这**不是** bug，是 §7.225 的
`find` 语义；它同时说明两个机制并不等价：**id 裁剪只看 `token_ids[-1]`，字符串裁剪看任意位置**。

**第二条：id 裁剪是"尾 token only"，位置一移开就完全不裁。** 把 `###` 放到倒数第二个（`…###` + ` .`）：
42 字符、`Rome.### .` 原样返回；`\n\n` 41 字符、` Paris` 45 字符同理。所以一个中途出现过的停止 id 不会被
回头清理，只有"最后一个 token"这个位置有意义。

**第三条：`eos` 在 `skip_special_tokens=False` 下会露出来。** `eos=151645` 的可见文本是 `<|im_end|>`：

| 配置 | 文本长度 | 结尾 | `fbs` |
| --- | --- | --- | --- |
| `stop_token_ids=[eos]` + `stop` | 41 | `…Rome. The` | 否 |
| `stop_token_ids=[eos]` + `length` | **51** | **`…The<\|im_end\|>`** | 否 |
| `stop_token_ids=[eos]` + `stop` + `skip_special_tokens=True` | 41 | `…Rome. The` | 否 |

这是同一条 gating 的后果：`max_tokens` 恰好落在 eos 上时，客户端拿到的是聊天模板的结束哨兵原文，
而 `ignore_eos=False` 的请求本来"应该"以 `stop` 收尾。

**第四条：`reason="stop"` 时裁剪在每一个前缀长度上都精确成立。** 对 `n=1..20` 全长扫描
（`stop_token_ids=[14374]`、`reason="stop"`），`finalize` 的结果与 `decode(CONT_IDS[:n])` **逐字符相等 20/20**
——`finalize` 里那段"窗口非前缀稳定就重新解码、再退到公共前缀"的兜底（`detokenizer.py:241-262`）在这条路径上
没有留下标记残渣。

**第五条：端到端确实存在，而且不需要构造停止串。** 贪心 Qwen3-0.6B、prompt
`The history of the printing press begins`，先跑 `max_tokens=24, ignore_eos=True` 得到 24 个 token，取
`k=7`（token 3493，文本 ` press`，前缀 35 字符，` press` 在全文只出现一次）：

| 臂 | `max_tokens` | 完成 token | 报的 reason | 文本 | 是否以 ` press` 结尾 |
| --- | --- | --- | --- | --- | --- |
| `stop_token_ids=[3493]` | **7** | 7 | **`length`** | 41 字符（`…of the printing press`） | **是** |
| `stop_token_ids=[3493]` | 11 | 7 | `stop` | 35 字符（`…of the printing`） | 否 |
| `stop=[" press"]` | **7** | 7 | **`stop`**（翻） | 35 字符 | 否 |

三臂的模型 token 流完全相同（贪心 + 同一 prompt，前 7 个 token 逐位一致），差别只有 `max_tokens` 与
"标记以 id 还是字符串声明"。第一臂就是 `test_sampler` 之外没人测过的那条：**客户端显式用 `stop_token_ids`
要求丢弃 ` press`，但请求正好卡在长度上限上，于是 ` press` 被发了出来**。

caveats：

1. 词表级只用了 3 个单 token 标记（`###`/`\n\n`/` Paris`）+ eos；多 token 的停止序列在 id 路径上不存在
   （id 是单 token 概念），跨 token 的字符串路径见 §7.224/§7.225。
2. 端到端只测了一个 prompt、一种贪心续写、一个 `k`；` press` 之所以被选中是因为它在全文唯一出现，
   其他 k 的臂没有扫。
3. `reason=None`（`abort()` 提前收尾那条路径）落在同一个 `reason in (None,"stop")` 白名单里，本节按代码读它
   会裁，但**没有实测**（`abort` 的 finalize 调用点没有构造）。
4. `min_tokens` 没有和本节叠加：窗口内 prepare_bans 已经把 stop id 挡掉，窗口外才轮到本节，两者不冲突但未合测。
5. 词表级探针 `lengthstop_probe.py` 只起 tokenizer 与 detokenizer，不起引擎；端到端 `engine_probe.py`
   每臂一个新 `LLM`（引擎级 RSS 跨臂不可比，同 §7.209-§7.230），都不产生性能数字。
6. 探针落 `/data/home/lucasbai/dsh_output/203040/lengthstop/{lengthstop_probe.py,lengthstop_probe.json,engine_probe.py,engine_probe.json}`。

### 7.232 第三个"不是 `stop`"的收尾原因 `abort`：`stop_token_ids` 的标记**照发**（44/43/47 字符），`stop=[...]` 的标记**照裁**并把 reason 翻成 `stop`；真正带 `reason="abort"` 的终态只在异步引擎存在，同步 `generate` 遇到它是 `KeyError`

`Scheduler.abort`（`scheduler.py:38-48`）只做三件事：从两个队列里摘掉、`deallocate`、置
`status=FINISHED` + `finish_reason="abort"`。它**自己不 finalize detokenizer**——终态文本由调用方写：

| 调用点 | 传给 `finalize` 的 reason | 客户端最终看到的 reason |
| --- | --- | --- |
| `AsyncLLMEngine._abort_request` → `_finish(state,"abort")`（`async_engine.py:377-384`、`:400-432`） | `"abort"` | `abort` |
| `_process` 里 `finished_by_stop` 抢占（`:456-460`） | 覆写成 `"stop"` | `stop` |
| `LLM.generate` 的停止串抢占（`llm_engine.py:222-226`） | 覆写成 `"stop"` | `stop` |
| `LLM.generate` 的异常回滚（`:186-198`、`:242-256`） | 不写 | 抛异常，无结果 |

`detokenizer.py:237-263` 的 id 裁剪白名单是 `reason in (None,"stop")`，`abort` **不在**里面；`:265-274` 的
字符串裁剪没有这个门。于是 `abort` 这个第三种收尾原因走的是**两套不同的语义**：

**第一条：词表级复现，`id_abort` 与 `id_length` 逐字符相同，`string_abort` 与 `string_stop` 逐字符相同。**
Qwen3 tokenizer、`base_text=decode(CONT_IDS[:10])` 41 字符、`N=10`：

| 标记 | 无 stop 配置 + `abort` | id + `abort` | id + `stop` | id + `length` | 字符串 + `abort` | 字符串 + `stop` |
| --- | --- | --- | --- | --- | --- | --- |
| `###`(14374) | 44 | **44**，`fbs=False` | 41 | 44 | **41**，`fbs=True` | 41，`fbs=True` |
| `\n\n`(271) | 43 | **43**，`fbs=False` | 41 | 43 | **41**，`fbs=True` | 41，`fbs=True` |
| ` Paris`(12095) | 47 | **47**，`fbs=False` | 41 | 47 | **0**，`fbs=True` | 0，`fbs=True` |

也就是说：**同一次取消、同一批 token，只要标记是用 `stop_token_ids` 声明的，客户端就会看到标记原文**
（`…The###`、`…The\n\n`、`…The Paris`）；用 `stop=[...]` 声明的则被剪掉。第三列的 0 还是 §7.231 那条
`_first_stop` 语义（` Paris` 就是 `base_text[0]`），不是 abort 引入的新行为。

**第二条：位置同样只认"尾 token"。** `id + abort` 且标记在倒数第二个（`…###` + ` .`）：`###` 42 字符
（原样 `Rome.### .`）、`\n\n` 41 字符、` Paris` 45 字符——**一个都不裁**。§7.231 的"尾 token only"对
`abort` 完全一样。

**第三条：`eos` 在 `abort` 下也会露出来。** `stop_token_ids=[151645]` + `abort` →
51 字符、`…The<|im_end|>`、`fbs=False`；同配置 + `stop` → 41 字符、`…Rome. The`。
所以"`ignore_eos=False` 的请求不该把结束哨兵发出去"这条性质，在 `length` 和 `abort` 两个 reason 上都不成立。

**第四条：端到端（异步）`abort` 确实存在，而且会**冲刷** `_holdback`。** 合成小模型（`prompt="w1 w2 w3"`，
贪心基线 8 token = `[5,93,100,96,5,5,5,5]`，逐 token 文本 `w5/w93/w100/w96/…`），`abort_after k=3`：

| 臂 | 流式最后一段 | 终态文本 | 终态 token 数 | 终态 reason |
| --- | --- | --- | --- | --- |
| `plain_abort` | 11 字符（`w5 w93 w100`） | **15 字符**（`w5 w93 w100 w96`） | 4 | **`abort`** |
| `stop_id_race`（stop id=100） | 6 字符 | 6 字符（`w5 w93`） | 3 | **`stop`**（abort 抢输） |
| `stop_string_race`（`stop=["w100"]`） | 3 字符 | 7 字符（`w5 w93 `） | 3 | `stop` |
| `holdback_flush`（`stop=["__never_emitted_marker__"]`，holdback 19） | 三次全 `''` | **15 字符** | 4 | `abort` |

第一行是本节的主要端到端事实：**终态文本比最后一条流式 delta 多 4 个字符**。原因是
`IncrementalDetokenizer` 对停止串保留了 `_holdback = max(len(s))-1` 个字符不发（`:275` 附近），
`_finish` 里的 `finalize(..., "abort")` 走 `_commit(..., final=True)` 把尾巴一次性交出去（第四行把它放大到
19 个字符：流式三次全空，终态 15 字符）。客户端如果按"最后一条 delta 之后没有内容"来拼接，会在
`finish_reason="abort"` 的终态上多收到一段——这在 `stop` 路径上不明显（标记被裁掉，尾巴通常是空），
`abort` 路径上就看得见。

**第五条：停止条件**不会**输给 abort——它先落地。** `stop_id_race` / `stop_string_race` 两臂都配了
`abort_after=3`，而第 3 个 token 正好是 100：`_finish_reason`（`scheduler.py:174-185`）在 `append_token`
之后就把 `finished/stop` 定下来了，`_process` 用 `output.finish_reason` finalize，控制面的 `abort`
到达时 `state.finished` 已经是 True，`_abort_request` 直接 return（`:377-379`）。所以"用 abort 取消一个
命中停止 token 的请求"得到的 reason 是 `stop` 而不是 `abort`，两臂的 id/文本也按 `stop` 裁剪（3 token、
6/7 字符）。要拿到 `abort` 终态，取消必须发生在**停止条件尚未命中**的那一步之后。

**第六条：同步 `LLM.generate` 没有 abort 出口，探针注入 abort 得到的是 `KeyError`。** 子类化 `LLM` 在
`step()` 里对第一个存活 seq 调 `abort_request`：`abort()` 把它从 `running` 摘掉，`is_finished()` 随后为真，
`while` 循环在 `results` 里**没有**填过这个 `seq_id`，最后一行
`return [results[seq_id] for seq_id in order]`（`llm_engine.py:257`）抛 `KeyError: 8`。这不是新缺陷，
而是"同步 API 的取消面根本不存在"的直接后果：

- `generate()` 内部只有两处 `abort`：停止串抢占（会把 reason 覆写成 `stop`）和异常回滚（整批 raise）；
- 其余任何 `abort` 都会让被取消的请求从结果里**消失**，而不是带 `reason="abort"` 返回；
- 所以 `finish_reason="abort"` 对同步客户端来说是不可达的终态——文档里若写了它，只在异步路径上成立。

caveats：

1. Part A 用真实 Qwen3 tokenizer + 真实 `IncrementalDetokenizer`，但 `reason` 是直接传进去的字符串，
   没有起引擎；3 个单 token 标记（`###`/`\n\n`/` Paris`）+ eos，多 token 停止串未覆盖。
2. Part B/C 用的是**合成小模型**（临时目录里手搓 config/tokenizer），词表极小、token 76 等 piece 是为
   "让 stop id 恰好落在第 3 步"手工挑的；它不是 Qwen，不能用于任何质量/性能结论。
3. 两个 race 臂是时序敏感的（控制队列在每个 step 顶部 drain），每臂只观测**一次**，没有重复采样；
   "abort 抢输"这一点由代码路径（`state.finished` 提前 return）决定，不依赖这次观测的偶然性。
4. `holdback_flush` 臂的 19 字符 holdback 来自一个人造的 20 字符串停止串，只为放大冲刷量；真实场景
   holdback 通常是 1-3 字符。
5. 没有和 `min_tokens` 叠加（§7.230 的窗口 + 本节的裁剪是两条独立门），也没有测 `_abort_all`/shutdown
   的 reason 字符串。
6. 每个引擎臂一个新 `LLM`/`AsyncLLMEngine`，引擎级 RSS 跨臂不可比（同 §7.209-§7.231），本节**不产生**
   任何性能数字。
7. 探针落 `/data/home/lucasbai/dsh_output/205905/abortdetok/{abort_probe.py,abort_probe.json}`。

### 7.233 "被丢弃的一步"的修复 `_requeue_unaccounted` 只扫 `running`：多个被丢弃的序列按**逆序**回到队首、插到已在排队的请求**前面**（预算紧时旁观者整轮拿不到 token）；它把 `num_cached_tokens` 清零却保留哈希索引，所以"一次重 prefill"在开前缀缓存时只重算 3/11 个 token、关掉时要重算 11/11；`num_preemptions` 不计数

`Scheduler._schedule`（`scheduler.py:67`）第一件事就是 `_requeue_unaccounted()`（`:141-160`）：把 `running` 里
`num_scheduled_tokens != 0` 的序列摘出来，置 `WAITING`/`is_prefill=True`/计数归零/`deallocate`，然后
**`waiting.appendleft`**。单序列的正常修复已有测试（`tests/test_scheduler_unaccounted_step.py`），本节测的是
多序列下这条修复**没有**被测试覆盖的四面：顺序、公平性、观测口径、真实重算量。

**第一条：多个被丢弃的序列按逆序回来，并且插队。** 两个序列 `a`(2 token)/`b`(3 token) 在同一 pass 被 admit，
该 pass 的 `postprocess` 被跳过（= forward 抛异常），下一次 `_schedule`：

| 观测点 | `waiting` 顺序 | `running` 顺序 |
| --- | --- | --- |
| 被丢弃时 | `[]` | `[a, b]` |
| `_requeue_unaccounted()` 之后 | **`[b, a]`** | `[]` |
| 下一次 `schedule()` 返回 | **`[b, a]`** | `[b, a]` |

`appendleft` 是逐个做的，所以"最后进 `running` 的最先回到队首"——修复后的重 prefill 顺序与原始 admit 顺序**相反**。

**第二条：它会插到"已经在排队"的请求前面。** 预算 `max_num_batched_tokens=8`：`d`(8 token) 先被 admit 到
`running` 然后被丢弃；随后 `w`(4 token) 进 `waiting`（在修复之前就在排队）。下个 pass：

| 量 | 值 |
| --- | --- |
| 该 pass 返回的序列 | **只有 `d`** |
| `d.num_scheduled_tokens` | 8（预算吃满） |
| `w.num_scheduled_tokens` | **0** |
| `w` 的状态 | 仍是 `WAITING`，`cached=0`，`blocks=0` |

也就是说：**一次失败的重试可以把它后面所有请求整整推后一个 pass**，而修复点在 `waiting[0]` 上每次都优先；
如果同一个 pass 反复失败（例如 forward 稳定抛出），排在它后面的请求永远拿不到 token。这不是 bug 报告里
的"公平性调优"，而是修复的**明确取舍**（`is_prefill` 重算优先于 FIFO），但没有任何注释/测试把它写成契约。

**第三条：修复是幂等的，且块全部还回去。** 10 token 的序列被丢弃后 `free_blocks 5 → 8`（3 个块全部归还）、
`block_table` 清空、状态 `WAITING`、`num_tokens=10`/`completion=0` 不变；再调一次 `_requeue_unaccounted()`
得到**逐字段相同**的状态，`waiting.count(seq) == 1`（不会重复入队）。

**第四条：`num_preemptions` 不涨。** 丢弃后 0，修复后仍是 0，显式 `preempt()` 才变 1。所以统计里的
`preemptions` **数不到**"因为失败而重排"的扰动，被丢弃的 pass 在 stats 上和正常 pass 没有区别。

**第五条：`num_scheduled_tokens != 0` 不是"有未完成工作"的可靠观测口径。** 修复只扫 `running`，`waiting` 里的
chunked-prefill 头**保留着上一次的陈旧计数**：

| 观测点 | `h`(12 token, 预算 8) 状态 | `scheduled` | `cached` | `blocks` | `free` |
| --- | --- | --- | --- | --- | --- |
| 第一 pass 之后（被丢弃） | `WAITING`（队头） | **8（陈旧）** | 0 | 3 | 5 |
| 再调 `_requeue_unaccounted()` | 同上，**完全没变** | 8 | 0 | 3 | 5 |
| 下一 pass `schedule()` 之后 | 同上 | 8（被重算成同值） | 0 | 3 | 5 |
| 该 pass `postprocess()` 之后 | 同上 | 0 | **8** | 3 | 5 |

第三行的"重算成同值"是关键：prefill 分支对**已有 block_table** 的序列走 `num_tokens - num_cached_tokens`
（`scheduler.py:85-89`），不会重复 `allocate`（`free` 5→5），所以陈旧的 8 被覆盖成正确的 8，不会重复计费；
但任何按 `num_scheduled_tokens > 0` 判断"这个请求还有活没干"的外部观察（stats、日志、测试断言）在
`waiting` 上会误判。

**第六条："一次重 prefill"的真实重算量取决于前缀缓存。** `deallocate` 会把 `num_cached_tokens` **清零**
（`block_manager.py:188`），但 `hash_to_block_id` 里的索引**保留**（2 个块，前后都是 2）。于是重算量由
重新 admit 时的 `can_allocate` 决定：

| 配置 | 派发前 `cached` | 修复后 `cached` | `can_allocate` 命中块 | 重算 token | 占比 |
| --- | --- | --- | --- | --- | --- |
| 前缀缓存开 | 10 | **0** | 2（8 token） | **3** | 3/11 |
| 前缀缓存关 | 10 | **0** | 0 | **11** | 11/11 |

开缓存时 `resume_scheduled=3`（10 token 的 prompt 里只有 8 个 token 落在可共享的整块上，最后一个块永远不共享，
`block_manager.py:149-150`），关缓存时整段 11 个 token 重算。所以文档/注释里"one re-prefill of a sequence
whose output was already lost"这句话在关缓存时就是**整条序列重算**，不是"补最后一块"。

**第七条：丢弃期间引擎仍然是"活的"。** 丢弃后 `is_finished()` 为 `False`（序列还在 `running`），所以 stepping
循环会继续、修复点会被走到；如果选择 `abort` 而不是重试，则是块清空 + `finish_reason='abort'`（终态语义见 §7.232）。

caveats：

1. 全部臂都是 `Scheduler` + 真实 `BlockManager` + `SimpleNamespace` config，**没有模型、没有 forward**；
   "被丢弃的一步"用"不调用 `postprocess`"模拟，这正是 forward 抛异常留下的状态，但真实异常路径（例如
   forward 写了一部分 KV 才抛）没有被走到——那种情况下 `deallocate` 会把已写的块一起丢掉，重算量不变、
   但已花的算力白费，本节没有量化。
2. 块几何固定 `block_size=4`、8 块、预算 8/16、`max_model_len=64`；顺序/插队结论来自 `appendleft` 本身，
   不依赖这些数字，但"重算 3/11"是这组几何下的具体值。
3. 公平性结论只观测了**一个** pass；"持续失败时无限饿死"是从代码路径（重排后总在 `waiting[0]`）推的，
   没有跑 N 轮统计。
4. 没有和 `block_size=1`、preempt+requeue+chunked-prefill 三合一、`_abort_all` 叠加。
5. 探针落 `/data/home/lucasbai/dsh_output/212555/requeue/{requeue_probe.py,requeue_probe.json}`；纯调度器算术，
   不产生任何性能数字。

### 7.234 `kvcache_block_size=1` 是合法配置：每个 token 一块、块表长 = token 数、每步 decode 都要新块；同一段 32-token prompt 的块槽/哈希索引是 `bs=16` 的 11 倍，热 admit 的哈希调用 62 次 vs 2 次，但只要池子够大，记账与按块共享（32/33 命中）全部正确

`BlockManager._needs_new_block`（`block_manager.py:191-198`）用
`len(block_table) < (len(seq) - 1) // block_size + 1` 而不是 `len(seq) % block_size == 1` 推导"要不要开新块"，
注释明确说是为了 `block_size == 1`（那里取模永远是 1）。本节把这条声明变成可复核的数字：调度器+块管理器，
不跑模型。

**第一条：`bs=1` 的记账不变量全部成立。** 10 token prompt 之后连续 12 个 decode 步（每步都真跑
`schedule` + `postprocess`）：

| 量 | `bs=1` | `bs=4` |
| --- | --- | --- |
| `cached == num_tokens - 1` | 12/12 | 12/12 |
| 块表大小 `== ceil(num_tokens / bs)` | 12/12 | 12/12 |
| `_needs_new_block` 为真的步数 | **12/12**（每步都开新块） | 3/12（第 3/7/11 步） |
| 该步块表增长 | 1,1,1,…（每步 +1） | 0,0,1,0,0,0,1,… |

所以 `bs=1` 下块表长度恒等于 token 数（`num_tokens-1` 个已写 KV 的 token + 1 个正在算的），
`hash_blocks` 的 `start/end`（`block_manager.py:211-212`）按 token 走，没有 IndexError，也没有重复计费。

**第二条：同一段 32-token prompt 的几何开销随 `bs` 线性下降。**

| `bs` | `num_blocks` | 块表 | 哈希索引条目 | 预填后剩余块 | 预填 `hash_blocks` 调用次数 |
| --- | --- | --- | --- | --- | --- |
| 1 | **33** | 32 | **32** | 480 | **32** |
| 2 | 17 | 16 | 16 | 496 | 16 |
| 4 | 9 | 8 | 8 | 504 | 8 |
| 8 | 5 | 4 | 4 | 508 | 4 |
| 16 | 3 | 2 | 2 | 510 | 2 |

（池子 512 块。）`bs=1` 的块槽是 `bs=16` 的 **11 倍**、哈希索引是 **16 倍**、`hash_blocks` 的调用次数是 16 倍
——每次调用的内部工作量只有 1 个 token，所以总 token 哈希量相同，多出来的是**per-block 调用/表项开销**。
`num_kvcache_blocks` 在 `bs=1` 下直接等于"最多能跑多少 token"，2048 上下文就要 2048 块。

**第三条：admission 的哈希成本取决于"冷/热"，而不是块大小。**

| `bs` | 冷 admit（空索引） | 热 admit（同 prompt 第二次） | 第二次预填的 `hash_blocks` 调用 | 第二次 `can_allocate` 命中块 |
| --- | --- | --- | --- | --- |
| 1 | **1** | **62** | 1 | **32 / 33** |
| 2 | 1 | 30 | 1 | 16 / 17 |
| 4 | 1 | 14 | 1 | 8 / 9 |
| 8 | 1 | 6 | 1 | 4 / 5 |
| 16 | 1 | 2 | 1 | 2 / 3 |

冷 admit 恒为 1 次：`can_allocate` 在第一个未命中处 `break`（`block_manager.py:154`）。热 admit 是
`2 × (num_blocks - 1)`：`can_allocate` 逐块重算前缀哈希链（`:150-156`）+ `allocate` 对每个命中块**再算一遍**
（`:166-169`），`bs=1` 下就是 62 次对 1-token 块的单 token 哈希。命中上限是 `num_blocks - 1`（最后一个块永远不共享，
`:149-150`），所以 `bs=1` 的前缀复用粒度最细：32-token prompt 能命中 32 块，只有最后 1 块要重算。

**第四条：池子太小时 `bs=1` 的拒绝信息会显式暴露块大小。** 4 块池子 + 8-token prompt：

```
KV cache is too small to run a single sequence: 4 total blocks x 1 tokens, sequence 11 needs 8 blocks
(raise num_kvcache_blocks or lower max_model_len)
```

`can_allocate` 返回 `-1`、prefill 分支 `break`、`schedule()` 抛 `RuntimeError`（`scheduler.py:127-135`）。
`bs=1` 下"能不能跑"等价于"池子块数 ≥ 序列长度"，这条错误是唯一的提示。

**第五条：10-token 相同 prompt 的共享是满格。** `can_allocate` 返回 9（`num_blocks-1`），第二次请求的块表 10、
`free_blocks` 只从 54 降到 53（10 块里 9 块是 `ref_count>1` 的共享块，只有第 10 个 token 需要新块），
哈希索引条目保持 10（不新增）。

caveats：

1. 全部臂都是 `Scheduler` + 真实 `BlockManager` + `SimpleNamespace` config，**没有模型/forward/KV 张量**：
   "块表大小""命中块数""哈希调用次数"是记账事实，不是显存占用或吞吐测量。
2. 块几何固定 512 块（除第四节 4 块）、prompt 32 token（除第一/五节 10 token 与 256 token 的长序列臂）；
   `bs=1` 的 256-token 长序列臂只验证了块表 256、`cached=256`、哈希索引 256，没有跑 decode。
3. 哈希调用计数是给 `BlockManager.compute_hash` 打的类级计数器（`classmethod` 包装），只数**调用次数**，
   没有区分每次哈希的 token 数（`bs=1` 每次 1 个 token、`bs=16` 每次 16 个），所以"62 vs 2"不是工作量之比，
   而是调用/表项开销之比。
4. 没有测 `bs=1` 与 chunked prefill、preempt、`_requeue_unaccounted`（§7.233）的叠加；也没有测
   `enable_prefix_caching=False` 时的 `bs=1`（那种配置下块表仍是每 token 一项，但没有索引可复用）。
5. 探针落 `/data/home/lucasbai/dsh_output/214758/bs1/{bs1_probe.py,bs1_probe.json}`；纯调度器算术，
   不产生任何性能数字。

### 7.235 把 `kvcache_block_size=1` 放进那三条"异步"路径：chunk 切分与 `bs=4` 逐字相同（4/4/2、3 步），但 admission 仍要一次占满整段 prompt（33-token prompt + 12 块池子直接 `RuntimeError`）；池子等于 prompt 长度时第一个 decode 就抛"too small to run a single sequence"，而 `bs=4` 的同样 10 块能同时装下两个请求

§7.234 的量法都是"一步把 prompt 吃完"，caveat 4 明说没测 `bs=1` 与 chunked prefill / preempt /
`_requeue_unaccounted` 的叠加。这一节把它们叠起来，仍然只用 `Scheduler` + 真实 `BlockManager`（无模型、
无 forward），量的是记账、块需求与重算代价。

**第一条：chunk 的切分只由 `max_num_batched_tokens` 决定，与块大小无关；同一条 10-token prompt、预算 4，
`bs=1` 与 `bs=4` 都是 4/4/2 三段、3 步吃完。**

| `bs` | 每步 `scheduled` | `cached` 轨迹 | admission 时的块表 | 池子剩余（512 块） | 预填 `hash_blocks` 调用 | 预填哈希块数 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 4 / 4 / 2 | 0→4→8→10 | **10** | 502 | 3 | **10**（4+4+2） |
| 4 | 4 / 4 / 2 | 0→4→8→10 | **3** | 509 | 3 | **2**（1+1+0） |

切分点一模一样（`scheduler.py:85-96` 的 `remaining` 与 `scheduled_seqs` 门控），差别在 admission：
`can_allocate`/`allocate`（`block_manager.py:141-180`）在**第一次** schedule 就按 `seq.num_blocks` 把整段 prompt
的块全部分配掉，`chunk` 只切 token 预算、不动块预算。所以 `bs=1` 下"分块预填"占用的池子从一开始就是
10 块（整段 prompt），`bs=4` 是 3 块。哈希侧同理：`hash_blocks` 每次调用哈希"本步跨过的块"
（`block_manager.py:211-212`），`bs=1` 是每步 4/4/2 个 token 各成一个块，`bs=4` 只在第 4/8 个 token 处闭合块
（最后一次 `end == start`、哈希 0 块）。

**第二条：chunked prefill 不能降低 admission 的块需求——33-token prompt 在 12 块池子里，`bs=1` 被直接拒绝，
`bs=4` 照常分块预填。**

| `bs` | `seq.num_blocks` | `can_allocate` | 结果 | 第一步 | 池子剩余 |
| --- | --- | --- | --- | --- | --- |
| 1 | **33** | **-1** | `RuntimeError: KV cache is too small to run a single sequence: 12 total blocks x 1 tokens, sequence 2 needs 33 blocks (raise num_kvcache_blocks or lower max_model_len)` | 无 | — |
| 4 | 9 | 0 | 准入，`scheduled=[4]`、块表 9 | 4 token | 3 |

预算 4 只意味着"这一步只算 4 个 token"，不意味着"只要 4 块的池子"：`can_allocate` 比较的是
`seq.num_blocks`（`block_manager.py:151-159`），`bs=1` 下它就是 33。这一条是 §7.234 "能不能跑等价于池子块数
≥ 序列长度" 的**动态版本**：不是只有超长 prompt 会撞上，`max_num_batched_tokens` 再小也救不了。

**第三条：`bs=1` 在 decode 阶段更早触发抢占，但被抢占的序列能靠自己的哈希索引少重算。**

`bs=1` / `bs=4`，池子 8 块、两条 4-token prompt、预算 2（每条 prompt 分两段预填）、`max_tokens=2`：

| `bs` | 步数 | 首次抢占步 | `num_preemptions` | `hash_blocks` 调用（a/b） | 哈希块数（a/b） | 结局 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 6 | 第 4 步 | **1** | 3 / 3 | **5 / 6** | a 先 decode，b 被抢占后重 prefill |
| 4 | 5 | — | 0 | 3 / 3 | 1 / 1 | 两条同一 decode 步完成 |

`bs=1` 第 4 步：`a` 的 `num_tokens` 已 6（4 prompt + 预填补上的第 1 个 token），块表 5、`free=0`，
`can_append` 要求第 6 块（`_needs_new_block`，`block_manager.py:191-198`）失败 → decode 分支
`preempt(self.running.pop())`（`scheduler.py:107-113`）把 `b` 退回 waiting，`b` 的 4 块被释放。
`b` 重新准入时 `can_allocate` 命中 3 块（`num_blocks-1 = 4`，最后一个块不共享），`cached=3`、
`num_tokens=5`，于是只重算 2 个 token——`bs=1` 的"一次重 prefill"被前缀缓存削成"重算尾部"。
整轮 `bs=1` 哈希 11 块 vs `bs=4` 2 块，多出来的是每 token 一块的 per-block 开销。

**第四条：池子刚好等于 prompt 长度时，`bs=1` 在第一个 decode 步抛致命错误；同样 10 块，`bs=4` 能同时跑两条。**

两条 10-token prompt、`max_tokens=2`、预算 1024：

| `bs` | 池子 | 两条同时准入 | 步数 | 抢占 | 结果 |
| --- | --- | --- | --- | --- | --- |
| 1 | 10 | 否（只有 a） | 1 | 1 | **`RuntimeError: 10 total blocks x 1 tokens, sequence 15 needs 11 blocks`** |
| 1 | 11 | 否 | 4 | 0 | 跑完（a 的两步 decode 用掉第 11 块，结束后 b 再准入） |
| 1 | 12 | 否 | 4 | 0 | 跑完，a 结束释放 12 块给 b |
| 4 | 10 | **是** | 2 | 0 | 两条都跑完（各 3 块，预填后 `free=4`） |

池子 10 那格：`a` 预填完占满 10 块，`postprocess` 补上第 1 个 token 后 `num_tokens=11`，decode 需要第 11 块；
`while not can_append` 里 `running` 已空 → `preempt(seq)` 释放 `a` 自己 → `scheduled_seqs` 仍空 →
`scheduler.py:127-135` 抛"too small to run a single sequence"。注意这不是"池子太小以至于连一条都跑不了"
（10 块刚好装下 prompt），而是"**生成的第 1 个 token 没有块可放**"被报成同一条致命错误。
`bs=1` 的经验边界是 `池子 ≥ prompt 长度 + max_tokens - 1`（10+2 需要 11 块），`bs=4` 是
`ceil((prompt+max_tokens)/4)` 每序列、10 块能装两条。

**第五条：`_requeue_unaccounted` 在 `bs=1` 下只对 `running` 有意义；分块预填的队头还停在 `waiting`，
被丢弃的一步只是把 `num_scheduled_tokens` 覆盖掉，数据没有损失。**

`bs=1`、预算 3、9-token prompt：

| 观测点 | 值 |
| --- | --- |
| 第一段 schedule 后 | `status=WAITING`、`scheduled=3`、`cached=0`、块表 **9**（整段预分配）、仍在 `waiting` |
| 是否被当成 `running` | 否（`counted_as_running=false`） |
| 丢掉这一步后重新 schedule | 仍是 3 token，`cached=0`、块表 9 不变 |
| 队列里有第二条（9-token）时 | 队头 `a` 占掉预算，`b` 本轮**不准入**、块表 0，`free=55`（池子 64） |

`_requeue_unaccounted`（`scheduler.py:141-160`）遍历的是 `running`，而 `bs=1` 的分块队头在 `cached < num_tokens`
时根本没被 `popleft()` 进 `running`（`scheduler.py:97-99`），所以"丢步"对它等价于"这一步没发生"，
下一轮重算同一个 `remaining` 即可。真正会进 `running` 的是 decode 步被丢弃的序列，那条路径的代价是：

| 配置 | 重准入后 `cached` | 重算 token | 重算哈希块 |
| --- | --- | --- | --- |
| `bs=1` + 前缀缓存 | 5 / 6 | **1** | 1 |
| `bs=1` 无前缀缓存 | 0 | **6** | 6 |
| `bs=4` + 前缀缓存 | 4 / 6 | 2 | 0（块已闭合） |
| `bs=4` 无前缀缓存 | 0 | 6 | 1（`hash_blocks` 一次哈希整块） |

（5 个已写 KV 的 token、1 个待算 token；`bs=1` 的 `num_blocks-1=5` 全命中，`bs=4` 只命中 1 块。）
关掉前缀缓存时 `bs=1` 要重算 6 个 token、6 次 per-token 哈希，`bs=4` 只要 1 次整块哈希——这是
"丢一步"在两种块大小下的真实代价差。

caveats：

1. 全部臂都是 `Scheduler` + 真实 `BlockManager` + `SimpleNamespace` config，**没有模型/forward/KV 张量**：
   步数、块数、`hash_blocks` 调用数是记账事实，不是吞吐或显存测量。
2. 第一/二条的 prompt 是 10 / 33 token，池子 512 / 12 块；第三条池子 8 块、两条 4-token prompt、预算 2；
   第四条池子 10/11/12 块、`max_tokens=2`——所有"需要多少块"的结论都绑定这些固定几何，
   换成别的 `max_tokens` 只是把 `prompt + max_tokens - 1` 平移。
3. 第五条的"重算 token 数"来自 `cached_after_readmit` 与 `num_tokens` 之差，是调度器记账；
   `hash_blocks` 的块数是按 `(cached+scheduled)//bs - cached//bs` 计算的，没有把 `allocate` 内部的
   重算前缀哈希链（`block_manager.py:166-169`）算进"重算代价"，那一项已在 §7.234 第三条单独量过。
4. 没有测 `bs=1` 与前缀缓存**跨请求**共享叠加抢占的组合（第三条的重用是序列自己的哈希）；
   也没有测 `bs=1` 下的 chunk 超出 `max_model_len` 的截断路径。
5. 探针落 `/data/home/lucasbai/dsh_output/221155/bs1chunk/{bs1_probe.py,bs1_probe.json}`；
   纯调度器/块管理器算术，不产生任何性能数字，也不进任何门禁。

### 7.236 多条 `stop` 字符串：`_holdback` 取**最长**那条减一（一条 32 字符的标记让 3 字符标记的整段流式输出延后 31 字符、解冻时一次吐出 31 字符），`_first_stop` 取**最早位置**而不是最长匹配，`min_tokens` 窗口只挡字符串、不挡 stop id

前几节（§7.231/§7.232）都是一个 `stop` 标记。实际调用方经常同时传好几个（"停在这里，或那里，或文末标记"），
而实现里三处都按"集合"处理：`_holdback = max(len(s) for s in stop) - 1`（`detokenizer.py:60`）、
`_first_stop` 对每条取 `find` 再取 `min`（`:126-128`）、`_floor` 只被字符串停止用（`:71-114`）。
这一节把这三条分别量出来，仍然只到 detokenizer 层（真实 Qwen3 tokenizer、固定 token 前缀、逐 token `update`）。

**第一条：`_holdback` 由最长的那条决定，所以一条长标记会改变**短标记**的流式形状，尽管最终文本完全一样。**

同一段 13 个 token（12 个内容 token + `###`），`stop=["###"]` vs `stop=["###", " [END OF DOCUMENT AND MORE TEXT]"]`：

| 观测点 | 只有 `###`（holdback 2） | 两条（holdback **31**） |
| --- | --- | --- |
| 首个非空 delta 出现在第几个 token | 第 **1** 个 | 第 **8** 个 |
| 第 1–7 个 token 的已发长度 | 4 / 5 / 9 / 17 / 20 / 26 / 29 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| 第 11 个 token 后已发长度 | 47 | **18** |
| 第 12 个 token 后已发长度 | 50 | **21** |
| 解冻那一跳（第 13 个 token） | 50→52，**+2** | 21→52，**+31** |
| 最终文本 / 长度 / `finished_by_stop` | 52 字符 / 52 / True | **同一段 52 字符** / 52 / True |

两条臂的 `emitted` 逐字相同（`short_arms_same_text=true`），差别只在**什么时候**给客户端：
`_safe_prefix`（`:130-143`）在每次 `update` 末尾砍掉 `_holdback` 个字符，而 `_holdback` 只看最长标记。
短标记命中时走的是 `_emit(self._text[:index])`（`:203-207`），**不经过** `_safe_prefix`，所以积压的 31 字符
在解冻瞬间一起发出。对首 token 延迟敏感的流式调用方，一条为"文末标记"准备的长字符串会顺带拖慢所有普通请求。

**第二条：`min_tokens` 的保护区边界正好是"第 `min_tokens` 个 token 已经算进去"。**

token 序列 = `CONT[:8]`（8 个内容 token）+ `###`（第 9 个）+ 6 个内容 token + 长标记（第 23 个 token 结束），
`stop=["###", LONG]`，长标记起点在文本第 64 字符、`###` 在第 36 字符：

| `min_tokens` | 流式解冻于第几个 token | 产出长度 | 裁在哪 | `finished_by_stop` |
| --- | --- | --- | --- | --- |
| 0 | 9 | 36 | `###`（第 36 字符） | True |
| 8 | 9 | 36 | `###` | True |
| **9** | 23 | **64** | 长标记 | True |
| 10 | 23 | 64 | 长标记 | True |
| 12 | 23 | 64 | 长标记 | True |

`min_tokens=9` 的 `floor` 是 `decode(前 9 个 token)` 的长度，而这 9 个 token **包含** `###`，所以保护区
把它整段盖住；`min_tokens=8` 的保护区止于第 8 个 token，`###` 落在窗外，照裁。`_floor` 的注释说得很清楚：
从 floor **开始**搜而不是"找最早匹配再拒绝"，这样窗内的匹配不会遮住窗外合法的匹配——上表 `min_tokens=9`
那一行就是"窗内 `###` 被跳过、窗外长标记被采用"的实例，产出 64 字符里含 `###` 文本。

**第三条：`_first_stop` 是"位置最早"，不是"匹配最长"。**

| 停止集合 | 文本里的位置 | 实际裁点 | 说明 |
| --- | --- | --- | --- |
| `["of Italy", "Italy"]` | 20 / 23 | **20** | 长的先出现 → 裁在长的那条 |
| `["Italy is", "is Rome"]` | 23 / 29 | **23** | 早的赢，与长度无关 |
| `["###", "#####"]`（文本含 `#####`） | 36 / 36 | **36** | 同起点 → 裁点相同，holdback 变 4（`5-1`） |
| `["###", "### END"]`（`### END` 不在文本里） | 36 / — | **36** | 只有一条命中 |
| `["###", LONG]`（`###`@36、长标记@55） | 36 / 55 | **36** | 早的短标记赢，不是"等长标记" |

实现是 `min(p for p in (text.find(s, floor) for s in stop if s) if p >= 0)`（`:126-128`），
天然给出"最早位置"。所以"更长的标记更具体、应优先"这种期望在这里不成立：只要短标记起点更早，
请求就在那里停，后面更长的标记根本不会出现。`holdback` 仍然按最长那条算（第 4 行），
于是"同起点、更长的标记"唯一可观察的差别是流式延迟（2 → 4 字符），不是裁点。

**第四条：长 `holdback` 不影响 `finalize`，stop **id** 的裁剪照常；但字符串裁剪不按 `reason` 门控。**

内容 12 个 token（52 字符）+ `###`（stop id `14374`），`stop_token_ids=[14374]`，
`stop` 里放一条永不出现的 32 字符长标记：

| `reason` | `stop` 集合 | 产出长度 | `finished_by_stop` | 说明 |
| --- | --- | --- | --- | --- |
| `stop` | 只有长标记 | **52** | False | id 裁剪生效，标记文本没泄漏 |
| `stop` | 长标记 + `###` | 52 | False | 同上（id 先裁，之后文本里已无 `###`） |
| `length` | 只有长标记 | 55 | False | length 收尾保留标记文本（§7.231 的规则） |
| `length` | 长标记 + `###` | **52** | **True** | 字符串裁剪**不看 reason**，length 收尾也被裁 |
| `abort` | 只有长标记 | 55 | False | abort 同 length |
| `abort` | 长标记 + `###` | **52** | **True** | 同上：字符串路径把 abort 也裁了并翻 `fbs` |

`finalize` 先把 `token_ids` 全量提交（`_commit(..., final=True)`），`_holdback` 不再起作用——它是
`_safe_prefix` 的参数，只影响 `update` 的增量。所以"长标记把 buffer 拖住"不会让 id 裁剪失效：52 字符就是
`decode(前 12 个 token)` 的完整内容。第五、六行则是 §7.231/§7.232 那条"字符串裁剪缺门控"的复现：
同一个 `###`，写成 id 时 `abort` 保留（55），写成字符串时 `abort` 也裁（52 且 `fbs=True`）。

**第五条：`length` 收尾时，长标记的**半截前缀**不会被误判成停止，整段文本照发。**

| 序列 | 完整解码长度 | 产出长度 | `finished_by_stop` |
| --- | --- | --- | --- |
| 内容 + 长标记的前 3 个 token（`" [END OF"`，半截） | 44 | **44** | **False** |
| 内容 + 完整长标记 | 68 | **36** | **True**（字符串裁剪不门控） |
| 内容 + `###` | 39 | **36** | **True**（同上） |

半截前缀那一行证明 `_holdback` 只是"先不发"，不是"半匹配就停"：`_first_stop` 要求完整子串，
`finalize` 也不做部分匹配，所以长标记没写完时全部文本都发出（`text_matches_full_decode=true`）。
完整标记在 `length` 收尾时被裁（36/68）纯属第四条那个缺门控的字符串裁剪，与 holdback 无关。

**第六条：文本比 `holdback` 还短时，流式一个字符都不发，`finalize` 一次补齐。**

4 个 token（19 字符）+ holdback 31：每个 `update` 的 delta 都是空串，`finalize` 后 `emitted` 是完整 19 字符
（`text_matches_decoded=true`），`reason="stop"` 与 `"length"` 结果相同。没有丢字，但流式客户端在整个
请求期间看到的是"静默到最后一次性收到全文"。

caveats：

1. 全部是 `IncrementalDetokenizer` 层，真实 Qwen3 tokenizer，**没有引擎/调度器**：`min_tokens` 的
   token 计数用的是手工拼的 token 列表，不是真实的 `num_completion_tokens`；`reason` 是手工传的。
2. 内容固定为 `CONT` 前缀的若干 token，标记是 `###`（id 14374）、`" [END OF DOCUMENT AND MORE TEXT]"`
   （8 个 token、32 字符）与 `" [STOP HERE PLEASE]"`；换成别的文本时"位置 36/55/64"这类绝对值会变，
   但"最早位置赢""holdback 取最长"这两条与内容无关。
3. `min_tokens` 的边界结论（9 保护、8 不保护）依赖"`###` 是第 9 个 token"；这测的是 `_floor` 的
   `len(token_ids) >= min_tokens` 与"前缀解码包含标记"的关系，不是通用常数。
4. 逐 token `update` 是"每次把前缀再喂一遍"的调用方式，真实引擎每步只喂一次新前缀，但
   `_holdback`/`_first_stop`/`_floor` 的判定与喂法无关；`emitted_len_per_token` 里的滞后长度因此是
   "如果客户端每 token 收一次"的延迟，不是端到端 ITL。
5. 没测 `stop` 里出现空串、纯空白串，也没测与 `abort`/`min_tokens` 同时命中的真实引擎路径（那需要
   异步引擎与模型）；探针落 `/data/home/lucasbai/dsh_output/223802/multistop/{multistop_probe.py,multistop_probe.json}`，
   本节不产生任何性能数字。
### 7.237 关停（`shutdown()`）不是错误：worker 的 `finally` 用 `_abort_all("abort")` 把在飞/排队请求逐条 `_finish` 成**正常终态**（`finish_reason="abort"`、`usage.completion_tokens` 与 `token_ids` 一致、文本由 `finalize(reason="abort")` 产出并冲刷停止串 holdback），只有还没开始迭代的 `generate()` 会在第一次 `__anext__` 抛 `RuntimeError("engine has been shut down")`；停止 id 的裁剪分支在引擎路径上**不可达**，停止串的裁剪不门控 `abort`，所以关停时"已发出的文本可能在终态被裁短"

`AsyncLLMEngine.shutdown()`（`async_engine.py:258-275`）先在调用线程置 `_shutdown`，再把 `("shutdown", None)`
塞进控制队列，然后 `join(30)` 等 worker 线程退出，最后清空控制队列。worker 的收尾是 `_engine_loop` 的
`finally`（`:311-321`）：`_fail_pending()` → `_abort_all("abort")` → `engine.exit()`。关键在于前两步的分工：
`_fail_pending()` 在**没有 fatal** 时第一行就 `return`（`:170-174`，它只服务崩溃路径），所以干净关停
完全由 `_abort_all("abort")`（`:385-388`）负责——遍历 `self._requests` 里所有未完成的请求，逐条调
`_finish(state, "abort")`（`:400-432`）。`_finish` 对**已有 `seq`** 的请求走
`detokenizer.finalize(seq.completion_token_ids, reason)`，对**没有 `seq`** 的请求给空结果。

也就是说：客户端在关停时看到的不是异常，而是一条和 `abort()` 完全相同形状的终态。下面用 8 个臂把这件事
的每个面量出来（合成小模型 + 真实 `AsyncLLMEngine`，`max_model_len=128`、`max_num_seqs=4`、贪心解码）。

**第一条：在飞请求拿到的是终态，不是异常；终态里的 `text`/`token_ids`/`usage` 三者自洽。**

| 臂 | 关停前已收 delta | 终态 `reason` | 终态文本长 | `len(token_ids)` | `usage`(completion/prompt) | `text == decode(ids)` |
| --- | --- | --- | --- | --- | --- | --- |
| `mid_stream_k3`（无停止配置） | 3（2/6/11 字符） | **abort** | 15 | 4 | 4 / 3 | **True** |
| `holdback_k2`（停止串 holdback 23） | 2（两次都是空串） | **abort** | 11 | 3 | 3 / 3 | **True** |
| `stop_id_min_tokens_k4`（停止 id + `min_tokens=8`） | 4（2/6/10/15） | **abort** | 19 | 5 | 5 / 3 | **True** |
| `queued_pair` A（`running` 中） | 37 | **abort** | 136 | 37 | 37 / 3 | **True** |
| `queued_pair` B（`waiting` 中） | 0 | **abort** | **0** | **0** | 0 / 4 | True（空串） |
| `submit_then_shutdown`（第一个 `__anext__` 正挂起） | 0 | **abort** | **0** | **0** | 0 / 3 | True（空串） |

六臂都是**恰好一条** `finished=True` 的输出（`n_terminal=1`），没有一条抛异常；终态之后迭代器正常结束。
流式 delta 的 `finish_reason` 全是 `None`——`reason` 只出现在终态那一块。关停后线程 `thread_alive=false`、
`is_fatal=false`、`active_requests=0`、`inbound_qsize=0`、`control_qsize=0`。

**第二条：已经排队、但一个 token 都没 step 的请求得到"空终态"，不是异常，也不是从结果里消失。**
`max_num_seqs=1`，A 占住唯一的槽：关停瞬间 `stats()` 是 `running=1, waiting=1, kv_cache_usage=0.1562,
num_free_kvcache_blocks=54, active_requests=2`。A 收 37 条 delta 后拿到 136 字符的 abort 终态；B（prompt
4 token）拿到的第一条输出就已经是 `finished=True` 的 `reason="abort"`，`text=""`、`token_ids=[]`、
`usage=(0 completion, 4 prompt)`、`prompt_token_ids` 保留 4 个。`submit_then_shutdown` 臂形状相同，只是
prompt 3 token——它的终态也带 `prompt_token_ids`（3 个），说明关停落地前 worker 已经把它 `_submit` 进引擎
（`seq` 已存在，只是还没 step），走的是 `_finish` 的**有 seq** 分支而不是 `seq is None` 的空 `prompt_token_ids`
分支。后者本轮**没有命中**：要命中得让关停在 `_drain_requests` 之前赢下 `submit`，没有可控手法。

**第三条：终态文本来自 `finalize(reason="abort")`，停止串 holdback 被一次补齐；最后一条 delta 与终态之间
还可能夹着一条增量。**
`holdback_k2` 声明 24 字符的永不匹配停止串 `"__never_emitted_marker__"`，`_holdback=23`，所以前两次
delta 都是空串；关停后终态一次发出 **11 字符**（`w5 w93 w100`，+11），`text==decode(3 个 id)`。这是
§7.232 在 `abort()` 上量到的"冲刷 holdback"，本节证明 `shutdown()` 走的是同一条 `_finish` 路径。
`mid_stream_k3` 的增长是 +4：那不是 holdback，而是**第 4 个 token 的未 finalize delta 在终态之前到达**
（探针把它记进 `anomalies`，文本 `w5 w93 w100 w96`）。所以"最后看到的 delta 长度"与"终态长度"之间
既可能是 0（`after_finish` 之外的 `stop` 终态），也可能是一整条 delta 或一整段 holdback——客户端不能拿
delta 长度推断终态长度。

**第四条：停止 id 与停止串在关停终态上的不对称，以及 id 分支的"引擎内不可达"。**
先在 `IncrementalDetokenizer` 层把三种声明形式 × 两种 `reason` 摊开（`min_tokens=8`，3 个 token
`[5, 93, 100]`，标记是第 3 个 token `w100`）：

| 声明形式 | `reason="abort"`（关停走这条） | `reason="stop"` |
| --- | --- | --- |
| `stop_token_ids=[100]` | **11** 字符 `w5 w93 w100`（不裁） | **6** 字符 `w5 w93`（裁掉） |
| `stop=["w100"]` | **7** 字符 `w5 w93 `（裁掉，`finished_by_stop=True`） | 7 字符 `w5 w93 `（同左） |

`finalize` 的停止 id 裁剪被 `reason in (None, "stop")` 门控，所以 `abort` 保留；停止串裁剪没有门控，
所以 `abort` 也裁、并顺手把 `finished_by_stop` 翻成 `True`（而客户端被告知的是 `abort`）。
但**引擎请求走不到"abort + 停止 id 在文本里"这一格**：如果该 token 被采到，`Scheduler` 在
`_finish_reason` 里就把请求以 `"stop"` 收尾；如果它落在 `min_tokens` 窗口内，`model_runner.py:628-646`
的 `banned` 又把 `stop_token_ids`（和 eos）从 logits 里屏蔽掉。`stop_id_min_tokens_k4` 臂实测到这一点：
同一条 prompt 的贪心序列是 `w5 w93 w100 w96`，加了 `stop_token_ids=[100] + min_tokens=8` 之后变成
`w5 w93 w97 w110 w93`——第 3 个 token 从 100 变成 97，声明成停止 id 的 token 在窗口内根本不会被采样。
所以停止串裁剪是**可达**的、停止 id 裁剪在引擎路径上**不可达**；两者的不对称只在 detokenizer 的直接调用里可观。

**第五条：关停后的引擎是可预期的：幂等、非 fatal、拒绝新请求、不给已完成的请求补发终态。**

| 观测 | 值 |
| --- | --- |
| 空闲引擎 `shutdown()` 墙钟 | **0.0205 s**（其中主要是 `join` 线程） |
| 第二次 `shutdown()` | 不抛异常，**0.0002 s** |
| 关停后 `generate()` 调用本身 | **不抛**（异步生成器惰性，调用时 `active_requests=0`） |
| 关停后第一次 `__anext__` | `RuntimeError("engine has been shut down")`（`_raise_if_closed`，`:112-123`） |
| `is_fatal()` | **False**（干净关停不算失败，测试也把这条钉住了） |
| 已自然结束的请求再被关停 | `post_shutdown_iteration == []`：生成器直接结束，**没有**补发 abort 终态 |
| 关停前后的 `stats()` | 空闲臂逐字段相同（`requests=0`，没有凭空多出一次 abort） |

`after_finish` 臂先让请求以 `reason="length"`、4 个 token 正常结束（`totals.requests=1`），再关停：
终态仍是 `length`，没有被改写成 `abort`，也没有第二条终态。

**第六条：干净关停**不经过** `_fail_pending`，所以"崩溃 = 异常"与"关停 = 终态"是两条互斥的客户端契约。**
`_fail_pending()` 只在 `self._fatal` 非空时工作（`:170-174`），给每个请求 `_emit(Exception)`；干净关停时
它直接 return，随后 `_abort_all` 给每个请求 `_finish`。因此同一个"请求被放弃"的场景，客户端看到的东西
取决于引擎是**崩了**还是**被关了**：崩了抛异常、关了收 `abort` 终态。这一条本轮只有代码对照，没有故意
制造 fatal 去实测（见 caveats）。

caveats：

1. 全部引擎臂用**合成小模型**（`tests.tiny_model.build_tiny_model`，临时目录里手搓 config/tokenizer，
   词表极小），不是 Qwen3；`w5`/`w93`/`w100` 这类文本与 15/11/136 这类长度都只属于这个玩具词表，
   不能用于任何质量或性能结论。
2. 每个引擎臂新建一个 `AsyncLLMEngine`；`shutdown_s` 是 `join` 线程的墙钟（0.0009-0.0205 s），随负载
   波动，**不是**性能数字；本节不产生任何性能数字，也不构成一次 perf gate。
3. 时序敏感：`mid_stream_k3` 的 +4 增长来自"终态之前多到了一条未 finalize 的 delta"的竞态；
   `at_shutdown` 里的 `active_requests`/`inbound_qsize`/`waiting`/`running` 是关停瞬间的内部快照，
   每臂只观测一次，没有重复采样。`queued_pair` 里 B 究竟停在 `_inbound` 还是引擎的 `waiting` 队列取决于
   worker 那一轮是否已经 `_drain_requests`；本轮两处快照一次是 `inbound=1`、一次是 `inbound=0, waiting=1`，
   两种都落到了 `_abort_all` 的空终态上。
4. `holdback_k2` 的 23 字符 holdback 来自人造的 24 字符串停止串，只为放大冲刷量；真实场景 holdback 通常
   是 1-3 字符。
5. `_finish` 的 `seq is None` 分支（空 `prompt_token_ids` + `UsageInfo()`）本轮**未命中**，只能从代码读出；
   同样未实测 fatal 路径下 `_fail_pending`/`_fail` 的异常形状（第六条），也未测 `shutdown()` 与 `abort()`
   并发、关停期间多事件循环/跨线程复用。
6. 合成模型的 tokenizer 把每个 `wN` 当独立 token，`usage.prompt_tokens` 因此是 3/4 这种小整数；换成真实
   tokenizer 时这些计数会变，但"终态 usage == token_ids 长度"这条恒等关系不变。
7. 探针落 `/data/home/lucasbai/dsh_output/230121/shutdown/{shutdown_probe.py,shutdown_probe.json}`。

### 7.238 `max_model_len` 的端到端契约是一条**半开区间**：可服务提示长度是 `1..L-1`（空提示被 `Sequence` 拒、满长提示被 `add_request` 的 `>=` 拒，所以 `L=1` 的配置能建起来却一条请求都服务不了）；`max_tokens` 被剩余预算夹住且夹在 `_finish_reason` 第一行，`min_tokens` 只跟 `max_tokens` 比、从不跟剩余预算比，因此贴着边界时被静默作废；超长提示在 async 路径上是 per-request 异常（引擎存活、不计数），批量 `generate` 因 `add_request` 失败整体回滚且块表零变化

三处代码用三种比较决定上下文边界：`LLMEngine.add_request`（`llm_engine.py:76-81`）用 `len(prompt) >=
max_model_len` 拒绝，`Scheduler._finish_reason`（`scheduler.py:174-185`）用
`min(max_tokens, max_model_len - num_prompt_tokens)` 夹预算并且**先**判长度再判 `min_tokens`，`Config`
（`config.py:78-108`）把请求的 `max_model_len` 静默夹到模型的 `max_position_embeddings` 再拿夹后的值校验块池。
下面用合成小模型（`max_model_len=32`、`kvcache_block_size=4`、8 块、贪心）把这四层各自的边界量出来。

**第一条：可服务的提示长度是 `1 <= len(prompt) <= L-1`，两端各由一处拒绝，`L=1` 因此是"能建、不能用"。**

| 输入（`L=32`） | 结果 |
| --- | --- |
| 空提示 `""`（0 token） | `ValueError: prompt must contain at least one token`（`sequence.py:32-34`） |
| 1..31 token | 正常受理 |
| 32 token（str 或 `list[int]`） | `ValueError: prompt has 32 tokens, max_model_len is 32` |
| 33 token | `ValueError: prompt has 33 tokens, max_model_len is 32` |

空提示的拒绝发生在 `add_request` 的 `len(prompt) >= max_model_len` **之后**（0 < 32 先通过），所以它是
`Sequence.__init__` 的第一行；满长提示的拒绝发生在 `add_request`，`Sequence` 根本没被构造。于是
`max_model_len=1` 这个配置：`Config` 只要求 `max_model_len >= 1`（`config.py:87-88`），块池要求
`ceil(1/4)=1` 块，引擎能构造成功——但空提示走 `Sequence` 抛、1 token 提示走 `add_request` 的 `>=` 抛，
**两条路都封死**，实测两次都是 `ValueError`。一个"合法"配置没有任何可服务的请求。

**第二条：`max_tokens` 被 `L - prompt` 夹住，夹完的结果就是长度终态。**

| prompt token | `max_tokens` | `min_tokens` | 实际产出 token | `finish_reason` | 文本长 |
| --- | --- | --- | --- | --- | --- |
| 31 | 1 | 0 | **1** | `length` | 3 |
| 31 | 8 | 0 | **1** | `length` | 3 |
| 31 | 8 | **8** | **1** | `length` | 3 |
| 16 | 15 | 0 | 15 | `length` | 58 |
| 16 | 16 | 0 | 16 | `length` | 62 |
| 16 | 17 | 0 | **16** | `length` | 62 |
| 16 | 100 | 0 | **16** | `length` | 62 |
| 8 | 4 | 0 | 4 | `length` | 11 |

31/8 与 31/1 都是 1 个 token：剩余预算只有 1，`length_limit` 把它夹到 1；16/15 与 16/16 精确到预算；
16/17 与 16/100 都被夹回 16。全部 `text == decode(token_ids)`，没有截断/拼接残留。

**第三条：`min_tokens` 不和剩余预算校验，贴着边界时被静默作废。**
`SamplingParams` 只检查 `0 <= min_tokens <= max_tokens`（`sampling_params.py:144-147`），不知道 prompt
占了多少。`min_tokens=8, max_tokens=8` 完全合法，但 prompt 31/32 时预算只有 1，而 `_finish_reason` 先算
`num_completion_tokens >= length_limit` 就返回 `length`（`:176-178`），`num_completion_tokens <
params.min_tokens` 那条保护区（`:179-180`）轮不到。实测就是 1 个 token、`reason="length"`、没有任何
报错或警告——客户端看到的 `min_tokens` 是"没生效"，而不是"被拒绝"。

**第四条：超长提示在 async 路径上是 per-request 异常，不是终态、也不是 fatal。**

| 输入 | 客户端收到 | 关停/状态 |
| --- | --- | --- |
| `L=32` 32 token | `ValueError: prompt has 32 tokens, max_model_len is 32`（从生成器抛出） | `active_requests=0`、`is_fatal=False` |
| `L=32` 33 token | `ValueError: prompt has 33 tokens, ...` | 同上 |
| 两次拒绝后的 `stats()["requests"]` | **0**（拒绝不进 `_totals`） | — |
| 之后一条 3 token 的健康请求 | `length`、2 个 token | `stats()["requests"]=1`（只数健康那条） |

`_submit` 的 `except BaseException`（`async_engine.py:341-347`）把 `add_request` 的异常 `_emit` 成
异常对象再补 `_DONE`，并 `_requests.pop`，所以引擎既没死也没把这个请求算进统计。这与 §7.237 的关停
（客户端收 `finish_reason="abort"` 终态、不抛）正好是同一 facade 的两种相反收尾：拒绝走异常，关停走终态。

**第五条：批量 `generate` 是 all-or-nothing，超长提示会让整批中途回滚且块表逐项还原。**
`llm_engine.py:175-200` 先对每个 prompt 逐个 `add_request`，任一失败就 `scheduler.abort` 已 admit 的那些
再重新抛出。实测批 `[2 token, 33 token, 2 token]`：

| 观测点 | `waiting` | `running` | 空闲块 |
| --- | --- | --- | --- |
| 调用前 | 0 | 0 | 8 |
| 收到 `ValueError` 后 | **0** | **0** | **8** |
| 之后一条 3 token 请求 | — | — | 正常产出 2 个 token、`length` |

也就是说第一条已经拿到的 `Sequence` 被回滚干净（队列与块池与调用前逐字段相同），不会留下"孤儿序列"
拖死下一次 `generate`——这正是 `llm_engine.py:187-200` 那段 rollback 注释描述的失败模式。

**第六条：`Config` 把请求值静默下调到模型自己的上下文长度，块池校验用的是下调后的值。**

| 构造参数 | 结果 |
| --- | --- |
| `max_model_len=0` / `-4` | `ValueError: max_model_len must be positive, got 0/-4` |
| `max_model_len=10**6`（模型 `max_position_embeddings=256`） | 不报错，`config.max_model_len == 256` |
| 同上 + `num_kvcache_blocks=32` | `ValueError: ... max_model_len=256 ... (needs at least 64 blocks)` |
| `max_model_len=64` + `num_kvcache_blocks=8` | `ValueError: ... (needs at least 16 blocks): raise num_kvcache_blocks to >= 16 or lower max_model_len` |
| `max_model_len=64` + `num_kvcache_blocks=16` | 通过（正好 `ceil(64/4)`） |
| `max_model_len=64` + `num_kvcache_blocks=0` | 通过，`config.max_model_len == 64`（0 表示"按 L 定容"） |

块池报错里点名 256/64 而不是 10^6/250000，证明 `min(...)` 夹取发生在校验之前；`exact_blocks` 一行证明
`ceil(L/bs)` 正好够、少一块就拒绝。

**第七条：async 构造器把配置错误包成无信息量的 `RuntimeError`，可操作的那句只在 `__cause__` 里。**
同样的"块池装不下满长序列"配置：同步 `LLM` 直接抛 `ValueError: num_kvcache_blocks=8 cannot hold ...`；
`AsyncLLMEngine` 抛的是 `RuntimeError("failed to initialize the engine")`，原始 `ValueError` 只作为
`__cause__` 存在（`async_engine.py:61-65`：`raise RuntimeError(...) from self._init_error`）。只 `except
RuntimeError as e: print(e)` 的客户端看到的是一句不知道改哪个旋钮的话。

**第八条：同步与异步的结果形状不同——同步结果没有 `usage`。**
`LLM.generate` 返回 `list[dict]`，键正好是 `finish_reason`/`prompt_token_ids`/`text`/`token_ids`
（`llm_engine.py:154` 声明的 nanovllm 形状），**没有** `usage`；async 的 `RequestOutput` 带
`usage.prompt_tokens/completion_tokens/total_tokens`（§7.237 同一形状）。本节的 token 计数因此取自
`len(token_ids)`，usage 只在 async 臂里出现。

caveats：

1. 合成小模型 + 玩具 tokenizer（`tests.tiny_model`，词表 128、`max_position_embeddings=256`、每个 `wN`
   恰好 1 token），`L=32` 是为把边界压到很短的提示；真实 Qwen3 tokenizer 下"32 token"对应多长的文本不同。
   所有"文本长 3/58/62"只属于这个玩具词表，不能外推到真实模型。
2. `_finish_reason` 的判定顺序（长度 → `min_tokens` → stop id → eos）§7.152 已在调度器私有层量过；本节
   是用公开 `LLM.generate` 端到端复现"贴边界时 min_tokens 失效"，不是新发现顺序本身。
3. 没有量任何时间/吞吐：本节不产生性能数字，也不构成 perf gate。
4. 批量回滚只测了"超长提示在中间"这一种排列；"第一条就超长"时 `admitted` 为空、回滚循环空转，未单独测。
5. `L=1` 的"不可用"是从窗口 `1..L-1` 为空推出来的，并且实测了空提示与 1 token 两条都抛；没有穷举
   其它提示形式（例如 `list[int]` 形式在 `L=1` 下也一样会撞 `>=`）。
6. `num_kvcache_blocks=0` 只验证了 `Config` 解析（`max_model_len` 保留 64），没有验证
   `model_runner` 实际分配出多少块；`-1`/`0` 在 CPU 上的定容分支本节没跑。
7. 异步臂每个引擎新建；超长拒绝与健康请求在同一个引擎内先后执行，未测"拒绝与在飞请求并发"。
8. 探针落 `/data/home/lucasbai/dsh_output/232533/maxlen/{maxlen_probe.py,maxlen_probe.json}`。

### 7.239 `stop` 字符串的三层语义：空串在**校验层**就被丢掉（不是"命中 0 位置"），空白符是**内容**并占用 4 条上限，`min_tokens` 的字符 floor 会把窗口内出现的 stop 串**静默跳过**、请求继续跑到下一次出现——客户端拿到的文本里就含着它想停的那个串，而字符切点落在 token 中间时返回文本还会以 stop 串的一个前缀结尾

`stop` 从 wire 到文本要过三道关：`SamplingParams.__post_init__`（`sampling_params.py:148-210`）做类型校验、
空串过滤和 4 条上限；`Detokenizer._first_stop`（`detokenizer.py:121-123`）在**已累计文本**里找最小命中位置，
起点被 `min_tokens` 的字符 floor 顶住；`LLMEngine.generate`（`llm_engine.py:224-231`）把"detokenizer 看到 stop"
翻译成 `scheduler.abort(seq)` 但对客户端报 `stop`。下面用合成小模型（`max_model_len=32`、贪心、
`ignore_eos=True`、16 token 基线文本 `T`）逐层量。

**第一条：空 stop 串在校验层被过滤掉，行为与"没有 stop"逐字段相同。**

| 输入 | `params.stop` | 端到端结果 |
| --- | --- | --- |
| `stop=""` | `[]` | 58 字符、16 token、`length`（与 baseline 相同） |
| `stop=[""]` | `[]` | 同上 |
| `stop=["", "ZZZ"]` | `["ZZZ"]` | 同上（`ZZZ` 从未出现） |
| `stop="ZZZ"` | `["ZZZ"]` | 同上，`length` |
| `stop=" "` | `[" "]` | **4 字符**（`"w102"`）、2 token、`stop`、命中 idx=4 |
| `stop=[" ", "\t", "\n"]` | 3 条 | 同上（`max_stop_len=1`） |

`sampling_params.py:172-173` 的 `self.stop = [s for s in (self.stop or []) if s]` 是主防线，`_first_stop` 里
`for s in self.stop if s`（`:122`）是同一约定的第二道。所以空串**不会**变成"在 offset 0 立即命中"——那正是
注释里点名要避免的行为。空白符不同：`" "` 是 truthy，被当作真实内容保留，`max_stop_len` 因此是 1。

**第二条：4 条上限在过滤**之后**检查，于是"空串免费、空白符收费"。**

| 输入 | 结果 |
| --- | --- |
| 5 条空串 `[""]*5` | 接受，`stop == []` |
| 4 条空白 | 接受，保留 4 条 |
| 5 条空白 `[" "]*5` | `ValueError: stop must contain at most 4 sequences, got 5` |
| 4 条真实 + 2 条空串 | 接受，保留 4 条 |
| 5 条真实 + 1 条空串 | `ValueError: ... got 5` |
| `stop=("w5", "w6")`（tuple） | 接受并规格化成 list |

**第三条：类型错误被指名成 `ValueError`，不会漏到 detokenizer 的 `len(s)` 上。**

| 输入 | 报错 |
| --- | --- |
| `stop=5` | `stop must be a string or a list of strings, got int` |
| `stop=[b"w5"]` | `stop entries must be strings, got bytes` |
| `stop=[None]` | `stop entries must be strings, got NoneType` |
| `stop_token_ids=[True]` | `stop_token_ids entries must be integers, got True (bool)` |
| `stop_token_ids=[1.9]` | `... got 1.9 (float)` |
| `stop_token_ids=["7"]` | `... got '7' (str)` |

这正是 `sampling_params.py:148-199` 注释描述的那条防线：`bool`/`float`/`str` 若被 `int()` 静默转换，请求里
"要停的 id"和调度器比较的 id 就不是同一个；而 `bytes`/`None` 若漏进去，会在 `IncrementalDetokenizer.__init__`
的 `len(s)` 处抛非 `ValueError`，把整个 worker 线程钉死。

**第四条：命中位置是字符级，token 序列是 token 级——两者可以不一致。**

| 臂 | `stop` | 结果 |
| --- | --- | --- |
| 跨 token | `"w100 w96 "`（跨 3 个 token） | text **5 字符**（`"w102 "`）、**4 token**、`stop`、idx=5 |
| 单 token 内 | `" "` | text 4 字符、2 token、idx=4 |
| 尾部 | `" w97"` | text 54 字符、16 token、idx=54 |
| 起点 0 | `"w"` | text **0 字符**、**1 token**、`stop`、idx=0 |
| 重复条目 | `["w100 w96 ", "w100 w96 "]` | 与单条逐字段相同 |
| 4 条并存 | `[T[2:4], T[6:9], T[10:12], T[14:16]]` | text **2 字符**（`"w1"`）、1 token、idx=2 |
| 从未出现 | `"ZZZ"` | 58 字符、16 token、`length` |

跨 token 那行是核心不对称：文本按字符切在 5，但 `token_ids` 有 4 条（第 4 条 token 的文本被整段裁掉，token 本身
仍在结果里）。`text` 是字符级前缀，`token_ids` 是 token 级完整序列——异步 `usage.completion_tokens` 数的是后者
（见第八条）。4 条并存取的是**最小命中位置**（`_first_stop` 的 `min(positions)`），重复条目不影响结果。

**第五条：`min_tokens` 的字符 floor 会把窗口内的 stop 匹配静默跳过。**

| 臂 | `stop` | `min_tokens` | floor（字符） | 首次命中 | 实际命中 | 结果 |
| --- | --- | --- | --- | --- | --- | --- |
| 无 floor | `"02 "` | 0 | 0 | 2 | 2 | text 2 字符（`"w1"`）、2 token、`stop` |
| 有 floor | `"02 "` | 5 | 19 | 2（跳过） | 43 | text **43 字符**、14 token、`stop` |
| 无 floor | `"w102"` | 0 | 0 | 0 | 0 | text **0 字符**、1 token、`stop` |
| 有 floor | `"w102"` | 3 | 13 | 0（跳过） | 41 | text **41 字符**，且**以 `"w102"` 开头** |
| 命中在 floor 后 | `"w9"` | 2 | 9 | 10 | 10 | text 10 字符（`"w102 w100 "`）、3 token |

floor 是 `decode(token_ids[:min_tokens])` 与累计文本的**公共前缀**长度（`detokenizer.py:90-119`），它只保护
`min_tokens` 窗口内的字符不被 stop 截断——副作用是：请求里要求停的那个串如果第一次出现在窗口内，就**永远不被
honour**，请求继续生成到它的下一次出现。`"w102"` + `min_tokens=3` 那行最刺眼：返回文本的第一段就是 `"w102"`，
`finish_reason` 仍是 `stop`，没有任何告警；客户端无法从结果里看出"它想在第一个 `w102` 停"。

**第六条：字符切点可以落在 token 中间，返回文本会以 stop 串的一部分结尾。**
`"02 "` + `min_tokens=5` 的 43 字符串以 `"w1"` 结尾——那正是第二次出现的 `"w102"` 的前两个字符：`text[:idx]`
保留命中点之前的全部字符，而 `idx=43` 落在 `"w102"` 的第二个字符之后。也就是说"文本里不含 stop 串"这个
直觉只在命中点恰好落在 token 边界时成立。

**第七条：批里一条因 stop 中止，另一条不受影响，事后块表逐项还原。**

| 观测点 | 结果 |
| --- | --- |
| 调用前 | waiting 0 / running 0 / 空闲块 8 |
| prompt `"w1"` + `stop="2 w"` | text **3 字符**（`"w10"`）、2 token、`stop` |
| prompt `"w2"`（无 stop） | 16 token、`length`（未被拖慢或截断） |
| 调用后 | waiting 0 / running 0 / 空闲块 **8**、`preemptions=0` |
| 之后一条健康请求 | 3 token、`length` |

引擎在 `llm_engine.py:224-228` 调的是 `self.scheduler.abort(seq)`——调度器侧 `seq.finish_reason` 会是
`"abort"`（`scheduler.py:44-52`）——但下一行 `output.finish_reason = "stop"` 覆盖了对外结论，`results` 里写
`"stop"`。块在 abort 里归还，所以批里剩下的序列照常跑完。

**第八条：异步流的 delta 拼接等于终态文本，usage 数的是 token 不是字符。**

| 观测点 | 结果 |
| --- | --- |
| baseline（无 stop） | 58 字符、16 token、usage 2/16/18 |
| `stop="2 w"` | text **3 字符**（`"w10"`）、`token_ids` 2 条、`stop`、delta 拼接 3 字符 == text |
| usage | `prompt=2, completion=2, total=4`（completion 等于 `len(token_ids)`，不是文本字符数） |
| 停止后 | 空闲块 8、waiting 0、running 0、`requests` +1、`is_fatal=False`、`active=0` |
| 之后健康请求 | `length`、7 字符 |

所以"文本被裁剪"不减少计费 token：`"w10"` 只有 3 个字符，但产出过 `w102`、`w100` 两条 token，usage 记 2。

caveats：

1. 合成小模型 + 玩具 tokenizer（词表 128、每个 `wN` 恰 1 token），`ignore_eos=True` 保证基线文本长度固定为
   16 token / 58 字符；真实 Qwen3 tokenizer 下"58 字符"对应的 token 数不同，"字符切点 vs token 边界"的具体
   偏移也不同。
2. 玩具词表的整序列 `decode` 与增量文本不完全一致（整序列 decode 里有一个 `<unk>`），所以 baseline 的
   `text == decode(token_ids)` 为 false；本节所有结论都分别用 `text` 与 `token_ids` 两个独立量表述，没有依赖
   这个等式。
3. 同一进程内按固定顺序重复跑 3 次，结果逐字段一致；但把 `min_tokens` 那一条单独放进一个干净进程跑，得到
   13 token / 42 字符（探针内是 14 / 43）——说明贪心在这颗玩具模型上**跨进程不保证逐 token 可复现**。因此
   表中的具体字符数只在本节记录的执行顺序下有效，"跳过窗口内命中"这条机制不受影响。
4. `stop` 与 `stop_token_ids` 同时给出的优先级本节没测（§7.237 只量了 `finalize` 对 stop id 的 reason 门控）。
5. 没有量时间/吞吐：本节不产生性能数字，也不构成 perf gate。
6. 未测含 `U+FFFD`/多字节字符的 stop 串与 `_safe_prefix` holdback 的交互；也未测 `stop` 命中与
   `max_model_len` 预算同时耗尽的组合。
7. 该引擎默认开启 prefix caching，本节只扫了 `stop` 参数，没有隔离缓存命中/未命中；caveat 3 里那个跨进程差异是否与缓存有关也未定位。
8. 探针落 `/data/home/lucasbai/dsh_output/235327/stopstr/{stopstr_probe.py,stopstr_probe.json}`。

### 7.240 `stop_token_ids` 走的是另一条路：id 在 `min_tokens` 窗口内被从 logits 屏蔽（窗口内画不出它，轨迹因此永久改道），`length` 判定排在 id 之前（同一个 token 在 `max_tokens=1` 下是 `length`、文本保留；在 `max_tokens=8` 下是 `stop`、文本被裁掉），而 id 的 text 裁剪会把该 token 自己的整段文本（含前导空格）一起删掉，字符串 stop 只删匹配到的那几个字符

`stop_token_ids` 的语义有三处与 `stop` 字符串不同：`ModelRunner.prepare_bans`（`model_runner.py:628-646`）在
请求还处于 `min_tokens` 窗口内时把 id 从 logits 里**屏蔽**，所以那一步根本画不出它；`Scheduler._finish_reason`
（`scheduler.py:174-185`）先判长度上限、再判 `min_tokens`、最后才判 id；`Detokenizer.finalize`
（`detokenizer.py:216-276`）只在 `reason in (None, "stop")` 时裁掉 id 对应的 token 文本。下面用合成小模型
（`max_model_len=32`、贪心、8 token 基线 `ids=[102, 100, 96, 5, 5, 5, 5, 5]`、`text="w102 w100 w96 w5×5"`）逐条量。

**第一条：id 命中时文本被裁掉，`token_ids` 保留那条 id。**

| 臂 | `stop_token_ids` | 结果 |
| --- | --- | --- |
| 命中第 2 个 token | `[100]` | `ids=[102, 100]`、text **4 字符**（`"w102"`）、`stop` |
| 命中第 1 个 token | `[102]` | `ids=[102]`、text **0 字符**、`stop` |
| 两条 id | `[96, 100]` | `ids=[102, 100]`、text 4 字符、`stop`（先到的 100 赢，不是列表里靠前的 96） |
| 从未出现 | `[7]` | `ids` 8 条、text 28 字符、`length` |

`"w102 w100"` 被裁成 `"w102"`：裁掉的是 **`ids[:-1]` 的 decode**，不是"删掉字符串 `w100`"。

**第二条：`length` 判定在 id 之前——同一个 token，两种 reason、两种文本。**

| 臂 | 参数 | 结果 |
| --- | --- | --- |
| 长度先到 | `stop_token_ids=[102], max_tokens=1` | `ids=[102]`、text **`"w102"`**（未裁）、reason **`length`** |
| id 先到 | `stop_token_ids=[102], max_tokens=8` | `ids=[102]`、text **`""`**（裁掉）、reason **`stop`** |

同一条 id、同一段 token 序列，只因为"预算是否同时到顶"就决定了文本里有没有 `"w102"`。`finalize` 的
`reason in (None, "stop")` 门控（`:235-241`）是这条不对称的实现点；§7.237 在停止串路径上量过同一门控的
另一侧（`abort` 时不裁 id），本节是同一条规则的"`length` 侧"。

**第三条：`min_tokens` 窗口内 id 被屏蔽，请求轨迹因此永久改道。**

| 臂 | 参数 | `ids` | 结果 |
| --- | --- | --- | --- |
| 窗口内屏蔽后再次出现 | `[100], min_tokens=3` | `[102, 33, 33, 57, 93, 100]` | 6 条、text **20 字符**（`"w102 w33 w33 w57 w93"`）、`stop` |
| 窗口内屏蔽后不再出现 | `[102], min_tokens=3` | `[93, 100, 96, 5, 5, 5, 5, 5]` | 8 条、text **27 字符**、`length` |

基线前两个 token 是 `102, 100`；`min_tokens=3` 让前两次 draw（`n+1 < 3`）把 id 打成 `-inf`，于是
`[100]` 那臂的开头变成 `102, 33, 33`（100 被换掉），直到第 6 个 token 才重新画出 100 并停下；`[102]` 那臂的
第一 token 从 102 变成 93，之后 102 再没出现，请求一路跑到 `length`。也就是说：**客户端要求停的 id 如果落在
`min_tokens` 窗口里，模型就再也不会在窗口内产生它，而屏蔽改变了贪心轨迹**——`[102]` 那臂连"停"都没发生。

**第四条：id 裁剪删的是 token 的整段文本，字符串 stop 删的只是匹配到的字符。**

| 臂 | 参数 | 文本 | 说明 |
| --- | --- | --- | --- |
| id 停 | `[100]` | `"w102"`（4 字符） | token 100 的文本是 `" w100"`（含前导空格），整段被删 |
| 字符串先停 | `stop="w100", stop_token_ids=[5]` | `"w102 "`（5 字符） | 只删 `"w100"`，前导空格留下 |
| id 先停 | `stop="w96", stop_token_ids=[100]` | `"w102"`（4 字符） | id 在位置 2、字符串要到位置 3，id 赢 |

同样是"停在 w100"，id 路径给出 `"w102"`、字符串路径给出 `"w102 "`：差的就是 token 文本里的前导空格。
两条路径的命中时机也不同——id 在 `_finish_reason` 里按 token 判、字符串在 detokenizer 里按字符判，谁先到谁赢。

**第五条：越界 id 与 `-1` 哨兵都被接受，然后静默失效。**

| 臂 | `stop_token_ids` | 结果 |
| --- | --- | --- |
| `-1`（本模型的 eos 哨兵） | `[-1]` | 8 条、28 字符、`length`（与无 stop 相同） |
| 词表外 | `[999]`（vocab=128） | 8 条、28 字符、`length`（与无 stop 相同） |
| 128 条 | `list(range(128))` | 接受 |
| 129 条 | `list(range(129))` | `ValueError: stop_token_ids must contain at most 128 ids, got 129` |

`SamplingParams` 只校验"是不是整数"（`:185-199`），不校验范围；`prepare_bans` 用
`0 <= token_id < vocab_size` 过滤（`model_runner.py:639`），`_finish_reason` 的 `token_id in ...` 又永远
碰不到负数，所以 `-1` 和 `999` 都是"合法但什么也不做"。本模型的 `eos` 就是 `-1` 哨兵，因此"把 eos 放进
stop 列表"在这颗模型上等于没放。

**第六条：批里一条按 id 停，另一条不受影响，块表逐项还原。**

| 观测点 | 结果 |
| --- | --- |
| 调用前 | waiting 0 / running 0 / 空闲块 8 |
| `"w1"` + `stop_token_ids=[100]` | `ids=[102, 100]`、text 4 字符、`stop` |
| `"w2"`（无 stop） | 8 条、28 字符、`length` |
| 调用后 | waiting 0 / running 0 / 空闲块 **8**、`preemptions=0` |
| 之后健康请求 | 3 条、11 字符、`length` |

**第七条：异步流不泄漏停止 id 的文本，usage 数 token 不数文本。**

| 观测点 | 结果 |
| --- | --- |
| baseline | 8 token、28 字符、usage 2/8/10 |
| `stop_token_ids=[100]` | text 4 字符、`token_ids` 2 条、`stop`、deltas `["w102", ""]` |
| delta 拼接 | `"w102"` == 终态 text；**不含** `"w100"` |
| usage | `prompt=2, completion=2, total=4`（completion 等于 `len(token_ids)`） |
| 停止后 | 空闲块 8、waiting 0、running 0、`requests=2`、`is_fatal=False`、`active=0` |
| 之后健康请求 | `length`、7 字符 |

第二条 delta 是空串：`update` 在最后一条 token 是 stop id 时把该 token 从 `pending` 里摘掉
（`detokenizer.py:199-206`），所以停止 token 的文本从来不会作为 delta 发出去——同一段文本在同步路径上是
"发出去再裁掉"，在异步流上"根本没发"。

caveats：

1. 合成小模型 + 玩具 tokenizer（词表 128），`wN` 的 token id 恰好是 `N`，基线的 8 个 token 由贪心决定；
   真实 Qwen3 的 id 与文本不对应，但"id 按 token 判、字符串按字符判"的差异不变。
2. 本模型的 `eos` 是 `-1` 哨兵，所以 `ignore_eos=False` + eos 对照臂没有单独测；`-1` 那条只证明了"负数
   在屏蔽与判定两侧都被过滤/永不命中"。
3. `min_tokens` 窗口的边界（`n+1 < min_tokens`）以及"屏蔽导致轨迹改道"在 §7.237 量过一次（那一轮换了
   停止串与 id 的组合），本节是从 `stop_token_ids` 的公开参数复现，两条 id 臂的 `ids` 序列与前一轮不同是
   因为参数不同。
4. 没测 128 条上限附近的性能影响（每步 `set(params.stop_token_ids)` 重建），也没有量时间/吞吐：本节不构成
   perf gate。
5. 未测 stop id 与 `max_model_len` 边界同时到顶的组合，也未测 preemption 之后的停止 id 语义。
6. `text_eq_trimmed_decode` 字段在本节是无意义的（它拿 `ids` 全序列比），所有文本结论都直接对照
   `decode(ids[:-1])`。
7. 探针落 `/data/home/lucasbai/dsh_output/001803/stopid/{stopid_probe.py,stopid_probe.json}`。

### 7.241 抢占对停止语义是**透明**的：被抢回队首、整段重 prefill 的那条请求，stop 字符串与 stop id 两条路都给出与无抢占时逐字段相同的 `ids`/文本/`reason`，`max_tokens` 也不重开计数——抢占真正改变的是**工作量**（同一段前缀被算第二遍）而不是结果

`Scheduler.preempt`（`scheduler.py:166-172`）只做三件事：`num_preemptions += 1`、`status = WAITING`、`is_prefill = True`，
`block_manager.deallocate`（`block_manager.py:182-189`）再把 `block_table` 清空、`num_cached_tokens` 归零；`token_ids`
一条不动。于是下一轮 `_schedule` 的 prefill 分支会发现 `not seq.block_table`，按"全新前缀"重新 `can_allocate`，
把 prompt + 已生成的 completion **整段**再 prefill 一次（`seq.num_tokens` 与 `num_completion_tokens` 都保留）。
detokenizer 每一步都被喂 `seq.completion_token_ids` 全量列表，所以"重 prefill"对它不可见——本节把这句话量成数字。
合成小模型（`max_model_len=16`、`kvcache_block_size=4`、`num_kvcache_blocks=6` 即 24 token 容量、贪心、
`eos=-1`、8 token 基线 `ids=[102, 100, 96, 5, 5, 5, 5, 5]`、12 token 基线
`ids=[102, 100, 96, 5, 5, 5, 5, 5, 23, 32, 2, 46]`）对照"宽松池 64 块（不抢占）"与"紧池 6 块（必然抢占）"。

**第一条：抢占的形状是一次完整的重 prefill，不是"补一块"。**

被抢的那条请求（`seq 29`，`stop="w5", min_tokens=6`）在 `num_tokens=6 / completion=4 / num_cached_tokens=5 / 2 块`
处被抢，计时器记录 `preemptions_total=1`；它的下一步不是 decode，而是

| 步 | `is_prefill` | `token_id` | `num_tokens` | `completion` | `num_cached_tokens` |
| --- | --- | --- | --- | --- | --- |
| 1 | True | 102 | 3 | 1 | 2 |
| 2-4 | False | 100 / 96 / 5 | 4-6 | 2-4 | 3-5 |
| **被抢** | — | — | 6 | 4 | 0（块表清空） |
| 5 | **True** | 5 | 7 | 5 | 6 |
| 6-7 | False | 5 / 5 | 8-9 | 6-7 | 7-8 |

第 5 步 `is_prefill=True` 且 `num_tokens` 从 7 起跳：6 个已存在 token 在**一步**里被重新 prefill，同一步又采样出
第 7 个 token（`num_cached_tokens=6` 仍比 `num_tokens` 少一）。也就是说抢占的代价是"6 个 token 的前向再算一遍"，
而且这次重算**不再走前缀缓存**（`deallocate` 已把哈希机会让给别的块，§7.227 量过同一个现象）。

**第二条：停止结果逐字段相同——字符串路径与 id 路径都是。**

| 臂（同参数） | 宽松池（0 次抢占） | 紧池（带抢占） | 抢占落点 |
| --- | --- | --- | --- |
| `stop="w5"`（无 `min_tokens`） | `ids` 4 条、14 字符、`stop` | 4 条、14 字符、`stop` | 该臂未成为受害者 |
| `stop="w5", min_tokens=6` | `ids` 7 条、23 字符、`stop` | **7 条、23 字符、`stop`** | `seq 29` 在 completion 4 被抢一次 |
| `stop="w5 w5 w5", min_tokens=6`（8 字符标记、holdback 7） | 12 条、40 字符、`length` | **12 条、40 字符、`length`** | `seq 39` 在 completion 4 被抢一次 |
| `stop_token_ids=[5], min_tokens=6` | `ids=[102, 100, 96, 110, 93, 100, 96, 5]`、31 字符、`stop` | **同一条 ids、31 字符、`stop`** | `seq 34` 在 completion 4 被抢一次 |
| 无停止、`max_tokens=12` | 12 条、40 字符、`length` | 12 条、40 字符、`length` | 被抢的 length 请求仍停在 12 条 |

构造方式是可控的：`preempt` 的受害者是 `self.running.pop()`（队尾），所以把带停止参数的请求放在批**尾**，
第 4 条入队的请求就必然第一个被抢（`admitted` 顺序 26/27/28/29 → 受害者 29，`seq 29` 正是 stop 臂）。
把它放在批首，受害者就换成后面的普通请求（`seq 13 / 19 / 24` 那几轮），stop 臂一次也没被抓——
**"stop 请求会不会被抢占"只取决于它在批内的位置，与 stop 参数无关**。

**第三条：`max_tokens` 的预算不随抢占重开。**

`_finish_reason` 的 `length_limit` 比较的是 `seq.num_completion_tokens`，而抢占不动这个计数；紧池里被抢过的
`max_tokens=12` 请求仍然在**第 12 条**收尾（`ids` 12 条、`length`），没有因为重 prefill 而多生成一条或提前收尾。
`min_tokens` 同理：`stop="w5", min_tokens=6` 的臂在 completion 4 被抢、重 prefill 后第 5/6 条仍落在窗口内，
第 7 条 `w5` 才判 `stop`——窗口边界按 completion 计数，不按"这一轮算了多少 token"。

**第四条：`min_tokens` 窗口里被跳过的标记，重 prefill 之后也不会被"翻旧账"。**

`stop="w5"` 不带 `min_tokens` 时在 `ids` 第 4 条命中（`ids=[102, 100, 96, 5]`、text 14 字符 `"w102 w100 w96 "`）；
带 `min_tokens=6` 时同一个标记落在窗口内被静默跳过（§7.239 的字符 floor 机制），请求继续跑到第 7 条的下一个
`w5` 才停（23 字符）。被抢过的那次重 prefill 用**同一份** `completion_token_ids` 重算 floor，floor 没有回退，
所以它没有在恢复瞬间把第 4 条那个标记重新捡起来——抢占不会改变"窗口内标记被跳过"这个结论。

**第五条：异步流的 delta 拼接在抢占下仍然等于终态文本。**

四条并发（紧池）里被抢的是 `seq 44`（12 token 那条，completion 4 与 6 各被抢一次），stop 臂 `seq 41` 反而
一次没被抢；四条请求的 `"".join(deltas)` 都与终态 `text` **逐字符相等**，且终态 `text` 都是 `decode(ids)` 的前缀：

| 请求 | `ids`/文本 | `reason` | delta 拼接==text | `usage` |
| --- | --- | --- | --- | --- |
| `"w1 w2"` + `stop="w5", min_tokens=6` | 7 条 / 23 字符 | `stop` | True | 2/7/9 |
| `"w3"` | 12 条 / 48 字符 | `length` | True | 1/12/13 |
| `"w2"` | 12 条 / 40 字符 | `length` | True | 1/12/13 |
| `"w1"`（被抢两次） | 12 条 / 40 字符 | `length` | True | 1/12/13 |

抢占后 `stats()`：空闲块回到 6、waiting 0、running 0、`requests=4`、`is_fatal=False`、`active=0`；之后一条健康请求
正常收尾（`length`、7 字符）。即重 prefill 既不重复发字符，也不丢字符——`update` 每步都拿全量 `token_ids` 重新
对齐，`_floor` 只是把"已发出"这段算成公共前缀。

caveats：

1. 合成小模型 + 玩具 tokenizer（词表 128、`wN` 的 token id 恰好是 `N`），`eos=-1` 哨兵；"抢占对结果透明"
   的机制（`token_ids` 保留、detokenizer 每步全量对齐）与模型无关，但具体 `ids` 与文本是本模型贪心的产物。
2. 紧池 6 块 × 4 token = 24 token 容量、4 条并发是**构造**出来的极端争用（每步都有人被抢）；真实 B8 负载下
   抢占频率远低，本节没有量它的性能代价，也没有量"重 prefill 多算的 token 数"对吞吐的影响——本节不构成
   perf gate。
3. 受害者的选择依赖 `running` 的顺序（`preempt(self.running.pop())`），而顺序又取决于入队/调度顺序，所以
   "哪条被抢"是**本轮构造**的可复现结果（同参数重跑，`ids` 与抢占计数都不保证跨进程逐位一致）。
4. 未测"被抢的请求恰好停在 stop 串的**部分匹配**上"（holdback 里有已扣住但未发出的字符）这一组合：
   `stop="w5 w5 w5"` 那臂的 holdback 是 7 字符，但抢占点落在标记出现之前，所以"扣住的字符在重 prefill 后
   是否被丢弃"仍然没有直接证据。
5. 未测抢占与 `max_model_len` 边界同时到顶、以及抢占 + 前缀缓存命中（`num_cached_tokens` 被清零后重 prefill
   能命中几个满块）的组合；后者在 §7.227 有过间接量测，但不是在 stop 臂上。
6. 探针落 `/data/home/lucasbai/dsh_output/004149/preempt_stop/{preempt_stop_probe.py,preempt_stop_probe.json}`。

### 7.242 同进程两个引擎：块几何是**进程级"最后构造者胜"**（`Sequence.block_size` 256→4→16→4），不一致时 `ModelRunner.check_block_size_agrees` 在**每步入口**显式 fail-fast 而不是静默错位；几何一致时两引擎完全独立（输出/池子/`exit()` 都不串），但手动 `step()` 撞上这道守卫会把序列留在 `RUNNING` 并**泄漏一块**

`LLMEngine.__init__`（`llm_engine.py:39-45`）用 `Sequence.set_block_size(config.kvcache_block_size)` 把自己的块大小
发布到**类**属性上，`Sequence.__init__`（`sequence.py:57-63`）把它抄进实例，`__getstate__`/`__setstate__`
（`sequence.py:113-145`）再把它随 TP 载荷一起搬运。这三处加起来只保证"历史序列的几何不会被后来者改写"，
不保证"后来者给本引擎的新序列发对几何"。`ModelRunner.run` 的第一行 `self.check_block_size_agrees()`
（`model_runner.py:724-744`）是最后一道闸：它拿**类**属性比**本 runner** 的 `self.block_size`，不相等就抛错。
下面用合成小模型（`max_model_len=32`、`w1 w2` 贪心 8 token `ids=[102, 100, 96, 5, 5, 5, 5, 5]`、28 字符、`length`）
量这条边界：A 是 `kvcache_block_size=4 / 8 块`，B 是 `kvcache_block_size=16 / 4 块`，单引擎各自都能给出同一串 ids。

**第一条：类属性是"最后构造者胜"，实例捕获只挡住一半。**

| 时刻 | `Sequence.block_size` | 说明 |
| --- | --- | --- |
| 进程启动、任何引擎之前 | **256** | `Sequence` 的类默认值 |
| 构造 A（bs=4） | **4** | `LLMEngine.__init__` 发布 |
| 构造 B（bs=16） | **16** | 类属性被改写，A 的 runner 仍是 4 |
| 再构造 C（bs=4） | **4** | 又改回来，B 的 runner 仍是 16 |

B 建好之后，向 A `add_request` 的新序列捕获到 `block_size=16 / num_blocks=1 / 16-token 一块`，而 A 的
`BlockManager` 仍按 4 token 一块记账（实测 `live_matches_engine_a=false`、`live_matches_engine_b=true`）：
捕获这层只保住"已经在跑的序列"，**新序列拿到的几何已经属于另一个引擎**。

**第二条：不一致时是显式 fail-fast，两个方向都触发。**

| 臂 | 调用 | 结果 |
| --- | --- | --- |
| A 先建、B 后建 | `A.generate(...)` | `RuntimeError: Sequence.block_size is 16 but this runner was built for kvcache_block_size 4: ... KV slots no longer address this runner's cache` |
| B 先建、A 后建 | `B.generate(...)` | 同一条错误的反向版本（`is 4 but ... 16`） |
| 再构造 C（bs=4）之后 | `A.generate` / `C.generate` | **正常**，3 条 ids、13 字符 |
| 同上 | `B.generate` | `RuntimeError: Sequence.block_size is 4 but ... 16` |

报错文本同时点名两个值，所以"哪个引擎被谁的构造顶掉"可以直接从异常里读出来。守卫在**每一步**入口比较一个
整数（`model_runner.py:744`），prefill 与 decode 都过它，因此不存在"先跑几步再错位"的窗口。

**第三条：谁后建谁活——但失败引擎的池子会全额归还。**

| 臂 | 失败后 `stats()` |
| --- | --- |
| A 被 B 顶掉、`generate` 抛错后 | waiting 0、running 0、空闲块 **8/8**、`kv_cache_usage=0.0` |
| B 被 C 顶掉、`generate` 抛错后 | waiting 0、running 0、空闲块 **4/4**、`kv_cache_usage=0.0` |

`generate` 的第二层 `except`（`llm_engine.py:238-260`）把 `waiting`/`running` 里的序列逐条 `abort`，所以
"几何对不上"这种**每一步都会再抛**的错误不会在重试中泄漏块：报错一次、池子回满、下一次报同一条错。

**第四条：手动 `step()` 撞上守卫会泄漏一块——因为守卫在 `schedule()` 之后。**

`add_request` 本身不分配块（`status=WAITING`、`block_table=[]`）；`step()` 先 `Scheduler.schedule`
（`scheduler.py:85-96` 把序列移进 `running` 并 `allocate` 一块），再进 `ModelRunner.run` 才撞上守卫：

| 时刻 | `status` | `block_table` | 空闲块 |
| --- | --- | --- | --- |
| `add_request` 之后（B 尚未构造） | WAITING | `[]` | 8 |
| 构造 B（bs=16）之后 | WAITING | `[]` | 8 |
| 裸 `A.step()` 抛错之后 | **RUNNING** | **[0]** | **7**（`kv_cache_usage=0.125`） |
| 再走 `A.generate` 抛错之后 | — | — | **8**（回滚归还） |

即：绕开 `generate` 直接驱动 `step()` 的人，一次几何失配就留下一个 `RUNNING` 序列 + 一块泄漏，
而失败是**可重复**的（每步都抛），所以它在"重试循环"里不会自己好；只有 `generate` 的异常回滚路径会把它清掉。

**第五条：几何一致时两引擎完全独立。**

| 检查 | 结果 |
| --- | --- |
| 两个 bs=4 引擎各跑同一条 prompt | ids 都是 `[102, 100, 96, 5, 5, 5, 5, 5]`、28 字符、`length`（与单引擎参考一致） |
| 各自 `stats()` | 跑完都回到空闲 8/8、`kv_cache_usage=0.0`（KV 池、前缀索引都是各自 `BlockManager` 的实例状态） |
| `seq_id` | 进程级单调：A 的 23、B 的 24（`Sequence.counter` 是共享的，但 async 的 `_requests` 按引擎自己的 id 记账，不冲突） |
| A `exit()` 之后 B | 仍可正常生成（`w3` → 3 条 ids、11 字符、`length`） |

**第六条：手动 `add_request` + 交替 `step()` 与 `generate` 等价。**

两个 bs=4 引擎各 `add_request` 一条，然后交替 `step()`（A 一步、B 一步，直到两边都 `is_finished()`）：
总共 **16 步**（每引擎 8 步 = 8 个 token），两条序列的完成 ids 都与单引擎 `generate` 的参考逐位相同，
`seq_id` 分别是 23/24，结束后两边 `stats()` 都是空闲 8/8。`_CONTEXT` 是普通全局，但每一步
`set_context` 都会重设（§7.225 量过它的形状），所以**单线程交替**不会串味——这也是 `step()` 作为
半公开 API 可用的依据；多线程并发不在本节范围内。

caveats：

1. 合成小模型 + 玩具 tokenizer（词表 128、`wN` 的 token id 恰好是 `N`），`eos=-1` 哨兵；两条引擎各自
   `max_model_len=32`，块大小 4 与 16 的对照是为了让"几何不一致"当场可见，与真实模型的数值无关。
2. 没有量时间/吞吐：本节不构成 perf gate，也没有证明"两个引擎同时服务"的性能收益（CPU 上两份模型权重
   会互相抢核，这一轮完全没有测）。
3. 只测了单线程交替；`_CONTEXT` 是普通全局，两个线程各推一步仍在 §7.225 的 caveats 里没有实验，本节
   同样没有构造多线程。
4. 守卫的 fail-fast 意味着"几何失配无法靠 catch 恢复"，但本节没有测任何恢复手段（重新发布类属性、
   重建引擎）；`part_g` 里的 C 只是又一次"最后构造者胜"，不是恢复方案。
5. 未测 `tensor_parallel_size>1` 时 worker 侧（`__getstate__` 搬运 geometry 的那条路径）的守卫行为，
   也未测 async 引擎两实例共存的路径。
6. 探针落 `/data/home/lucasbai/dsh_output/010637/two_engines/{two_engines_probe.py,two_engines_probe.json}`。
### 7.243 `kvcache_block_size=1` × **跨请求**前缀共享 × 抢占：共享块按引用计数活着，被抢占者的重 prefill 直接吃别人的前缀（重算量从 5 个 token 掉到 1 个），受害者永远是队尾

§7.242 与更早的 `bs=1` 抢占记录留下两个空档：那次的"重用"只是一条序列**自己**的哈希，在重 prefill 时少算尾部；
`bs=1` 与**跨请求**共享叠加抢占没有测，`bs=1` 的分块截断也没有测。本轮补第一条（第二条仍开着）。

`bs=1` 把每个 token 变成一整块，`BlockManager.can_allocate`（`block_manager.py:141-161`）的"最后一块永不共享"
规则意味着一条 `n` token 的 prompt 最多与同前缀序列共享 `n-1` 块。探针用合成小模型（`block_size=1`、
`max_model_len=10`、`max_num_seqs=4`、`num_kvcache_blocks` 分别 64/10/10、`enforce_eager=True`），
prompt 固定 `"w1 w2 w3 w4"` → ids `[2, 2, 3, 4]`，参考补全（roomy 池、`max_tokens=6`）为
`[2, 65, 2, 65, 2, 102]` / `"w65 w65 w102"` / `finish_reason="length"`（4 prompt + 6 = `max_model_len`）。
探针在 `BlockManager.allocate/deallocate`、`Scheduler.preempt` 上挂只读记录，逐次打印块表、每块 `ref_count`、
`num_cached_tokens`、空块数与哈希索引条目数。

| 臂 | 池子 | 请求 | 结果 |
| --- | --- | --- | --- |
| `share` | 64 块 | A 先跑完，B 用同一 prompt | B 的 allocate `cached_blocks=3`、`num_cached_tokens=3`；A/B ids 与参考逐位相同 |
| `tight` | 10 块 | 4 条同 prompt，`max_tokens=6` | **10 次抢占**，4 条结果全部 `[2,65,2,65,2,102]`；结束时 `free=10/10`、`ref_hist` 全 0 |
| `owner` | 10 块 | 2 条同 prompt，手动逐步 | 队尾 seq 13 被抢占 3 次，队头 seq 12 **一次没被抢占**；两条结果都与参考一致 |
| `redo` | 10 块 | 紧臂跑完后同 prompt 再来一条 | 仍命中 3 个缓存块（`top_hashes=9`），ids 是参考前缀 |

**第一条：`bs=1` 的跨请求共享按引用计数正确叠加抢占。** `tight` 臂里 4 条同 prompt 序列同时在跑时，
共享的 prompt 块 `0-3` 的 `ref_count` 一度到 **4**；先完成的序列 `deallocate` 只把引用减到 3，
块仍留在 `used_block_ids` 里。探针每一步都扫 `running`/`waiting` 的块表：**没有任何一步**出现
重复块、`ref_count=0` 的活块、或块表里有块不在 `used_block_ids`（`live_problems` 全空），
整臂结束后 `free=10/10`、`ref_hist={"0": 10}`。

**第二条：被抢占者的重 prefill 直接复用别人的存活前缀，重算量随轮次下降。** `bs=1` 下每次重 prefill 的
`num_cached_tokens` 按"自己已有的 token 数"命中缓存，而且命中的是**任意存活序列**的块：

| 重 prefill 时刻 | `num_tokens` | `cached_blocks` | 实际重算 token |
| --- | --- | --- | --- |
| seq 7 第 4 次 | 9 | 8 | **1** |
| seq 8 第 4 次 | 6 | 5 | 1 |
| seq 9 第 2 次 | 6 | 5 | 1 |
| seq 7 第 1 次 | 6 | 5 | 1 |
| seq 8 第 1 次 | 5 | 4 | 1 |

（`cached` 只等于 `num_tokens - 1`，因为最后一块永不共享；也就是说 `bs=1` 下每次重 prefill 恰好只能省到
"最后一个 token 之前的全部"——这比 §7.2xx 记录的"序列复用自己哈希"更强，因为它吃的是**别人**的 KV。）

**第三条：同一步里成批 add 的请求互相看不见对方的哈希，共享发生在第一次 prefill 之后。**
`tight` 臂前两条（seq 6、7）的 allocate 都是 `cached_blocks=0`，各自拿了 4 块新块；第三条（seq 8）
才命中 3 块（`refs {4:2, 5:2, 6:2}`）。原因在 `Scheduler.postprocess`（`scheduler.py:187-193`）：
`hash_blocks(seq)` 在**一步跑完之后**才把前缀哈希写进 `hash_to_block_id`，而 `can_allocate` 在
`add_request`/`schedule` 时就查表。所以"同时提交同一 prompt 的一批请求"不会互相共享，只有后续轮次
（或后来者）才共享——这不是缺陷，但会让"批内共享"的预期落空。

**第四条：抢占受害者仍是 `running.pop()`（队尾），"前缀拥有者被抢占"在合法配置下不会发生。**
`owner` 臂两条同 prompt：seq 12 是前缀拥有者却一次没被抢占，seq 13 被抢占 3 次。这不是巧合：
`Config` 校验池子至少装得下一条 `max_model_len` 序列（`num_kvcache_blocks >= max_model_len / block_size`），
单条序列永远 `can_append` 成功，抢占只在有第二条序列抢块时发生，而 `Scheduler.preempt(self.running.pop())`
（`scheduler.py:166-172`）挑的是队尾。想测"拥有者被抢"必须构造队头先入 waiting 的交错场景，
本轮没有构造。

**第五条：空池仍持有哈希索引是设计行为，不是块泄漏。** 三个臂结束时 `free == total`
（64/64、10/10），但 `top_hashes` 仍有 9（`tight` 收尾 7）条：`BlockManager._deallocate_block`
（`block_manager.py:123-138`）对引用归零的块只做 `_handoff_hash`，不删索引，块的 KV 依然有效可复用；
真正回收是 `_allocate_block`（`:114-121`）里的 `_retract_hash`。`redo` 臂因此还能命中 3 个缓存块。

**第六条：`bs=1` 的结果与 `bs=4` 的参考一致。** 参考补全长 6、文本 `"w65 w65 w102"`；`tight` 4 条、
`owner` 2 条全部逐位相同。抢占 10 次、重新 prefill 10 次都没有改变贪心轨迹。

caveats:

- 合成小模型：toy tokenizer / `eos=-1`（配置里的 `eos` 不参与本轮，`ignore_eos=True`），
  `text` 与 `decode(token_ids)` 的逐字比较对 `bs=1` 无意义，本文只比 ids 和 reason；
- 没有性能数字：本轮是 release-safety 文档记录，没跑门禁，B8 复用上次公开中位数；
- 结果对顺序敏感（抢占次数与入队顺序有关），不保证跨进程逐位复现；
- 只测单线程 CPU，没有 TP>1、没有 async 引擎、没有 `stop`/`stop_token_ids`（stop 与抢占的组合见 §7.241）；
- `bs=1` × 分块 prefill 超出 `max_model_len` 的截断路径仍未测（`bs=1` 的 chunk 粒度是 1，截断点永远对齐）。

探针：`/data/home/lucasbai/dsh_output/013308/bs1_share/{bs1_share_probe.py,bs1_share_probe.json}`。
### 7.244 `kvcache_block_size=1` × 分块 prefill：chunk 的粒度是 **token 预算**而不是块，但 `Config` 会把预算悄悄抬到 `kvcache_block_size`；分块头一次就把**整条 prompt 的块**订走；截断点精确落在 `max_model_len`

§7.243 的 caveat 里写了"`bs=1` 的 chunk 粒度是 1，截断点永远对齐"——这句话是**错的**，本轮实测纠正它。
chunk 的切法只看 `max_num_batched_tokens`（`scheduler.py:80-96` 的 token 计数），块大小只在
`Config.__post_init__` 里以"预算下限"的方式出现（`config.py:70-72`：`max_num_batched_tokens` 小于
`kvcache_block_size` 时被抬到块大小）。所以同一条预算在 `bs=1` 与 `bs=4` 下切出的 chunk 不一样多。

探针（合成小模型、`max_model_len=12`、prompt 6 token → ids `[2,2,3,4,5,6]`、参考补全
`[5,5,5,23,32,2]`、`max_tokens=6` 时 `finish_reason="length"`；`max_num_seqs=3`、`enforce_eager=True`），
挂只读记录到 `Scheduler._schedule`、`BlockManager.allocate`、`Scheduler.preempt`，逐步打印
`num_scheduled_tokens` / `num_cached_tokens` / 块表长度 / 序列状态。

| 臂 | 块大小 | 预算 | prefill 步数 | 首块数 | 结果 ids |
| --- | --- | --- | --- | --- | --- |
| `ref1` | 1 | 12 | 1（6 token） | 6 | `[5,5,5,23,32,2]` |
| `ref4` | 4 | 12 | 1（6 token） | 2 | 同上 |
| `ch1` | 1 | 2 | **3**（2+2+2） | **6**（一次订满） | 同上 |
| `ch4` | 4 | 2 → **被抬到 4** | **2**（4+2） | 2 | 同上 |
| `trunc` | 1 | 2 | 3 | 6 | 同上（`max_tokens=100` 仍只出 6 个补全 token） |
| `pch` | 1 | 3 | 2（3+3） | 6 | 3 条全部同上（5 次抢占） |

**第一条：预算低于块大小时被静默抬高，切块形状因此依赖块大小。** `ch1` 预算 2、`bs=1`，prefill 走 3 步，
每步 `num_scheduled_tokens=2`；`ch4` 同样预算 2，但 `Config` 把它抬到 4，prefill 走 2 步
（第一步 4 token、第二步 2 token）。也就是说"预算 2"在 `bs=4` 下并不是 2——`max_num_batched_tokens`
的**实际值**要到 `Config` 之后才能读，直接拿入参做容量推算会差一倍。§7.243 caveat 里
"`bs=1` 的 chunk 粒度是 1"的说法同时被否定：粒度是 token，`bs=1` 只是**没有**下限抬升这条路径。

**第二条：分块 prefill 在**第一块**就把整条 prompt 的块订走，而不是按块渐进分配。**
`ch1` 第一次 `allocate` 记到 `blocks_at_alloc=6`（`num_blocks=6`），此时只算了 2 个 token，
`free` 从 12 掉到 6；`ch4` 同理一次订 2 块（`free` 3→1）。`can_allocate`（`block_manager.py:141-161`）
按整条 `seq.num_blocks` 判断能不能放下，`allocate` 也一次建满块表。所以**分块省的是计算，不是 KV 预留**：
一条 6-token prompt 在 `bs=1` 下即便分 3 步算完，也全程占着 6 块，池子在这期间无法再容纳第二条同长 prompt。
`ch1` 的 trace 里 `WAITING` 状态持续两步（`cached` 0→2→4），第三步才转 `RUNNING`，但块表长度从第一步起就是 6。

**第三条：`max_model_len` 截断与分块 prefill 互不干扰，截断点精确。**
`trunc` 臂 prompt 6 token、`max_tokens=100`：补全正好 6 个 token（`6+6=12=max_model_len`），
`finish_reason="length"`，ids 与参考一致；decode 步的 `cached` 从 6 逐格涨到 11，第 12 个 token 那步收尾，
块表最后是 12 块（`bs=1` 下一 token 一块）。因为 `_finish_reason`（`scheduler.py:174-185`）的
`length_limit = min(max_tokens, max_model_len - num_prompt_tokens)` 用的是 prompt 长度，与 prompt 分几步
prefill 完无关，所以 chunk 边界不会让截断点漂移。

**第四条：分块 prefill 与抢占叠加时，抢占只发生在 decode 段，分块头不会被抢。**
`pch` 臂 3 条同 prompt、预算 3、池 12 块：5 次抢占全部记到 `status=RUNNING` 且
`num_scheduled_tokens=0`、`cached == num_tokens - 1` 的序列上——都是 decode 段被
`Scheduler.preempt`（`scheduler.py:109-121`）挑中的；处在 `WAITING` 的分块头（第一步后 cached 3 < 6）
从未被抢占。这与 `_requeue_unaccounted`（`scheduler.py:141-160`）只扫 `running` 的事实一致：
被丢弃的一步只可能属于已 `RUNNING` 的序列，分块头没有"已调度未记账"的 token 可丢。

**第五条：分块 prefill 让跨请求共享"边算边可见"。** `pch` 里 seq 11 先分两块算完 prompt，
seq 12、13 的 `allocate` 直接 `cached_blocks=5`（6 token 里只差最后一块，按"最后一块不共享"的规则），
各自只需再算 1 个 token 就转 `RUNNING`；抢占后的重 prefill 又吃到 `cached=7`/`8`/`9`。
所以分块 prefill 反而让后到请求更早命中前缀——与 §7.243 第三条"成批 add 的请求互相看不见哈希"
互补：先到者的哈希是**一步一发布**的（`hash_blocks` 在 `postprocess` 里），分块让它发布得更早。

**第六条：三条分块臂的结果与 `bs=1`/`bs=4` 的单请求参考逐位相同。** `pch` 3 条都等于
`[5,5,5,23,32,2]`，收尾 `free=12/12`、`kv_cache_usage=0.0`、`preemptions=5`。分块 + 抢占 + 共享三者叠加
没有改变贪心轨迹，也没有留下残块。

caveats:

- 合成小模型：toy tokenizer、`eos=-1`、`ignore_eos=True`，只比 ids/reason，不比文本逐字；
- 没有性能数字：本轮是 release-safety 文档记录，未跑门禁，B8 复用上次公开中位数；
- 结果对入队顺序敏感（抢占次数/受害者），不保证跨进程复现；
- 只测单线程 CPU，无 TP>1、无 async 引擎、无 stop/stop_token_ids；
- 没有构造"故障步丢弃后 `_requeue_unaccounted` 恢复分块头"的路径（需要注入异常），只从代码与抢占记录
  推断分块头不会进入该恢复逻辑；
- `max_num_batched_tokens` 的抬升只验证了 `bs=1`/`bs=4` 两档，没测 `bs=16` 等更大块下的行为。

探针：`/data/home/lucasbai/dsh_output/015505/bs1_chunk/{bs1_chunk_probe.py,bs1_chunk_probe.json}`。
### 7.245 抢占落在 stop 串的**部分匹配窗口**里：`IncrementalDetokenizer` 的 holdback 原样跨过重 prefill，流式增量不重发也不泄漏；`stop` 与 `stop_token_ids` 同 token 命中时 **id 裁剪胜出**（尾部空格被丢掉）

§7.241 量过"抢占 × stop 透明"的最终文本，§7.237/§7.240 量过 `finalize` 对 stop id 的 reason 门控，但两边都留着同一个组合：
被抢占的请求恰好停在 stop 串的**部分匹配**上（holdback 里扣着字符还没发出），以及 `stop` 与 `stop_token_ids`
**同时**给出时的优先级。本轮把两条一起量了，量在**流式增量**上而不只是最终文本。

探针（合成小模型、`bs=4`、`max_model_len=16`、贪心、`ignore_eos=True`）：
prompt `"w1 w2"`，补全 token `[102,100,96,5,5,5,5,5]` → 文本 `"w102 w100 w96 w5 w5 w5 w5 w5"`。
停串取 `stop="w5 w5 w5"`（11 字符 → holdback 10），`max_tokens=8`；紧臂池 6 块（24 token）跑 4 条同 prompt
强迫抢占。探针在 `Scheduler.preempt` 上挂只读钩子，抢占瞬间抓 `detokenizer.emitted` / `_text` / `_committed` 的快照。

| 臂 | 停条件 | 抢占次数 | 补全 ids | 最终文本 | deltas |
| --- | --- | --- | --- | --- | --- |
| `ref` | `stop="w5 w5 w5"` | 0 | `[102,100,96,5,5,5]` | `"w102 w100 w96 "` | `w1` / `02 w` / `100` / ` w9` / `6 ` |
| `tight` | 同上，池 6 块 × 4 条 | **1** | 同 `ref` | 同 `ref` | 与 `ref` 逐条相同 |
| `string_only_w5` | `stop="w5"` | 0 | `[102,100,96,5]` | `"w102 w100 w96 "` | `w10` / `2 w10` / `0 w9` / `6 ` |
| `both_same_token` | `stop="w5"` + `stop_token_ids=[5]` | 0 | `[102,100,96,5]` | `"w102 w100 w96"` | `w10` / `2 w10` / `0 w9` / `6` |
| `idstop` | `stop="w5 w5 w5"` + `stop_token_ids=[5]` | 0 | `[102,100,96,5]` | `"w102 w100 w96"` | `w1` / `02 w` / `100 w96` |
| `tight_idstop` | 同上，池 6 块 × 4 条 | **1** | 同 `idstop` | 同 `idstop` | 与 `idstop` 逐条相同 |

**第一条：抢占确实落在"扣着字符"的时刻，holdback 越过重 prefill 原样保留。**
`tight` 臂的抢占记录（seq 6，`completion=3`）在那一刻 `emitted_len=6`、`text_len=13`、`heldback="100 w96"`、
`_committed=3`、`_frozen=False`——即已经收下 3 个补全 token，只发出 6 个字符，还有 7 个字符扣在窗口里
（holdback 上限是 10，`_safe_prefix` 按 `len(text) - 10` 截，实际扣 7 是因为文本才 13 字符）。
重 prefill 之后 `update()` 收到的还是同一份 `completion_token_ids`（`_committed` 已等于 3，`_commit` 是空操作），
后续增量 `' w9'`、`'6 '` 与 `ref` 逐条相同：**不重发、不丢字**，`"".join(deltas) == 最终文本`，
且没有任何一条增量包含完整停串（`stop_leaked_in_stream=False`）。

**第二条：holdback 的窗口是"文本尾部"，不是"token 尾部"，所以扣的字符数会随文本增长而变。**
`ref` 的 5 条增量长度是 2/3/3/1/2（最大 4），`text_len - emitted_len` 从 11 缩到 7 再回到 10：
`_safe_prefix`（`detokenizer.py:125-137`）先剥尾部 `U+FFFD`、再扣 `holdback` 个字符，
两者都作用在**字符**上。抢占发生在文本 13 字符、扣 7 字符的时刻，重 prefill 不改变这个计数，
因为它只依赖 `_text` 与 `emitted`，与调度状态无关。

**第三条：`stop` 与 `stop_token_ids` 在同一个 token 上命中时，id 路径胜出（尾部分隔符被丢掉）。**
`string_only_w5` 只给字符串：停止在 `[102,100,96,5]`，文本 `"w102 w100 w96 "`（**保留** `w5` 前的空格，
因为字符串裁剪切在 `"w5"` 的起始位置）。`both_same_token` 同时给 `stop="w5"` 与 `stop_token_ids=[5]`：
停止在**同一个** token 上，但文本是 `"w102 w100 w96"`（**没有**尾部空格）——这正是 id 裁剪的特征：
`finalize` 走 `decode(token_ids[:-1]).rstrip()`。机制在 `update()`（`detokenizer.py:199-206`）：
尾部 token 是 stop id 时它**临时扣住**不 commit，所以字符串路径在这一步看不到 `w5`，
`_finish_reason`（`scheduler.py:181-182`）返回 `"stop"`，`finalize` 的 id 分支（`detokenizer.py:235-256`）再把它切掉。
两条路径不会叠加成"少切一个空格多切一个 w5"之类的错位：要么 id 裁剪、要么字符串裁剪，先到者决定文本末尾。

**第四条：停条件的"形状"改变命中时刻，但两条路径都只切一次。** `stop="w5 w5 w5"` 要等 3 个 `w5`（6 个补全 token），
`stop="w5"` 或 `stop_token_ids=[5]` 在第 4 个 token 就命中；`idstop` 臂（两者都给，字符串更长）也在第 4 个 token 命中，
说明 id 门控先于字符串门控，且命中后 `_frozen=True`，后续 token 不再进入文本（各臂 `completion` 长度分别为 6 和 4 即证）。

**第五条：紧臂（4 条同 prompt、池 6 块）每臂 1 次抢占，结果与 roomy 参考逐位相同。**
`tight` / `tight_idstop` 各 4 条请求的 ids、文本、`reason` 全部等于对应参考，收尾 `free=6/6`、`kv_cache_usage=0.0`。
抢占没有把"部分匹配"变成"静默丢字"或"重复前缀"。

caveats:

- 合成小模型：toy tokenizer、`eos=-1`、`ignore_eos=True`；只比 ids/文本/增量，不比 logits；
- 没有性能数字：本轮是 release-safety 文档记录，未跑门禁，B8 复用上次公开中位数；
- 每个紧臂只出现 **1 次**抢占，没覆盖"同一请求被抢占多次且每次都停在部分匹配上"；
- 没测含 `U+FFFD`/多字节字符的 stop 串与 `_safe_prefix` 的交互（§7.237 caveat 6 仍开着），
  也没测 `min_tokens` 窗口与 holdback 同时生效的组合；
- 结果对入队顺序敏感，不保证跨进程逐位复现；只测单线程 CPU，无 TP>1、无 async 引擎。

探针：`/data/home/lucasbai/dsh_output/021632/holdback_preempt/{holdback_preempt_probe.py,holdback_preempt_probe.json}`。
### 7.246 多字节 stop 串 × `_safe_prefix`：holdback 按**字符**算（`"中文"` 扣 1 个字符，不是 5 个字节），被切开的字符先被 `_commit` 压住、从不进流；剥 `U+FFFD` 那一步只在**整段重解兜底**分支里可观测（换回旧算式会放出停串首字符）

§7.237 的 caveat 6 一直开着："没测含 `U+FFFD`/多字节字符的 stop 串与 `_safe_prefix` holdback 的交互"。
本轮把它量掉：桩 tokenizer 的 id 装的是**原始 UTF-8 字节片段**（`1 → e4`、`2 → b8 ad`，单独解出 `U+FFFD`、
合起来才是 `中`），所以"一个字符被切到两个 token 上"是真实发生的，而不是伪造的标志位。
同时把 `_safe_prefix`（`detokenizer.py:125-137`）里"先剥尾部 `U+FFFD`、再扣 holdback"两步的旧算式
（直接按 `len(text)` 扣）在同一份数据上并排算出来对照。

**静态面。** `_holdback = max(len(s) for s in stop) - 1`（`:60`）对 stop 串取的是 `len(str)`，即**字符**数；
`_safe_prefix` 的 `end` 先 `len(text.rstrip("\\ufffd"))`、再减 `_holdback`；`_commit`（`:161-176`）在
`final=False` 时看到解出的增量以 `U+FFFD` 结尾就**不提交**、等下一个 token；`update`（`:195-214`）的顺序是
"commit → `_first_stop` → 发 `_safe_prefix`"，所以命中停串的那一步**先冻结再取前缀**；`finalize`（`:216-276`）
的最后一行才 `text.rstrip("\\ufffd")`。

**holdback 的单位是字符。** 五个 stop 串的实测：

| stop 串 | `len()`（字符） | UTF-8 字节 | `_holdback` | 若按字节算 |
| --- | --- | --- | --- | --- |
| `"w5 w5 w5"` | 8 | 8 | 7 | 7 |
| `"中"` | 1 | 3 | **0** | 2 |
| `"中文"` | 2 | 6 | **1** | 5 |
| `"中文。"` | 3 | 9 | **2** | 8 |
| `"中a文"` | 3 | 7 | **2** | 6 |

**六个臂的流式结果**（桩 id 序列逐步喂给 `update`，最后 `finalize`；`joined = "".join(frames)+final`）：

| 臂 | stop 串 | holdback | 逐步 frame | `joined` | 结尾状态 |
| --- | --- | --- | --- | --- | --- |
| `multibyte_stop` | `"中文"` | 1 | `''` / `''` / `''` / `''` | `""` | `frozen`，`by_stop=True` |
| `single_char_stop` | `"。"` | **0** | `''` / `中` / `''` / `文` / `''` | `"中文"` | `frozen`，`by_stop=True` |
| `ascii_prefix_stop` | `"a中"` | 1 | `''` / `''` / `''` / `''` | `""` | `frozen`，`by_stop=True` |
| `nonmatching_multibyte` | `"中文"` | 1 | `''` / `''` / `中` | `"中z"` | `by_stop=False` |
| `fallback_fffd` | `"bc"` | 1 | `''` / `''` / `''` | `""` | `frozen`，`by_stop=True` |
| `literal_fffd_stop` | `"\ufffd"` | **0** | `''` / `''` | `""` | `frozen`，`by_stop=True` |

`multibyte_stop` 的 `_text` 轨迹是 `"" → 中 → 中 → 中文`：第 3 步只到了 `文` 的第一个字节（`e6`），
`_decode_pending` 解出 `中` + `U+FFFD`，`_commit` 因尾部 `U+FFFD` 拒收，`_text` 停在前一步的 `中`；
第 4 步补齐 `96 87` 才一次收进 `文` 并立刻命中停串。七条臂的 `frames_with_fffd` 记录全为空——
**没有任何一帧含 `U+FFFD`，也没有任何一帧含停串的首字符**。

**第一条：holdback 按字符算，多字节 stop 只扣"一个字符"，不是"几个字节"。**
`stop="中文"`（6 字节）扣 1、`"中文。"`（9 字节）扣 2；若按字节扣会变成 5 和 8。差别在短补全上会变成
"整段发不出去"：`"中文。"` 3 个字符、字节口径的 holdback 是 8，`len(text) - 8` 恒为 0，文本要到 8 个字符以后
才有第一个增量；字符口径下第 1 个字符就按规则放出（`multibyte_stop` 配合 `nonmatching_multibyte`：
非停串文本 `中z` 的两帧是 `''`、`中`，`finalize` 补 `z`，延迟正好一个字符）。

**第二条：正常流式路径里 `_text` 永远不会以 `U+FFFD` 结尾，所以 `_safe_prefix` 的剥字符分支在流上是死代码。**
`_commit` 的 `not final and text.endswith(U+FFFD)` 提前返回，把不完整的字符挡在 `_text` 之外；六个臂里
`_text` 每次被观测都以完整字符结尾（`multibyte_stop` 第 3 步是 `中`，不是 `中\ufffd`）。
这个分支唯一的可观测入口是 `_commit` 的**整段重解兜底**（`:163-168`，源码里标了 `pragma: no cover`）：
只要 `_decode_pending` 返回 `None`，`_text` 就被整段 `decode` 覆盖，尾部 `U+FFFD` 会留下来。

**第三条：把兜底分支构造出来以后，旧算式与新算式的差别就是"停串首字符是否被放出"。**
`fallback_fffd` 臂的桩让 `decode([1])` 解 `a`、`decode([1,2])` 解 `b\ufffd`（不以 `a` 开头 → 两次前缀检查失败
→ 整段重解），第 2 步 `_text` 就是 `b\ufffd`。此时 `stop="bc"`、holdback 1：

| 步 | `_text` | 实际 frame | 旧算式会发的字符 |
| --- | --- | --- | --- |
| `[1]` | `a` | `''` | `''` |
| `[1,2]` | `b\ufffd` | `''` | **`b`**（停串首字符） |
| `[1,2,3]` | `bc` | `''` | `b` |

第 2 步旧算式 `len("b\ufffd") - 1 = 1` → 发 `b`，正是停串 `"bc"` 的第一个字符；新算式先剥掉 `U+FFFD`
（剩 `b`，长度 1）再扣 1 → 空串。第 3 步补齐成 `bc` 后 `_first_stop` 命中、`_frozen=True`，`joined` 是空串。
所以注释里那句"扣在 `U+FFFD` 上等于少扣一个真实字符"在**这条路径上**是可复现的；`decode` 调用序列
（`[1]`、`[1,2]`、`[1,2,3]`）也确认两次都走了整段重解，没有一次正常的窗口增量。

**第四条：holdback=0 的单字符多字节 stop 也安全，靠的是 `update` 里"先扫后发"的顺序，不是 holdback。**
`single_char_stop`（stop `"。"`）的 frame 序列是 `''`/`中`/`''`/`文`/`''`：`。` 到达的那一步先被 `_commit`
收进 `_text`、随即被 `_first_stop` 命中并 `_frozen`，`update` 返回的是停串**之前**的前缀，所以 `。` 一个字节也没进流；
旧算式在第 5 步会给出 `中文。`（整段），差别同样只体现在"扫之前 vs 扫之后"。反过来，`"a中"` 臂说明 holdback=1
的代价是**多压一个字符**：第 1 步 `_text="a"` 就发不出 `a`，尽管那时还没有任何 `中` 的迹象。

**第五条：stop 串本身等于 `U+FFFD` 时，命中被推迟到"坏字节后面还有 token"**
（`literal_fffd_stop`：id 7 是孤立 `0xff`）。第 1 步 `update([7])` 返回空串且 `_text` 仍为空（拒收尾部 `U+FFFD`），
第 2 步补上 `z` 后 `_text="\ufffdz"`、`_first_stop` 在 0 命中并切空。若补全正好停在坏字节上，
`finalize` 的 `_commit(final=True)` 会收下它并在 `rstrip` **之前**做停串搜索，三种 reason
（`length`/`stop`/`None`）实测都是 `final=''`、`by_stop=True`——字符串停条件在 `finalize` 里不按 reason 门控
（与 §7.245 的 id 裁剪不同），这是注释里写明的 legacy 行为。

caveats:

- 全部是桩 tokenizer（id → 原始字节片段），没有在 Qwen 的 BPE 上复现；toy 词表本身是 ASCII 的 `w<id>`，
  引擎级 HTTP 流跑不出多字节补全，所以本节没有 `AsyncLLMEngine` 实测；
- `fallback_fffd` 臂是**构造**出来的（桩故意让窗口不以上下文为前缀），它证明的是兜底分支的行为，
  不是真实 tokenizer 会走这条路的证据（§7.237 的 finding 2 仍然成立）；
- 只比 frame/文本/`_text`，没有量时间；holdback 按字符数计的代价（多压 1 个字符）没有折算成延迟；
- stop 串与 `min_tokens` 保护区同时生效、以及 stop 串重叠（`"中文"` 与 `"中文。"` 同时给）仍未测；
- 结果对喂入顺序敏感，不保证跨进程逐位复现；单线程、无 TP>1、无 async 引擎。

探针：`/data/home/lucasbai/dsh_output/023827/fffd_stop/{fffd_stop_probe.py,fffd_stop_probe.json}`。
### 7.247 `min_tokens` 保护区 × 停串：floor 的分界是**精确**的（起点早一个字符就永不生效）；窗口没填满时 `finalize` 仍按 legacy 裁停串，但流式早已把**整个停串**发上线——`"".join(deltas)` 比最终 `text` 长 10 个字符，且 `finish_reason` 被翻成 `stop`

§7.237 只把 `min_tokens` 量到"保护区挡住了 stop 串"和"窗口填满时停串被跳过"，没量**floor 的边界在哪**，
也没量"窗口没填满就结束时"流式与最终文本是否还一致。本轮两层一起量：桩 tokenizer 上逐 token 记录 `_floor`
的返回值（`n_tokens / floor / len(text)`），再用真引擎的 `AsyncLLMEngine` 把同一请求流式与非流式各跑一遍、
比对 `"".join(deltas)` 与最终 `text`。

**静态面。** `_floor`（`detokenizer.py:75-119`）在 `min_tokens <= 0` 时返回 0；在 `len(token_ids) < min_tokens`
时返回 `len(text)`（"整段都受保护"，`text.find(s, len(text))` 只能匹配到末尾，而非空停串匹配不到）；
窗口填满后返回 `decode(token_ids[:min_tokens])` 与 `_text` 的**公共前缀长度**，并缓存。`update`（`:195-214`）把
这个 floor 交给 `_first_stop`，即"停串只允许在 floor 之后结束"。`finalize`（`:216-276`）在
`len(token_ids) >= min_tokens` 时照样用 `_floor`，**否则退回 `floor=0`**（注释里写明这是 legacy 截断：
窗口永远填不满，客户端也不该看到停串之后的文本）。

**桩上的 floor 边界**（id 1..5 各解一个字符 `a,b,c,d,e`，所以文本下标 = 已生成 token 数）：

| 臂 | stop 串 | `min_tokens` | `(n_tokens → floor)` | 逐步 frame | `"".join` | 停串是否进正文 |
| --- | --- | --- | --- | --- | --- | --- |
| `no_min` | `"abc"` | 0 | 0 / 0 / 0 | `''` / `''` / `''` | `""` | 否（`by_stop`） |
| `span_min2` | `"abc"` | 2 | 1→1，2→2，3→2，4→2，5→2 | `''` / `''` / `a` / `b` / `c` | `"abcde"` | **是**（起点 0 < floor 2） |
| `at_min2` | `"cde"` | 2 | 1→1，2→2，3→2，4→2，5→2 | `''` / `''` / `a` / `b` / `''` | `"ab"` | 否（起点 2 = floor 2） |
| `at_min3` | `"cde"` | 3 | 1→1，2→2，3→3，4→3，5→3 | `''` / `''` / `a` / `b` / `c` | `"abcde"` | **是**（起点 2 < floor 3） |
| `short_window` | `"cde"` | 10 | 1→1，2→2，3→3，4→4，5→5 | `''` / `''` / `a` / `b` / `c` | `"abc"`，最终 `text="ab"` | 裁了，但**流里已发 `c`** |

**引擎上的六个臂**（toy Qwen3，prompt `"w1 w2"` 补全 `[102,100,96]`=`"w102 w100 w96"`；
prompt `"w1 w2 … w10"` 在 `max_model_len=16` 下只剩 6 个补全位置，补全 `[100,96,5,5,5,5]`=`"w100 w96 w5 w5 w5 w5"`）：

| 臂 | 停条件 | reason | 补全 ids | 最终 `text` | `"".join(deltas)` | 相等 |
| --- | --- | --- | --- | --- | --- | --- |
| `plain` | 无 | length | 3 | `"w102 w100 w96"` | 同左 | ✅ |
| `stop_no_window` | `stop="w96"` | stop | 3 | `"w102 w100 "` | 同左 | ✅ |
| `window_filled` | 同上 + `min_tokens=2` | stop | 3 | `"w102 w100 "` | 同左 | ✅ |
| `trunc_no_min` | `stop="w5 w5"`，长 prompt | stop | 4 | `"w100 w96 "` | 同左 | ✅ |
| `trunc_unfilled` | 同上 + `min_tokens=10` | **stop** | **6** | `"w100 w96 "` | **`"w100 w96 w5 w5 w"`** | ❌ 多 10 字符 |
| `trunc_filled` | 同上 + `min_tokens=6` | length | 6 | `"w100 w96 w5 w5 w5 w5"` | 同左 | ✅（停串两遍都在正文里） |

**第一条：floor 的分界是精确的，不是"大约"。** `span_min2` 的 floor 从第 3 步起固定是 2（`"ab"`），
停串 `"abc"` 起点是 0 → `text.find("abc", 2)` 永远失败，请求不裁、继续跑完到 `"abcde"`；
`at_min2` 的停串 `"cde"` 起点正好 2 → 第 5 步 `find("cde", 2)` 命中、`joined="ab"`。
把 `min_tokens` 从 2 抬到 3（`at_min3`）只把 floor 挪到 3，同一个停串就**再也不会命中**——分界在字符级，
差一个字符就是"裁"与"不裁"的差别。

**第二条：跨边界的停串不是"晚裁"，而是"永不裁"。** `span_min2` / `at_min3` 到第 5 步 floor 仍是 2/3，
停串起点在 floor 之前，函数从此不再回头；引擎臂 `trunc_filled`（`min_tokens=6`）把这条放大成真文本：
最终 `text="w100 w96 w5 w5 w5 w5"`，停串 `"w5 w5"` 出现**两遍**，`finish_reason` 是 `length`。
这是设计取舍（保护区里的匹配不能遮蔽后面的合法匹配，`_floor` 的注释写的就是这个），但代价要写清楚：
**一旦停串起点落进保护区，它在这条请求里就彻底失效**，不是"等窗口过了再裁"。

**第三条：窗口没填满时，`finalize` 用 `floor=0` 补裁，但流式阶段一个字符都没少发——停串整串上线。**
`trunc_unfilled` 的 `min_tokens=10`、可用补全只有 6 个（`max_model_len` 截断），`len(token_ids)=6 < 10`：
流式期间每次 `update` 的 floor 都是 `len(text)`，`_first_stop` 什么都匹配不到，而 `_safe_prefix` 按 holdback 4
一路放行，6 条增量拼出 `"w100 w96 w5 w5 w"`；`finalize` 走 legacy 分支 `floor=0`、在文本下标 9 处找到
`"w5 w5"`、把最终 `text` 裁成 `"w100 w96 "`。于是同一请求的**流式输出比最终文本多 10 个字符，且多出来的
正是停串本身（`"w5 w5"` 加上下一个 `w`）**——"停串永不误发"在这条路径上不成立，`_emit` 也撤不回来
（§7.237 的"增量不会被撤回"边界在这里第一次被真实触发）。桩臂 `short_window` 是同一机制的 1 字符版本
（流里 `"abc"`、最终 `"ab"`）。

**第四条：这条路径的入口只有 `max_model_len` 截断（和 abort），不是 `max_tokens`。**
`SamplingParams.__post_init__`（`sampling_params.py:146`）强制 `min_tokens <= max_tokens`，
所以"正常长度结束"必然把窗口填满；`trunc_unfilled` 能构造出来，是因为 prompt 占掉 10 个位置、
`max_model_len=16` 只留 6 个补全位置，而 `min_tokens=10`。也就是说这是**长 prompt + 大 `min_tokens`** 的组合，
不是随手能配出来的，但它不需要任何异常注入。

**第五条：`finish_reason` 会被 `finalize` 的命中翻转。** `trunc_unfilled` 的调度器因 `max_model_len` 返回
`length`、补全只有 6 个 token（`max_tokens=10`），结果里的 `finish_reason` 却是 `"stop"`：
`llm_engine.py:231` 的 `reason = "stop" if detokenizer.finished_by_stop else (output.finish_reason or "stop")`
——`finalize` 在 legacy 分支里把 `finished_by_stop` 置了真，reason 就被改写。所以
**`finish_reason="stop"` 不等于"调度器因停条件结束"**，客户端拿到的 `token_ids` 长度也会比 reason 暗示的短。

**第六条：窗口填满且停串起点在 floor 之后时，行为与 §7.237 一致（流式 == 最终文本、流里无完整停串）。**
`stop_no_window` / `window_filled` / `trunc_no_min` 三臂 `concat == text`：holdback（`"w96"` 2 字符、
`"w5 w5"` 4 字符）恰好把停串压在检测点之后，检测发生在停串补齐的那一步，`update` 先扫后发，所以
多出来的前缀字符一个都没发。差异全部集中在"floor 挡住了检测、但没有挡住发送"的路径上。

caveats:

- 桩臂用的是"一 token 一字符"的拼接 tokenizer，floor 的字符级边界在真 BPE 上会换成"一 token 多字符"，
  边界值需要重测；引擎臂只有 toy 词表（`w<id>` 全是 ASCII）；
- `trunc_unfilled` 靠 `max_model_len` 截断构造，`abort`（客户端断开）走的同一 `floor=0` 分支没有实测；
- `min_tokens` 保护区与 holdback 的**代价**没量化：窗口内每步仍在发字符，holdback 只按停串长度扣，
  两者叠加时"多压多少字符"没有折算成延迟；
- 只比 frame/文本/reason，没有量时间；单线程、单引擎、无 TP>1；结果对入队顺序敏感；
- 本轮是 release-safety 文档记录，未跑门禁，也没有改代码——上面第一/三条是**契约违反的实测证据**，
  修法（窗口内也拦住发送，或 legacy 分支不翻转 reason）留给后续有性能变量的循环评估。

探针：`/data/home/lucasbai/dsh_output/030033/min_tokens_floor/{min_tokens_floor_probe.py,min_tokens_floor_probe.json,min_tokens_engine_probe.py,min_tokens_engine_probe.json}`。
### 7.248 `_requeue_unaccounted` 的三层实测：引擎自己的回滚让它**一次都不触发**（`calls=0`）；只有回滚里的 `abort` 也失败才留下孤儿——孤儿会让**下一次** `generate()` 以 `KeyError(seq_id)` 死掉，但引擎在一个 call 内就能自愈

`Scheduler._schedule` 的第一行（`scheduler.py:68`）调 `_requeue_unaccounted()`（`scheduler.py:141-164`），
docstring 描述的场景是"`schedule` 已经把 `num_scheduled_tokens` 记上、但这一步没走到 `postprocess`"，
即调度步被吞。前面几节量的是 KV 账、chunked prefill、抢占的代价，都没量过这条维修路径**什么时候真的会被用到**、
修完之后队列/块/抢占计数变成什么。本轮两层：part A 只碰调度器，手工制造"`schedule` 完不 `postprocess`"的步；
part B 在引擎层给 `ModelRunner.run` 注入异常，看真实失败回滚与维修函数谁先动手。结论先说：
**常规失败路径下维修函数是死代码（`calls=0`），唯一实测入口是"回滚自己也失败"**；而孤儿虽会毒死下一次
`generate()`，也只毒一次。

配置：`num_kvcache_blocks=8`、`kvcache_block_size=4`（池 32 token）、`max_num_seqs=2`、
`max_num_batched_tokens=16`、`max_model_len=16`；两条 seq 是 `w1 w2`（2 token）与 `w3 w4 w5`（3 token）。

| 观测点（part A） | `scheduled` | `running` 队列 | `num_scheduled_tokens`（seq0 / seq1） | 块（每条） | `free_blocks` | `num_preemptions` |
| --- | --- | --- | --- | --- | --- | --- |
| 首次 `schedule()` | `[0,1]`，`is_prefill=True` | `[0,1]` | 2 / 3 | 1 | 6 | 0 |
| 丢掉这一步（不跑 `postprocess`） | — | 仍 `[0,1]`，两条都 `RUNNING` | 2 / 3（没清） | 1 | 6 | 0 |
| 第二次 `schedule()` | `[1,0]`，`is_prefill=True` | `[1,0]` | 2 / 3（清零后重填） | 1 | 6 | 0 |
| `abort` 两条之后 | — | `[]` | 0 / 0 | 0 | 8 | 0 |

| 臂（part B） | 注入 | 首次 `generate()` | 失败后引擎状态 | 维修函数 | 第二次 | 第三次 |
| --- | --- | --- | --- | --- | --- | --- |
| `prefill_drop` | `ModelRunner.run` 第 1 次调用抛 `RuntimeError` | 抛 `RuntimeError` | waiting 0 / running 0 / free 8 | `calls=0` | `"w102 w100 w96"`（= clean） | — |
| `decode_drop` | 第 2 次调用抛 | 抛 `RuntimeError` | 0 / 0 / 8 | `calls=0` | `"w64 w65 w78"`（= clean_w3w4） | — |
| `orphan_abort_failed` | 第 1 次抛 + `Scheduler.abort` 首次也抛 | 抛 `RuntimeError` | 0 / **1** / **7** | `calls=1`，`requeued=[10]` | 抛 **`KeyError('10')`** | `"w41 w32 w49"`（= clean_w5w6） |
| `decode_orphan` | 第 3 次调用（首次 decode）抛 + `abort` 首次也抛 | 抛 `RuntimeError` | 0 / **1** / **7** | `calls=1`，`requeued=[13]` | 抛 **`KeyError('13')`** | `"w63 w63 w63"`（= clean_w7w8） |

**第一条：普通失败根本轮不到维修函数。** 引擎的 `except BaseException`（`llm_engine.py:239-253`）对
`waiting + running` 逐条 `scheduler.abort`（每条包 `try/except Exception: pass`），两次注入失败后
`state_after_failure` 全是 waiting 0 / running 0 / free 8、`num_preemptions` 0，下一次 `_requeue_unaccounted`
扫 `running` 里带 `num_scheduled_tokens` 的 seq 扫不到任何东西，`calls=0`。docstring 的前置条件
"调用者把这一步扔了"在引擎自己的异常路径上被回滚抢先满足了——维修函数只是**绕过 `LLMEngine` 直接驱动
scheduler**（或回滚失败）时的兜底。

**第二条：唯一实测入口是"回滚自己也失败"。** 两个 orphan 臂里 `Scheduler.abort` 的第一次调用也被注入抛异常、
被 `except Exception: pass` 吞掉，那条 seq 就留在 running、它的块没还（free 7 而不是 8），下一次 schedule
`calls=1`。也就是说这条维修路径的真实触发条件是 `abort` 失败，而 `abort` 失败本身是未定义行为——
量到的是"兜底兜底"的语义，不是常规路径的性能特征。

**第三条：孤儿的毒性正好一次。** 维修后 seq 被 `appendleft` 回 waiting、以 `is_prefill=True` 重新 prefill，
`postprocess` 产出后走到 `detokenizers[seq.seq_id]`（`llm_engine.py:221`）；那张表是**每次 `generate()` 新建的**
（`llm_engine.py:180`），孤儿不在里面，于是 `KeyError` 的键就是 seq_id（`'10'` / `'13'`）。第二次 call 抛
`KeyError` 后它自己的 `except BaseException` 回滚这次能正常 `abort`（注入只生效一次），状态清成 0/0/8，
第三次输出与 clean 臂逐字一致、reason 同为 `length`。所以 `llm_engine.py:239-253` 那句
"because nothing ever dequeues it, every later call would die the same way"偏悲观：**只会死一次**，
第二次的 rollback 顺手把孤儿收了。

**第四条：维修 = `preempt` 的三件套减去抢占计数。** `scheduler.py:158-164` 的五个动作（移出 running、
`status=WAITING`、`is_prefill=True`、`num_scheduled_tokens=0`、`deallocate`）与 `preempt`（`scheduler.py:166-172`）
完全相同，区别只是**不 `num_preemptions += 1`**。part A 实测 `num_preemptions` 恒 0：维修不记指标，
抢占率/吞吐报表里看不见它。

**第五条：队列顺序被反转。** `waiting.appendleft(seq)` 按 running 顺序逐条左插，`[0,1]` 变 `[1,0]`，
第二次 `schedule()` 的 `scheduled` 就是 `[1,0]`。输出正确性不受影响（两条都重新 prefill），
但同批请求的相对次序会变——对入队顺序敏感的批处理/复现性要记一笔。

**第六条：账是平的，代价是整条重 prefill。** 维修先 `deallocate`、下一轮再 `allocate`，part A 第二次
`schedule()` 后 free 仍 6、每条仍 1 块，与第一次完全相同；`num_tokens` 没变（2 / 3），
`num_cached_tokens` 仍是 0（part A 的 prefill 没真跑 forward，账面上从来没有 cached token）。
所以这条路径不泄漏块、也没有让 `num_tokens` 越过已有 KV（docstring 担心的"被当成 decode 步进"没有发生），
代价是"把已经丢弃的那一步的 prefill 全部重算"。

**第七条：decode 中途的孤儿也能自愈到正确文本。** `decode_orphan` 在第一次 decode 的 forward（第 3 次调用）
失败，此时 `num_cached_tokens > 0`、已产出 1 个 token；维修函数不看 cached、整条重新 prefill（含已生成的 token），
第三次结果 `"w63 w63 w63"` 与 `clean_w7w8` 逐字相同。说明"整条重算"在语义上是正确的——即便它把已经算过的
KV 全扔了、且这条 seq 的输出已经丢过一次。

caveats:

- 异常是**注入**的（monkeypatch `ModelRunner.run` / `Scheduler.abort`），不是真 OOM/超时/客户端断开，
  真实触发时序可能不同；`abort` 失败被 `except Exception: pass` 吞掉这件事本身也没在日志里留痕；
- toy 模型 + `w<id>` 词表，只有 2 条 seq、8 块，没有并发、没有 `AsyncLLMEngine`、没有 TP>1；
- part A 是纯账目观测（不跑 forward），`num_cached_tokens` 恒 0，无法展示"丢掉的 decode 步已有 KV"的块拷贝代价；
- `orphan_abort_failed` / `decode_orphan` 的 `KeyError` 是**未定义行为**的实测，不是承诺；
- 只比状态/文本/ids/reason，没有量时间；重 prefill 的代价没有折算成延迟；
- 本轮是 release-safety 文档记录，未跑门禁、未改代码；`llm_engine.py:239-253` 的注释比实测悲观一个 call，
  属于注释该收紧（不是行为缺陷），修法留给后续有性能变量的循环。

探针：`/data/home/lucasbai/dsh_output/032258/requeue/{requeue_probe.py,requeue_probe.json}`。
### 7.249 `abort` 的两个面：调度器上是幂等的"半个清理"（四种入口状态都不泄漏、不双释放、不抛），detokenizer 上却**不做 reason 门控**地回溯裁停串——abort 能把已经流出的字符从最终文本里收回，而同批另一个请求的输出会被整批丢弃（`KeyError(seq_id)`）

§7.247/§7.248 都把 `abort` 当作"回滚用的工具"顺手调用，没量过它自己：`Scheduler.abort`（`scheduler.py:38-49`）
只做三件事（两个队列里 `remove`、`if seq.block_table` 才 `deallocate`、盖 `FINISHED`/`abort`），
而 `IncrementalDetokenizer.finalize` 的停串搜索不看 `reason`。本轮分三层量：
part A 调度器的四种 abort 入口状态；part B 桩 tokenizer 上 `finalize(reason="abort")` 的三类停串形态；
part C 引擎层在 `generate()` 步进中取消请求。结论：**调度器侧是安全的幂等操作，detokenizer 侧与引擎侧不是**。

| 入口状态（part A） | abort 前 | abort 后 | 该 seq 的残留 |
| --- | --- | --- | --- |
| `waiting_never_scheduled`（只入队） | free 8，waiting `[0]` | free 8，两队列空 | `FINISHED` / `abort`，块 0 |
| `running_dropped_step`（schedule 过、没 postprocess） | free 6，各 1 块，计数 2/3 | free 8，两队列空 | `FINISHED` / `abort`，**`num_scheduled_tokens` 仍 2/3、`is_prefill` 仍 True** |
| `waiting_after_requeue`（`_requeue_unaccounted` 已还块） | free 8，waiting `[3]` | free 8，两队列空 | `FINISHED` / `abort`，块 0（`if seq.block_table` 挡住二次释放） |
| `double_abort`（同一 seq 连 abort 两次） | free 8 | free 8，无异常 | `FINISHED` / `abort` |
| `schedule_after_abort`（abort 完再 schedule） | 队列空 | 抛 `RuntimeError: scheduler has nothing to run` | — |

| 臂（part B，桩 tokenizer） | 停串形态 | `reason` | 流（deltas） | 最终 `emitted` | `finished_by_stop` |
| --- | --- | --- | --- | --- | --- |
| `abort_after_string_stop` | `stop=["cde"]`，流中已命中 | `abort` | `ab` | `ab` | True（命中时就已置） |
| `abort_unfilled_window` | `stop=["cde"]`、`min_tokens=10`（只 6 token） | `abort` | **`abcd`** | **`ab`**（比流短 2 字符） | **True**（abort 置的） |
| `stop_id_abort` | `stop_token_ids=[6]`（`###`） | `abort` | `abc` | **`abc###`** | False |
| `stop_id_stop` | 同上 | `stop` | `abc` | `abc`（id 文本被裁） | False |
| `stop_id_length` | 同上 | `length` | `abc` | **`abc###`** | False |

| 臂（part C，引擎） | 注入 | `generate()` 结果 | 之后状态 | 下一条 |
| --- | --- | --- | --- | --- |
| `abort_before_step`（入队后立刻 abort） | `abort_request(seq_id)` | 正常返回（seq 从未步进，不参与该次调用） | 0 / 0 / 8 | `"w41 w32 w49"` ✓ |
| `abort_first_step`（第一步前 abort） | `step` 钩子 | 抛 `RuntimeError: scheduler has nothing to run` | 0 / 0 / 8 | `"w64 w65 w78"` ✓ |
| `abort_mid_decode_of_pair`（两请求同批，第一次 decode 后 abort 其一） | `step` 钩子 | 抛 **`KeyError('11')`**，兄弟请求的结果一起丢失 | 0 / 0 / 8 | `"w63 w63 w63"` ✓ |

**第一条：调度器侧的 abort 是幂等的，块账不会错。** 四种入口状态（从没被 schedule、schedule 过但步骤被吞、
已被 `_requeue_unaccounted` 还过块、同一 seq 连 abort 两次）abort 后 `free_blocks` 都恰好回到 8，
没有二次释放、没有异常；两个队列的移除都包在 `try/except ValueError` 里，所以"不在队列"也被吞掉。
`waiting_after_requeue` 那一行是关键：`scheduler.py:46` 的 `if seq.block_table` 是防双释放的唯一闸门，
requeue 把 `block_table` 清空，abort 再看到空表就跳过 deallocate。

**第二条：abort 是"半个清理"，它不清 `num_scheduled_tokens`、也不复位 `is_prefill`。**
`running_dropped_step` 里两条已 `FINISHED` 的 seq 仍带 `num_scheduled_tokens=2/3`、`is_prefill=True`。
今天无害——它们已不在 `running`，`_requeue_unaccounted` 只看 `running`——但这是与 §7.248 同一类的不对称
（requeue 会把计数清零，`preempt` 和 `abort` 都不会）：任何"不按 status 而按计数遍历"的新代码都会中招。

**第三条：空调度器上 `schedule()` 抛异常而不是返回空批。** `scheduler.py:136` 的
`raise RuntimeError("scheduler has nothing to run")` 让"abort 完还能不能续跑"变成调用方的责任：
引擎的 `while not self.is_finished()` 保证了它不会在空队列上 schedule，但把 `schedule()` 当"取下一批"用的
外部调用方会拿到异常。part C 的 `abort_first_step` 就是这个异常从 `step()` 里冒出来的样子。

**第四条：`finalize` 的停串搜索**不看** `reason`，而 stop token id 的裁剪看。**
`detokenizer.py:233` 的 id 裁剪带 `reason in (None, "stop")` 门，`:262-270` 的字符串搜索没有。
于是 abort 时只要文本里出现过停串（哪怕过期、哪怕在保护区之外），`_text` 就被裁、`finished_by_stop` 被置真：
`abort_unfilled_window` 的 `emitted` 从 `"abcd"` 变成 `"ab"`。

**第五条：这个裁切能**回退**已经流出的字符。** `_emit` 无条件 `self.emitted = text`（`detokenizer.py:192`），
所以最终文本可以比已发送的 deltas 短：`abort_unfilled_window` 的 `stream="abcd"`、`emitted="ab"`，
客户端收到的四个字符里最后两个被"收回"却没有任何撤销帧——这是 §7.237 "增量不会被撤回"边界在 abort 路径上的
第二次触发（§7.247 是在 length 路径上）。

**第六条：abort 与 stop 在同一个 trailing stop id 上给出不同文本。** 同一 ids `[a,b,c,###]`：
`reason="stop"` → `"abc"`（裁掉 id 文本），`reason="abort"` 与 `reason="length"` → `"abc###"`。
length 保留是对的（§7.247 已确认 id 可能是普通内容），但**中途取消的客户端会看到正常结束者看不到的 stop token 文本**，
同一请求"取消"与"正常停"的完成文本因此不一致。这个差异是刻意的 reason 门控带来的副作用，值不值得给 abort 也裁，
需要一次带代码改动的循环来定。

**第七条：同步 API 上取消一个请求不是局部操作。** 两个请求同批时，在第一次 decode 之后 abort 其中一个，
兄弟请求会正常跑完，但结果被整批丢弃：`generate()` 在 `return [results[seq_id] for seq_id in order]`
（`llm_engine.py:258`）处以 `KeyError(seq_id)` 崩掉，因为被取消的 id 从来没有进过 `results`。
该异常在 `except BaseException` 回滚之外，所以不触发回滚——状态本身是干净的（0/0/8），
下一次 `generate()` 与 clean 臂逐字一致。也就是说**取消一个请求会让同批其他请求已完成的输出一起丢失**，
调用方只能整批重试。

caveats:

- abort 是在同一个线程里用 `step` 钩子注入的，不是真并发/客户端断开；`AsyncLLMEngine` 的
  `_finish(state,"abort")`（`async_engine.py:400-428`）只是读代码：它把 `reason` 原样写进 `RequestOutput`、
  不看 `finished_by_stop`，所以 async 路径不会有 §7.247 的 reason 翻转，但这一条没有实测；
- part B 是桩 tokenizer（一 token 一字符/一段），字符级边界在真 BPE 上要重测；
- toy 模型 + `w<id>` 词表，只有 2 条 seq、8 块，没有并发、没有 TP>1；
- 只比状态/文本/ids/reason，没有量时间；"abort 后重 prefill 的代价"没有折算成延迟；
- 本轮是 release-safety 文档记录，未跑门禁、未改代码；第三条的空 `schedule()` 抛异常是既有设计，
  不是本轮引入的缺陷，只是第一次被量到。

探针：`/data/home/lucasbai/dsh_output/034629/abort_semantics/{abort_probe.py,abort_probe.json}`。
### 7.250 KV 池的容量边界是"启动即拒"，不是"运行时失败"：下界由 `Config` 用 `ceil(max_model_len/block_size)` 挡住，`0`/`-1` 是两种不同的自动定容，调度器里那条 `RuntimeError("KV cache is too small…")` 只有绕过校验才够得着；顺带量到 scheduler-only 探针的 `Sequence.block_size` 陷阱

前几轮一直在"池子够用"的前提下量调度（§7.248 的 requeue、§7.249 的 abort 都只用到 2–8 块、8 块池）。
本轮反过来问：**池子开小了会怎样**——是启动时被拦，还是跑到一半炸？分三层量：
part A 只构造 `Config`（不建引擎）看拒绝消息；part B 用"刚好等于下界"的 4 块池跑调度器；
part C 用 `num_kvcache_blocks=0` 这个自动定容哨兵建真引擎，再补一个"装不下两条满长请求"的 5 块池。
结论：**下界是构造期校验，运行时那条防御分支在合法配置下不可达**；容量不足在合法范围内退化为
"等待/抢占"，输出与错误语义都不变——只有 `Sequence.block_size` 没发布的探针会自己造出一个假失败。

| 臂（part A，只构造 `Config`，`max_model_len=16`、`kvcache_block_size=4`、下界 4 块） | 结果 |
| --- | --- |
| `pool_2_of_4` | `ValueError: num_kvcache_blocks=2 cannot hold a single sequence of max_model_len=16 tokens at kvcache_block_size=4 (needs at least 4 blocks): raise num_kvcache_blocks to >= 4 or lower max_model_len` |
| `pool_3_of_4` | 同上，只是 `=3` |
| `pool_0_exact` | 通过；`num_kvcache_blocks` 保持 `0`（哨兵在 `ModelRunner.__init__` 里才解析） |
| `max_model_len_0` | `ValueError: max_model_len must be positive, got 0` |
| `max_num_seqs_0` | `ValueError: max_num_seqs must be positive, got 0`（先于块下界报出） |
| `blocks_negative_2` | `ValueError: num_kvcache_blocks must be -1 or >= 0, got -2` |

| 臂（part B，调度器，4 块池 = 下界） | 调度结果 | 池账 | 该 seq |
| --- | --- | --- | --- |
| `pool_full_blocks_arrival` 第一条满长（16 token） | `[0]` prefill | free 0 / 4，usage 1.0 | `num_blocks=4`、`blocks=4`、`num_scheduled_tokens=16` |
| 同上，随后再排一次 | `[0]` decode（无异常） | free 0 | — |
| 同上，新到一条 10 token | 该条留在 waiting，`blocks=0` | free 0，preemptions 0 | `WAITING`，`num_blocks=3` |
| `twin_8_over_8`（8 token 复用缓存过的 8 token） | `[3]` prefill | free 2 / 4，usage 0.5 | `num_blocks=2`、`num_cached_tokens=4`、`num_scheduled_tokens=4` |
| `prefix_9_over_8`（9 token 复用同一前缀） | `[5]` prefill | free 1 / 4，usage 0.75 | `num_blocks=3`、`num_cached_tokens=8`、`num_scheduled_tokens=1` |
| `defensive_error_bypass`（校验后把池改成 2） | **`RuntimeError: KV cache is too small to run a single sequence: 2 total blocks x 4 tokens, sequence 6 needs 3 blocks (raise num_kvcache_blocks or lower max_model_len)`** | free 2 / 2，usage 0.0 | 留在 `WAITING`、`blocks=0` |
| `abort_still_waiting`（池满时 abort 一个从未分块的等待者） | — | abort 前 free 0 → abort 后 **free 0** | `FINISHED` / `abort`，块 0 |

| 臂（part C，真引擎，`num_kvcache_blocks=0`，`max_model_len=16`、`max_num_seqs=2`） | 输出 | 之后状态 |
| --- | --- | --- |
| `clean` `"w1 w2"` | `"w102 w100 w96"`，`length` | 0 / 0 / **8 块**（0 哨兵解析成 8，不是 4） |
| `exact_fill` 10 token prompt + `max_tokens=6`（正好 16 = `max_model_len`） | `"w100 w96 w5 w5 w5 w5"`，`length` | 0 / 0 / 8，preemptions 0（最后一步用满池，长度结束后仍完整归还） |
| `batch_of_two` 两条同样的 10+6 | 两条文本逐字相同，`length`/`length` | 0 / 0 / 8，preemptions 0（8 块恰好装下 4+4） |
| `tight_pool` 换 5 块池跑同一对请求 | 两条文本仍逐字相同，`length`/`length` | 0 / 0 / 5，**preemptions 1**；之后 `"w102 w100 w96"` ✓ |

**第一条：容量下界是构造期硬校验，报错信息把三个量都点名了。** `2` 与 `3` 两个臂都在 `Config.__post_init__`
里被拒（`config.py:97-107`），消息里带着 `num_kvcache_blocks`、`max_model_len`、`kvcache_block_size` 与算出的
`needs at least 4 blocks`，并直接给出两条出路（抬块数或降 `max_model_len`）。也就是说**"池子小于一条满长序列"
这个状态在 API 层不可表示**，不会拖到第一次 `schedule()` 才炸。

**第二条：两个哨兵不是"最小值"，语义不同。** `num_kvcache_blocks=0` 表示"按 `max_model_len` 精确开池"，
实测在 `max_model_len=16`、`block_size=4`、`max_num_seqs=2` 下解析成 **8 块**——正好是
`max_num_seqs × ceil(max_model_len/block_size)`，即"每条序列都能满长驻留"的容量，而不是单条序列的下界 4。
`-1` 表示按可用显存估算，本轮没有实测（CPU 上会开出上千块，量它没有意义，只读代码：解析同样发生在
`ModelRunner.__init__`，`Config` 里两个哨兵都原样保留）。

**第三条：合法范围内的"装不下"是等待，不是错误。** 满长序列占满 4 块后，新到的 10 token 请求留在 `waiting`、
`block_table` 为空、`num_scheduled_tokens=0`，`schedule()` 只返回正在 decode 的那条，既不抛也不抢占
（`num_preemptions` 仍 0）。`scheduler.py:110-127` 的 prefill 侧 `break` 是背压，不是失败路径。

**第四条：前缀复用省的是"整块"，而且末块永不共享。** 8 token 的孪生请求只共享 1 块（`num_cached_tokens=4`、
只需再排 4 token、共 2 块、free 2）；9 token 对同一 8 token 前缀共享 2 块（`num_cached_tokens=8`、再排 1 token、
共 3 块、free 1）。这与 `BlockManager.can_allocate`（`block_manager.py:141-162`）里
"最多共享 `num_blocks-1` 块"的实现一致：末块可能还在被追加填充，共享它会让两条序列写同一块。

**第五条：运行时那条 `RuntimeError` 只有绕过校验才够得着，而且它本身是干净的。**
把已经通过校验的 `Config` 事后改成 2 块，`Scheduler.__init__` 照单全收，第一次 `schedule()` 才抛
`KV cache is too small to run a single sequence: …`；抛之前池子一块没动（free 2 / 2、usage 0.0），
请求留在 waiting。也就是说这条分支是**防御性断言**而不是正常容量路径，它把"配置非法"变成"首步显式失败"
而不是越界写——但它对调用方是 `RuntimeError` 而非 `ValueError`，语义上属于内部不变量被破坏。

**第六条：`num_kvcache_blocks=0` 的引擎能把池子用到最后一格而不出错。** 10 token prompt + 6 token 生成长度
正好 16 = `max_model_len`，最后一步需要第 4 块，`length` 结束之后 8 块全部归还（0/0/8、preemptions 0）。
同批两条同样的满长请求在 8 块池里恰好 4+4 住下，也不触发抢占。

**第七条：池子比"两条满长"小一点时，退化形式是抢占，不是失败。** 5 块池里同一对请求仍然逐字返回正确文本，
但中途记了 **1 次抢占**：两条 prompt 相同，前缀复用让第二条在第一条还没跑完时就挤进了 1 块的空间，
随后双方都要第 4 块、free 只剩 1，decode 侧的 `while not can_append` 把队尾那条抢占掉，等第一条结束后再放回。
对调用方这就是"慢一点"，没有任何错误或文本差异——`num_preemptions` 是唯一可见的痕迹（§7.248 已确认它不计 requeue）。

**第八条：`Sequence.block_size` 是 scheduler-only 探针的隐形陷阱，本轮第一次把它量出来。**
`Sequence.__init__` 把块大小从**类属性**抄进实例（`sequence.py:31-67`，类默认 256），而发布真实值的地方只有
`LLMEngine.__init__`（`llm_engine.py:38`）与 `ModelRunner.__init__`（`model_runner.py:74`）。不建引擎、
直接 `Scheduler(cfg)` + 手搓 `Sequence` 的探针因此会得到 `block_size=256` 的序列配 `block_size=4` 的
`BlockManager`：10 token 的序列 `num_blocks` 算成 **1**（正确是 3），调度器照单分配 1 块（配额被低估），
直到 `postprocess` 里的 `hash_blocks` 在 `block_manager.py:217` 抛 `IndexError: list index out of range`。
本轮的 `geometry_mismatch` 臂把这个假失败复现了一遍（`stale_num_blocks=1`，`published_num_blocks=3`），
正式臂则统一在文件头调用 `Sequence.set_block_size(cfg.kvcache_block_size)`。

**第九条：把 §7.248/§7.249 的调度器臂在正确几何下重跑，结论不变。**
`recheck_requeue`：两条 2/3 token 序列先排成 `[8,9]`（各 1 块、free 2），未 postprocess 再排一次被
`_requeue_unaccounted` 倒序成 `[9,8]`、仍 free 2、`num_preemptions` 仍 0——与 §7.248 逐项一致。
`recheck_abort`：abort 已分块者恰好归还其块（free 2→3→4），`num_scheduled_tokens=3`/`is_prefill=True` 的残留
照旧，重复 abort 是 no-op；池满时 abort 一个从未分块的等待者 `free` 前后都是 0（`abort_still_waiting`）。
需要说明的是 §7.248 用的是 2/3 token 序列，在 256 与 4 两种几何下都只占 1 块，所以它当时引用的
块数/free 值不受这个陷阱影响；受影响的是"块数"这类需要换算的量，本轮起统一显式发布。

caveats:

- toy 模型 + `w<id>` 词表，池子只有 4/5/8 块、最多 2 条序列，没有并发批、没有 TP>1；
- `-1`（按可用内存定容）没有实测，只读代码；CPU 上它会开出上千块，量不出边界行为；
- `tight_pool` 的"1 次抢占"是从 `num_preemptions` 与池账反推的路径，没有逐步打印调度决策；
- part A 只验证构造期消息，没有验证 `LLM(...)` 把这些 `ValueError` 原样透出（引擎层会包一层，未测）；
- 只比状态/文本/ids/reason/块账，没有量时间；"抢占一次"的延迟代价没有折算；
- 本轮是 release-safety 文档记录，未跑门禁、未改代码；第八条的探针陷阱是本轮发现的**测量缺陷**，
  不是被测代码的缺陷（真实引擎总会发布块大小）。

探针：`/data/home/lucasbai/dsh_output/040900/kv_capacity/{capacity_probe.py,capacity_probe.json}`。
### 7.251 输入边界的三种处理并存：超长/空 prompt 被**拒绝**（但"16 token / max_model_len 16"的报错读起来像通过），`max_tokens` 超出剩余预算被**静默截断**（10+10 与 10+6 返回逐字相同），只有 15 token 那条才真正剩 1 个槽位

§7.250 量的是"池子"这一侧的边界，本轮量"请求"这一侧的边界：一条 prompt 到底能有多长、`max_tokens`
超出 `max_model_len` 剩余额度时是被拒还是被截、非法 `SamplingParams` 在哪一层被拦。四组臂都建在
`max_model_len=16`、`kvcache_block_size=4`、`num_kvcache_blocks=0`（解析成 8 块）的 toy 引擎上，
每个失败/边界臂之后都补一条 clean 请求确认状态自愈。

| 臂（part A，prompt 长度） | 结果 | 之后状态 | 下一条 |
| --- | --- | --- | --- |
| `prompt_17`（17 token > 16） | `ValueError: prompt has 17 tokens, max_model_len is 16` | 0 / 0 / 8 | `"w102 w100 w96"` ✓ |
| `prompt_16_exact`（**正好** 16 token） | **`ValueError: prompt has 16 tokens, max_model_len is 16`** | 0 / 0 / 8 | — |
| `prompt_15_one_slot`（15 token + `max_tokens=5`） | 通过，返回 **1** 个 id `w50`，`length` | 0 / 0 / 8 | — |
| `empty_prompt`（`""`，0 token） | `ValueError: prompt must contain at least one token` | 0 / 0 / 8 | `"w102 w100 w96"` ✓ |

| 臂（part B，`max_tokens` 预算） | 请求 | 实际返回 | `finish_reason` |
| --- | --- | --- | --- |
| `budget_overrun` | prompt 10 token + `max_tokens=10`（名义 20 > 16） | **6** 个 id：`w100 w96 w5 w5 w5 w5` | `length` |
| `budget_exact` | prompt 10 token + `max_tokens=6`（正好 16） | **6** 个 id：`w100 w96 w5 w5 w5 w5` | `length` |

| 臂（part C，`SamplingParams` 构造） | 结果 |
| --- | --- |
| `max_tokens_0` / `max_tokens_negative` | `ValueError: max_tokens must be >= 1` |
| `temperature_negative` | `ValueError: temperature must be >= 0` |
| `top_p_above_1` | `ValueError: top_p must be in (0, 1]` |
| `min_above_max`（`min_tokens=5, max_tokens=2`） | `ValueError: min_tokens must be in [0, max_tokens]` |
| `top_k_0` | **不报错**，静默归一成 `top_k=-1`（"disabled" 的另一种拼写） |
| `min_tokens_0` | 通过（默认值） |
| `abort_request(987654)`（不存在的 seq_id） | **不报错**，两个队列都扫一遍后静默返回 |

**第一条：prompt 的闸门是 `>=`，也就是必须给生成留至少一个槽位，而不是"不得超过"。**
`llm_engine.py:78` 的 `if len(prompt) >= self.config.max_model_len` 决定了 16 token 对 16 token 的
`max_model_len` 会被拒——只剩 0 个生成槽位的请求在构造 Sequence 之前就被挡掉（注释写明理由：调度器
放不下会先抢占再死锁）。15 token 那条臂是边界的另一侧：它被允许，并要求 5 个 token 时只回来 1 个。

**第二条：这条拒绝的消息读起来不像拒绝。** `prompt has 16 tokens, max_model_len is 16` 把两个相等的数
并排放出来，没有说"必须小于"，也没有说"要给生成留一个槽位"；调用方（尤其按 400 重试的客户端）很容易
把它当成"正好卡在边界上应该通过"。同一个 `>=` 与同一句文案在 HTTP 层复制了两份
（`api_server.py:416-421`、`:569` 的 chat 分支），所以两种传输的行为一致——这是**一致性**的优点，
但错误文案的歧义也被复制了两份。

**第三条：空 prompt 由更下一层拒绝，消息是清楚的。** 0 token 能过 `0 >= 16` 的比较，落到
`Sequence.__init__`（`sequence.py:34`）抛 `prompt must contain at least one token`；HTTP 层另有一份
`length == 0` 的 400（`api_server.py:413-418`），注释说明理由：否则会在 `StreamingResponse` 已经发出
200 之后才在引擎里失败。引擎这条兜底保证非 HTTP 调用方也拿到 `ValueError` 而不是一个空序列。

**第四条：`max_tokens` 超出剩余预算时是静默截断，不是拒绝。** `scheduler.py:176` 算
`length_limit = min(params.max_tokens, self.max_model_len - seq.num_prompt_tokens)`，所以
prompt 10 + `max_tokens=10` 与 prompt 10 + `max_tokens=6` 返回**逐字相同**的 6 个 id、同样的 `length`。
调用方无法从返回值区分"我要 10 个、被砍到 6"和"我本来就要 6 个"，也没有任何字段/警告标记这次截断。
与第一条对照：prompt 超长是硬拒绝，`max_tokens` 超预算是无声让步——同一个 `max_model_len` 的两侧
用了两种不同的策略。

**第五条：标量采样参数的校验在门口，派生预算的校验不在。** `SamplingParams.__post_init__` 拒掉
`max_tokens < 1`、`temperature < 0`、`top_p ∉ (0,1]`、`min_tokens ∉ [0, max_tokens]`，
`top_k=0` 则按注释里的意图归一成 `-1`（vLLM 用 0 表示 disabled，采样核把所有 `<= 0` 当"保留整行"），
`min_tokens=0` 是默认值。也就是说"字段本身不合法"会在建 Sequence 之前炸，而"字段合法但加起来超过
`max_model_len`"只会被悄悄削平。

**第六条：取消一个不存在的请求是 no-op。** `abort_request(987654)` 不抛异常：`llm_engine.py:109-114`
只是遍历 `waiting`/`running` 两个队列并按 `seq_id` 匹配，找不到就什么也不做。对客户端是好事
（取消已完成/未知 id 不该报错），但也意味着"取消成功"没有返回值可以确认。

**第七条：这些边界都不脏状态。** 每条拒绝/截断臂之后池账都是 0 / 0 / 8、`preemptions` 0、
`is_fatal` None，下一条 clean 请求与初始逐字相同 `"w102 w100 w96"`。第一条的守卫在 `add_request`
里、`Sequence` 构造之前，所以连一个块都没被记账；空 prompt 也一样（`Sequence.__init__` 抛在
`scheduler.add` 之前）。没有触发 §7.248 的 requeue 回滚路径，也没有留下孤儿序列。

caveats:

- toy 模型 + `w<id>` 词表，`max_model_len=16`、`max_num_seqs=2`、8 块，边界数字只在这个尺度上验证过；
- HTTP 层的两份守卫（`api_server.py:416-421`、`:569`）只读代码，没有起服务实测 400 响应体；
- 只测同步 `generate()`，`AsyncLLMEngine` 的提交路径（`_submit` 在 admission `try` 之外构造
  detokenizer）没有实测；
- `num_prompt_tokens` 与 `num_tokens` 的区别只按代码理解（前者是 prompt 长度，后者含已生成），
  没有专门构造"prompt 15 + 已生成 1"再追加的臂；
- 只比状态/文本/ids/reason，没有量时间；截断对吞吐的影响没有折算；
- 本轮是 release-safety 文档记录，未跑门禁、未改代码；第四条是既有设计（静默截断）第一次被量到，
  不是本轮引入的缺陷。

探针：`/data/home/lucasbai/dsh_output/043801/input_bounds/{input_probe.py,input_probe.json}`。
### 7.252 `seed` 能复现的只有"每请求生成器"：带 seed 的请求同引擎、跨引擎都逐 token 相同，greedy 与 top_k=1 下 seed 无效果；而不带 seed 的请求共用一条**进程全局** torch 流，构造第二个引擎会用 `seed_everything(config.seed)` 把它**倒回起点**——A 的下一条会原样复现自己的第一条，B 则接着同一条流往下走

§7.251 只碰"输入边界"，本轮把 `SamplingParams.seed` 的语义量清楚：注释说 `None` 保留"进程全局 RNG 流"、
非 None 才建每请求生成器（`model_runner.py:36-54`、`sampler.py:82-103`）。到底复现到什么程度？
part A 同引擎/不同 seed/greedy/seed=None；part B 两个独立引擎同 seed；part C 两个引擎在**同一条无 seed 流**上的顺序关系。
四组都用 toy 模型、`max_model_len=32`、`block=8`、`num_kvcache_blocks=0`（解析成 16 块）。

| 臂（part A，单引擎 `a`） | ids | 结论 |
| --- | --- | --- |
| `sampled_seed7_run1` | `[123, 88, 104, 100, 110]` | — |
| `sampled_seed7_run2` | `[123, 88, 104, 100, 110]` | 与 run1 **逐 token 相同** |
| `sampled_seed8` | `[7, 26, 45, 77, 98]` | 与 seed=7 **不同** |
| `greedy_seed7` | `[102, 100, 96, 5, 5]` | — |
| `greedy_seed8` | `[102, 100, 96, 5, 5]` | greedy 下 seed **被忽略** |
| `topk1_seed7` / `topk1_seed8` | `[102, 100, 96, 5, 5]` / 同 | `temperature=1.0, top_k=1` 仍是 argmax，seed 无效果 |
| `noseed_run1` | `[123, 1, 52, 115, 59]` | — |
| `noseed_run2` | `[42, 11, 52, 3, 55]` | 与 run1 **不同**（全局流前进） |

| 臂（part B，两个引擎同 seed=7） | ids | 结论 |
| --- | --- | --- |
| `engine_b_seed7` | `[123, 88, 104, 100, 110]` | 与引擎 `a` 的 seed=7 **逐字相同** |
| `engine_b_seed7_again` | `[123, 88, 104, 100, 110]` | 自身也稳定 |
| `cross_engine_seed7_same` | `true` | 带 seed 的请求与引擎实例无关 |

| 臂（part C，`a` 先跑三条无 seed，再构造 `b`） | ids | 结论 |
| --- | --- | --- |
| `a_u1` | `[123, 1, 52, 115, 59]` | 全局流第 1 次抽样 |
| `a_u2` | `[42, 11, 52, 3, 55]` | 全局流第 2 次 |
| `a_seed7` | `[123, 88, 104, 100, 110]` | 每请求生成器，**不动**全局流 |
| `a_u3` | `[107, 65, 27, 71, 27]` | 全局流第 3 次 |
| **构造 `b`** | — | `LLMEngine.__init__` 调 `seed_everything(config.seed)`（`llm_engine.py:41`） |
| `a_u_after_b` | **`[123, 1, 52, 115, 59]`** | **复现 `a_u1`**：`a` 的流被倒回起点 |
| `b_u1` | `[42, 11, 52, 3, 55]` | 接着同一条共享流：等于 `a_u2` |
| `b_u2` | `[107, 65, 27, 71, 27]` | 等于 `a_u3` |
| `a_u_after_b2` | `[15, 38, 62, 15, 85]` | 共享流继续前进（不是各自独立两条流） |
| `a_seed7_again` | `[123, 88, 104, 100, 110]` | 重置对带 seed 请求**无影响** |

**第一条：带 seed 的请求是严格可复现的，而且与引擎实例无关。** 同一引擎两次、以及两个独立引擎各跑一次
`temperature=1.0, seed=7`，返回的 5 个 token 完全一致；换成 seed=8 就不同。这与实现一致：`mix_seed_with_step`
把 `(seed, 已完成 token 数)` 混成每步的生成器种子（`model_runner.py:36-54`），`_seeded_multinomial` 对每一行
新建 `torch.Generator` 并 `manual_seed`（`sampler.py:82-103`），所以每次抽样都是
`(seed, step, 该行 probs)` 的纯函数，不读全局状态、也不受同批其他行影响。

**第二条：greedy 与 `top_k=1` 下 seed 没有可观察效果。** `temperature=0` 走 argmax，`_seeded_multinomial`
对 `greedy` 行直接取 argmax，根本不抽样；`top_k=1` 在 `temperature=1.0` 下分布退化成单点，取到的仍是 argmax。
两组 id 与 greedy 完全相同（`[102, 100, 96, 5, 5]`），seed=7 与 seed=8 无差别。也就是说
"设了 seed 就一定走随机路径"不成立——采样形状由 temperature/top_k 决定，seed 只在真正有随机性时才有意义。

**第三条：不带 seed 的请求共用一条进程级全局流，两次连续调用必然不同。**
`prepare_seeds` 对整批都无 seed 的请求返回 `None`（`model_runner.py:599-612`），采样退到
`torch.multinomial(probs, num_samples=1)`（`sampler.py:204`），消费的是 torch 的全局 RNG。
`noseed_run1` 与 `noseed_run2` 因此不同——这既是"随机"的来源，也是"不可复现"的来源：进程里任何别的
抽样（包括另一个引擎）都会推进或重置这条流。

**第四条：构造第二个引擎会把第一条引擎的无 seed 流倒回起点。** 这是本轮最意外的一条：
`LLMEngine.__init__` 在 `llm_engine.py:41` 无条件调用 `seed_everything(config.seed)`（`Config.seed` 默认 0，
`config.py:48`），它同时 `random.seed` / `np.random.seed` / `torch.manual_seed`。所以在 `a` 已经消费了
3 次无 seed 抽样之后构造 `b`，`a` 的下一条 `a_u_after_b` **逐 token 等于自己的第一条 `a_u1`**；
而 `b` 的第一条 `b_u1` 等于 `a` 的第二条、`b_u2` 等于 `a` 的第三条——说明两个引擎共用**同一条**全局流，
不是各自一条。对调用方这意味着：同一进程里"再起一个引擎"会静默改变已有引擎的随机输出序列，
且没有任何 API 提示；而无 seed 的生成本来就被文档当作"不可复现"，所以这个副作用不会报错，只会让
A/B 对比实验的随机基线悄悄错位。

**第五条：重置对带 seed 的请求完全无效，这正是隔离该副作用的手段。** `a_seed7_again` 在构造 `b` 之后
仍逐 token 等于构造之前的 `a_seed7`。所以"可复现"与"不受同进程其他引擎影响"两个性质只有带 seed 时才同时成立；
反过来说，凡是依赖无 seed 采样的对比（温度扫描、随机基线）都必须显式给 seed，否则第二个引擎一构造，
第一个引擎的流就被倒回。

**第六条：seed 的校验在门口，且 `bool` 被特意排除。** `seed=-1` → `ValueError: seed must be in
[0, 9223372036854775807]`；`seed=True` → `seed must be a non-negative integer`（`isinstance(True, int)`
为真，所以代码显式排除 `bool`）；`seed=1.5` 同样被拒；`seed=0` 通过并在 `prepare_seeds` 里按
`mix_seed_with_step(0, step)` 正常使用（0 不是"未设置"的哨兵，`None` 才是）。

**第七条：所有臂都不脏池。** 每个引擎结束时都是 0 / 0 / 16、`is_fatal` None，最后一条 clean 请求与初始一致；
seed 与 RNG 只影响采样到的 token，不影响调度器账目。

caveats:

- toy 模型 + `w<id>` 词表（128 词表），"跨引擎逐 token 相同"只在这个权重/词表上验证过；
- 只测 CPU、`enforce_eager=True`、单进程；`LLMEngine` 另有 worker 进程路径（`self.ps`）与 TP>1 没有实测，
  多 worker 下"全局流"是每进程一条还是会分叉，本轮没有量；
- `seed_everything` 也重置 Python `random` 与 numpy，本轮只观察了 torch 采样结果，没有单独验证另外两个；
- `top_k=1` 与 greedy 的输出相同是 toy 分布高度尖锐下的结果，真实模型上 `top_k=1` 与 argmax 数学等价，
  但本轮没有换温度扫描；
- 只比 ids/状态，没有量时间；seed 对吞吐无影响这一条没有折算成数字；
- 本轮是 release-safety 文档记录，未跑门禁、未改代码；第四条是既有实现（构造期 `seed_everything`）第一次被量到，
  不是本轮引入的缺陷。

探针：`/data/home/lucasbai/dsh_output/045946/seed_repro/{seed_probe.py,seed_probe.json}`。
### 7.253 分块 prefill 只切"队头"、预算只算 prefill：`max_num_batched_tokens=4` 把 10 token 的 prompt 切成 4+4+2 三步，但 KV 块在第一步就按整条序列（3 块）记账；同批到达的相同 prompt 不会共享（哈希发生在 postprocess），只有后到的那条才拿到 3 块共享；`max_num_seqs` 与 token 预算是两道独立的闸门

§7.252 是采样侧，本轮回到调度侧一个此前只按代码读过、没量过的机制：分块 prefill（chunked prefill）。
`Scheduler._schedule` 的 prefill 循环（`scheduler.py:74-101`）用 `remaining = max_num_batched_tokens - num_batched_tokens`
限制每一步排多少 token，并注释"只有队头可以被切分"。本轮用 `max_num_batched_tokens=4`、`kvcache_block_size=4`
把这条路径逼出来，顺带量批内重复 prompt 的共享时机。

| 臂（part A，`budget=4`、prompt 10 token、8 块池） | 本步排的 token | 该 seq | 池 |
| --- | --- | --- | --- |
| 第 1 pass | 4 | **`WAITING`**、`blocks=3`（已按整条 seq 分配）、`cached=4` | free 5 / 8 |
| 第 2 pass | 4 | 仍 `WAITING`、`cached=8` | free 5 |
| 第 3 pass | **2**（10−8） | `RUNNING`、`cached=10`、`is_prefill=False` | free 5 |
| 第 4/5 pass | 1 / 1（decode） | `cached=11/12` | free 5 |

| 臂（part B，`budget=4`、两条 10 token、12 块池） | 本步排的 token | a | b |
| --- | --- | --- | --- |
| 第 1 pass | `[4]` | `WAITING`、3 块、cached 4 | 0 块、cached 0（free 9） |
| 第 2 pass | `[4]` | `WAITING`、cached 8 | 0 块、cached 0 |
| 第 3 pass | **`[2, 2]`** | `RUNNING`、cached 10 | **`RUNNING`、3 块、cached 10**（free 8） |
| 第 4–6 pass | `[1,1]` | decode | decode |

| 臂（part C，真引擎 `budget=4`） | 结果 | 状态 |
| --- | --- | --- |
| `single`（10 token prompt + 2） | `"w100 w96"`、`length` | 0 / 0 / 8 |
| `three_long_prompts`（同批三条） | 三条都 `"w100 w96"`，顺序保持 | 0 / 0 / 8、preemptions 0 |
| `max_num_seqs=1`（三次单条） | 每条 `"w102 w100"` | 0 / 0 / **4**（0 哨兵 = 1×4） |

| 臂（part D，20 块池、`budget=16`、`max_num_seqs=2`、16 token prompt） | 排的 token | s1 / s2 / s3 | free |
| --- | --- | --- | --- |
| 同批 s1+s2 第一次 pass | `[s1]` 16 | s1 4 块 cached 16；**s2 0 块 cached 0** | 16 |
| 第二次 pass | `[s2]` **4** | s2 **4 块**（3 块共享 + 1 块新）、cached 16 | 15 |
| 第三条 s3 到达 | `[s1,s2]` 1+1（decode） | **s3 0 块，留在 waiting**（`max_num_seqs` 已满） | 15 |
| s1、s2 退出后 | `[s3]` **4** | s3 **4 块**（3 块共享 + 1 块新）、cached 16 | 16 |

**第一条：分块 prefill 真的生效，10 token 的 prompt 被切成 4+4+2 三步。**
`part A` 的前三次 pass 分别排 4、4、2 个 token，第三次正好补齐 `num_cached_tokens == num_tokens`，这一瞬间
`status` 从 `WAITING` 变 `RUNNING`、`is_prefill` 变 `False`，之后每次 pass 排 1 个 token 做 decode。
`part B` 的 `[2,2]` 更清楚：队头 a 在本 pass 用掉剩余预算的 2（补完自己），**剩下的 2 个 token 预算被新的队头 b
用掉**——所以"只有队头能被切分"是**每一 pass** 的规则，不是"一条长 prompt 独占到底"。

**第二条：KV 块在第一步就按整条序列记账，分块不省显存。** `part A` 第 1 pass 只排了 4 个 token，但
`seq.block_table` 已经有 **3 块**、`free_blocks` 从 8 掉到 5（10 token ÷ 4 = 3 块）。原因是 prefill 循环在
设置 `num_scheduled_tokens` 之前就调用 `block_manager.allocate(seq, num_cached_blocks)`（`scheduler.py:96-98`），
分配的是整条序列需要的块。分块 prefill 省的是**单步激活/计算量**，不是 KV 容量——池子的大小仍然由
"同时驻留的序列总长度"决定。

**第三条：token 预算只管 prefill，decode 步不受它约束。** `part A` 的 decode、`part D` 第三 pass 的 `[1,1]`
都在 `max_num_batched_tokens` 已经用满或超过的情形下照样排 1 token/序列：`remaining` 只在 prefill 循环里算
（`scheduler.py:80`），decode 循环（`:103-117`）没有预算检查。这是合理的（decode 每条只 1 token），但也意味着
`max_num_batched_tokens` 不是"单步 token 总数上限"，而只是"单步 prefill token 上限"。

**第四条：`max_num_seqs` 与 token 预算是两道独立的闸门。** `part D` 第三条 s3 到达时，池子里还有 15 块空闲、
token 预算也没被占（两条都在 decode、各 1 token），但 `max_num_seqs=2` 已经被两条运行中的序列占满
（`num_active = len(self.running)`，`scheduler.py:73`），所以 s3 直接留在 waiting、0 块。要让位只能等
s1/s2 退出——本轮用 abort 模拟，退出后 s3 立刻被接纳。

**第五条：同批到达的相同 prompt 不会共享，只有"后到"的那条才共享。** `part D` 第一次 pass 里 s1 拿满 16 token、
s2 连块都没分配；第二次 pass s2 才被接纳，`can_allocate` 返回 **3 块**（s1 的 4 块里最多共享 `num_blocks-1=3`
块，末块永不共享，与 §7.250 第四条一致），于是 s2 只需要 **1 块新块**、只排 **4** 个 token（16−12）。
原因是 `hash_blocks` 发生在 `postprocess` 里，同一步的两个 prefill 谁都没被哈希，所以"批内去重"并不存在；
共享的前提是"前一条已经跑过至少一步 postprocess"。

**第六条：真引擎在 `budget=4` 下仍能完成 10 token 的 prompt。** `part C` 的单条与同批三条都返回正确文本、
顺序保持、池账 0/0/8、`preemptions=0`；三条同批请求并不是并行 prefill，而是被切成多个 pass 依次推进，
对调用方不可见（`generate()` 只返回结果）。`max_num_seqs=1` 那条还顺带复核了 §7.250 的 0 哨兵公式：
`max_num_seqs × ceil(max_model_len/block_size) = 1 × 4 = 4` 块，与 `max_num_seqs=2` 时的 8 块一致。

**第七条：`Config` 会把过小的预算静默抬到 `kvcache_block_size`。** `config.py:70-72`：`max_num_batched_tokens`
小于块大小时直接改写为块大小（注释："A single prefill chunk must be able to fill at least one block"）。
本轮传的 4 正好等于块大小所以没有触发；传 1 会被抬成 4 而不是报错——又一个"静默修正而不是拒绝"的输入边界
（与 §7.251 第四条的 `max_tokens` 截断同类）。

caveats:

- toy 模型 + `w<id>` 词表，`max_model_len=16`、块 4、池 8–20 块，边界数字只在这个尺度上成立；
- `part A` 的 decode pass 里 `cached` 会超过 `num_tokens`（11、12 > 10）：桩 harness 不追加采样出的 token，
  只推进 `num_cached_tokens`，这是测量脚手架的人为结果，不是被测代码的行为；
- 没有量时间，所以"分块 prefill 的收益/代价"（激活峰值、每步开销）完全没有折算；
- 只测单引擎同步 `generate()`，没有与抢占（§7.250 第七条的 preemption 1）叠加，也没有 `max_num_seqs` > 2 的批；
- `hash_blocks` 的块粒度共享只在这个 4 token 块上验证；真实 BPE 的 token 边界会改变"哪些块能共享"；
- 本轮是 release-safety 文档记录，未跑门禁、未改代码；第一条的"队头才能切"与第七条"静默抬预算"都是既有设计，
  本轮第一次量到，不是新引入的缺陷。

探针：`/data/home/lucasbai/dsh_output/052153/chunk_batch/{batch_probe.py,batch_probe.json}`。
### 7.254 停止字符串切在哪一个字符上：`_first_stop` 取所有 stop 的**最早位置**而不是最长匹配，所以 `["w5","w5 w5"]` 与 `["w5"]` 切点完全相同、只有 holdback 不同；跨 token 边界的 stop 不会漏字；`min_tokens` 把切点推到窗口**之后**而不是只延迟；同一件事写成 `stop_token_ids` 与写成 `stop` 字符串，尾部空格与 `finish_reason` 都不一样

§7.249 量过 abort/stop 的撤回，本轮把 `stop` 这一族字段的**切点语义**量清楚。
`IncrementalDetokenizer._first_stop`（`detokenizer.py:121-125`）对每个非空 stop 做一次 `text.find`，然后取
`min(positions)`——即"**最早出现的位置**"胜出，而不是"最长匹配"；`_holdback = max(len(stop)) - 1`
（`:60`）决定 streaming 时最后几个字符被扣住。下面两部分用同一条 completion
`[100, 96, 5, 5, 5, 5]` → `"w100 w96 w5 w5 w5 w5"`：A 直接驱动 detokenizer，B 走真引擎（greedy）。

| A. detokenizer 臂 | holdback | 冻结于第几步 | 最终文本 | 泄漏 |
| --- | --- | --- | --- | --- |
| `["w5"]` | 1 | 3 | `"w100 w96 "` | 无 |
| `["w5","w5 w5"]`（重叠） | 4 | 3 | `"w100 w96 "` | 无 |
| `["w5 w5"]`（只要长的） | 4 | **4** | `"w100 w96 "` | 无 |
| `["w96 w5"]`（跨 token） | 5 | 3 | `"w100 "` | 无 |
| `["w5","w"]`（短的在前） | 1 | **1** | `""` | 无 |
| `["w96","w96 w5"]`（同起点） | 5 | 2 | `"w100 "` | 无 |
| `["zzz"]` | 2 | — | 全文（末字由 finalize 补出） | — |
| `[""]` | 0 | — | 全文 | — |
| `["w5"]` + `min_tokens=3` | 1 | 4 | `"w100 w96 w5 "` | **`w5`**（窗口内，按设计） |
| `["w5"]` + `min_tokens=6` | 1 | — | 全文 | — |

| B. 真引擎臂（greedy，`max_tokens=6`） | 文本 | token_ids | reason |
| --- | --- | --- | --- |
| `stop="w5"` | `"w100 w96 "` | `[100,96,5]` | stop |
| `stop=["w5","w5 w5"]` | `"w100 w96 "` | `[100,96,5]` | stop |
| `stop=["w96 w5"]` | `"w100 "` | `[100,96,5]` | stop |
| `stop=[""]` | 全文 | 6 个 | **length** |
| `stop=["","w5"]` | `"w100 w96 "` | `[100,96,5]` | stop |
| `stop=["zzz"]` | 全文 | 6 个 | length |
| `stop=["a","b","c","d","e"]` | — | — | `ValueError: stop must contain at most 4 sequences, got 5` |
| `stop=[5]` | — | — | `ValueError: stop entries must be strings, got int` |
| `stop_token_ids=[96]` | `"w100"` | `[100,96]` | stop |
| `stop=["w96"]` | `"w100 "` | `[100,96]` | stop |
| `stop_token_ids=[96]`、`max_tokens=2` | `"w100 w96"` | `[100,96]` | **length** |
| `stop=["w96"]`、`max_tokens=2` | `"w100 "` | `[100,96]` | **stop** |

**第一条：赢的是"最早位置"，不是"最长匹配"。** `["w5"]` 与 `["w5","w5 w5"]` 的切点都是第一个 `w5` 的起点，
最终文本逐字节相同（`"w100 w96 "`）；`["w5 w5"]` 只有一条也切在同一处——因为它第一次出现就在第一个 `w5` 上。
所以加一条"更长的 stop"不会让结果更保守，只会让 holdback 从 1 涨到 4（`["w5 w5"]` 的 delta 直到第 2 步才出现，
而 `["w5"]` 第 1 步就吐 `"w10"`）：**重叠的 stop 不改变语义，只改变流式延迟。**

**第二条：`["w5","w"]` 会把整个回答吞掉。** `w` 在位置 0 就命中，`_first_stop` 返回 0，第 1 步就冻结、
最终文本是空串。这条是第一条的直接推论，但值得单列：一条过短的 stop 不是"更早停"，而是"立刻停"，
而引擎不会给出任何提示（不是错误，`reason` 仍是 `stop`）。

**第三条：跨 token 边界的 stop 不会漏字，代价是 holdback 变长。** `stop=["w96 w5"]` 跨 `w96`、`w5` 两个 token，
`_holdback=5`，所以前两步只吐 `"w10"`、`"0 "`，第 3 步凑齐后一次性切到 `"w100 "`；`leaks_stop` 为空——
holdback 恰好够长，stop 的任一前缀都没被提前发出。

**第四条：`min_tokens` 把切点推到窗口之后，而不是"只延迟判断"。** `min_tokens=3` 时 `_floor` 把前 3 个 token
解码出的文本（`"w100 w96 w5"`）保护起来，于是 `["w5"]` 找到的是**第二个** `w5`，最终文本是
`"w100 w96 w5 "`——第一个 `w5` 作为内容出现在回答里（探针里的 `leaks_stop` 如实标出，这是设计使然）。
`min_tokens=6` 恰好等于 completion 长度时，整条文本都被保护，`finished_by_stop` 为 **False**：
窗口 ≥ 生成长度时，字符串 stop 完全失效，请求按 `length` 结束。

**第五条：`""` 被静默丢弃，而且是在 `SamplingParams` 里。** `stop=[""]` 的 `holdback` 是 0、最终返回全文；
`sampling_params.py:172-173` 的 `self.stop = [s for s in (self.stop or []) if s]` 在**上限检查之前**就把它滤掉
（注释解释了顺序：先滤空串，纯空白条目才不能用来触发上限）。`["", "w5"]` 里真正的 stop 照常生效。

**第六条：同一个"停止意图"写成 id 与写成字符串，尾部空格不一样。** `stop_token_ids=[96]` 返回 `"w100"`，
`stop=["w96"]` 返回 `"w100 "`：id 路径把 token 96 整个重解码掉（`decode([100])` 就是 `"w100"`，不含分隔空格），
字符串路径只是 `text[:index]` 切在 `w96` 的起点、把前面的空格留下。两者 `reason` 都是 `stop`、
`token_ids` 都是 `[100,96]`，唯一差别就是那个分隔空格——客户端按前缀比对时会看出这是两条不同的文本。

**第七条：`reason` 也会跟着写法变。** `max_tokens=2` 恰好落在 token 96 上时：`stop_token_ids=[96]` 给
`"w100 w96"` + `reason=length`（`finalize` 的 id 裁剪按 reason 门控，`detokenizer.py:236-240`），
而 `stop=["w96"]` 给 `"w100 "` + `reason=stop`——字符串搜索**不**看 reason（`:265-274` 没有门控），
一旦命中就置 `finished_by_stop=True`，引擎随后把 reason 改写成 `"stop"`（`llm_engine.py:231`）。
同一份 token 序列、同一个长度上限，两条路径对"这算不算被 stop 截断"的判断相反；§7.249 第四条量到的是同一条代码的另一个后果。

**第八条：引擎侧的 `text` 与 `token_ids` 长度不再对应。** 所有 stop 命中的臂里，stop token 都在 `token_ids` 里，
但它的文本被切掉了（`stop="w5"` → `token_ids=[100,96,5]`、`text="w100 w96 "`）。客户端若按
`len(token_ids)` 反推奖励/计费，会把一个没出现在文本里的 token 计入；这不是缺陷（重解码才能得到干净前缀），
但值得在文档里写清。

caveats:

- toy 模型 + `w<id>` 词表：`decode` 的每个 token 是 `"w<id>"`、token 之间有一个空格，所以"尾部空格"这类差异
  在真实 BPE 上形态会不同（可能根本没有分隔符）；本轮量到的是**机制**（id 路径重解码、字符串路径切位置），
  不是具体字符；
- 只用了一条 completion `[100,96,5,5,5,5]`，没有测 stop 落在第一个 token、也没有测多 stop 各自在不同位置的竞争
  （本轮只测了重叠与同起点两种）；
- `holdback` 只影响流式延迟，本轮没有量延迟的绝对时间，只量了"第几步吐出第一个 delta"；
- `min_tokens` 与 `stop_token_ids` 的叠加、`ignore_eos` 与 EOS 的交互都没有覆盖；
- 本轮是 release-safety 文档记录，未跑门禁、未改代码；第一条/第六条/第七条都是既有实现的行为，
  本轮第一次量到并记录，不是新引入的缺陷。

探针：`/data/home/lucasbai/dsh_output/054810/stop_strings/{stop_probe.py,stop_probe.json}`。
### 7.255 `finish_reason` 只有 length / stop / abort 三个值，而 eos、`stop_token_ids`、`stop` 字符串全被折叠成 `stop`；`min_tokens` 不是"延迟判断"而是抽样前把 logits 置 `-inf` **改写抽样结果**；eos 与同一个 id 写成 stop id 的文本处理还不一样

§7.254 量了 `stop` 字符串的切点，本轮补它旁边两个从没量过的邻居：**EOS 到底算哪一类结束**、**`min_tokens` 究竟在哪一层生效**。
`Scheduler._finish_reason`（`scheduler.py:174-185`）的判定顺序是 `length` → `min_tokens` 窗口 → `stop_token_ids` → `eos`，
四条分支只返回两个值；`abort` 是 `Scheduler.abort` 直接写进 `seq.finish_reason` 的第三个值（`scheduler.py:48`），
`outputs.py:17` 的注释也只列了这三个。toy 模型 eos = token **1**。

| A. 纯判定矩阵（`_finish_reason`，eos=1） | token | 结果 |
| --- | --- | --- |
| 默认（`ignore_eos=False`） | 1 | **stop** |
| `ignore_eos=True` | 1 | None（继续生成） |
| `min_tokens=3`、已完成 1 个 | 1 | None（窗口内） |
| `min_tokens=3`、已完成 3 个 | 1 | **stop** |
| `max_tokens=2`、已完成 2 个 | 1 | **length**（长度优先） |
| prompt 15、已完成 1 个（`num_tokens=16`） | 1 | **length**（撞 `max_model_len`） |
| `ignore_eos=True` + `stop_token_ids=[1]` | 1 | **stop**（id 通道独立于 eos） |
| `stop_token_ids=[100]` | 100 | **stop** |
| `stop_token_ids=[100]`、`min_tokens=3`、已完成 1 个 | 100 | None |
| prompt 15、`max_tokens=5`、已完成 1 个 | 100 | **length**（`length_limit=1`） |

| B. 真引擎（temperature=1.0、seed=6，eos 落在第 6 个 token） | ids | 文本 | reason |
| --- | --- | --- | --- |
| `ignore_eos=True` | 8 个，含 1 | `"w91 w123 w57 w74 w42 w43"` | length |
| `ignore_eos=False` | `[…,1]` 6 个 | `"w91 w123 w57 w74 w42"` | **stop** |
| `stop_token_ids=[1]` | 同上 6 个 | 同上 | **stop**（与 eos 逐字节相同） |
| `ignore_eos=False`、`skip_special_tokens=False` | 6 个 | `"…w42 <eos>"` | stop |
| `stop_token_ids=[1]`、`skip_special_tokens=False` | 6 个 | `"…w42"` | stop（**被裁掉**） |
| `ignore_eos=True`、`min_tokens=8` | 与第一行完全相同 | 同第一行 | length |
| `ignore_eos=False`、`min_tokens=8` | `[…,42,**75**,77,0]` | `"…w42 w75 w77"` | length（**eos 被 ban 后换了 token**） |
| `ignore_eos=False`、`min_tokens=4` | 同第二行 | 同第二行 | stop（eos 在窗口外） |

| C. greedy + `min_tokens`（一臂就够看出改写） | ids | reason |
| --- | --- | --- |
| 无 stop | `[102,100,96,5]` | length |
| `min_tokens=3`（只 ban eos） | `[102,100,96,5]`（不变） | length |
| `stop_token_ids=[100]` | `[102,100]` | stop |
| `stop_token_ids=[100]` + `min_tokens=3` | **`[102,33,33,57]`** | length |

**第一条：`reason` 折叠三种"正常结束"。** 模型自己吐 eos、命中 `stop_token_ids`、命中 `stop` 字符串（§7.254）
三条路径在 `finish_reason` 上都是 `stop`；能拿到的信息只有 `length`（撞长度上限）、`stop`（"以某种方式停止"）、
`abort`（被取消）。第一张表与第二张表里 eos 与 `stop_token_ids=[1]` 的 ids、文本、reason **逐字节相同**，
客户端无法区分"模型自然说完"与"被 stop 截断"——要区分只能自己解 token。

**第二条：长度优先于 eos。** `_finish_reason` 先算 `length_limit = min(max_tokens, max_model_len - num_prompt_tokens)`
（`:176`），已完成数达到它就返回 `length`，**即使这个 token 正是 eos**。矩阵里 `max_tokens=2` 与
`prompt 15 / max_model_len 16` 两臂都是 `length`；后者还说明 `max_model_len` 会独立于 `max_tokens` 生效
（`max_tokens=5` 但 `length_limit=1`）。

**第三条：`ignore_eos` 与 `stop_token_ids` 是两条独立通道。** `ignore_eos=True` 只关掉 eos 分支（矩阵第二行 None），
把同一个 id 写进 `stop_token_ids` 仍然返回 `stop`（第七行）——所以"忽略 eos"不等于"忽略这个 token"。

**第四条：`min_tokens` 在抽样前就改写分布。** 这是本轮最实质的一条。`ModelRunner.prepare_bans`
（`model_runner.py:619-647`）在窗口内把 eos/`stop_token_ids` 的 logits 置 `-inf`，所以被 ban 的 id **根本不会被抽到**，
而不是"抽到了再丢掉"。C 表最直接：greedy 下 `100` 是第二步的最优，`min_tokens=3` + `stop_token_ids=[100]` 把它 ban 掉后
抽到次优 `33`，而 `33` 又改变了后续（`[102,33,33,57]`）——**同一请求加一个 `min_tokens` 会得到一条完全不同的文本**，
不只是"多生成几个 token 再停"。B 表的第七行是同一个现象在 eos 上：seed=6 的第 6 个 token 本应是 eos，被 ban 后变成 75、再变成 77。

**第五条：eos 的文本与 stop id 的文本处理不对称。** `skip_special_tokens=True`（默认）时两者都看不到，
但把它关掉就不一样：eos 结束时文本是 `"…w42 <eos>"`（eos 的 token 文本留在 completion 里），
而同一个 token 写成 `stop_token_ids=[1]` 时被 `finalize` 的 id 裁剪去掉（`detokenizer.py:236-240`），文本是 `"…w42"`。
ids 与 reason 完全一致，只有文本不同——因为 `finalize` 只认识 `stop_token_ids`，不认识 `config.eos`。

**第六条：`min_tokens` 对 eos 的 ban 依赖 `ignore_eos`。** `prepare_bans` 只在 `not params.ignore_eos` 时把 eos
加进 banned 集合（`model_runner.py:635-636`）；所以 `ignore_eos=True` + `min_tokens=8` 的 ids 与不设 `min_tokens`
**完全相同**（B 表第六行 vs 第一行）——此时"窗口保护"对 eos 形同虚设，只有 stop id 仍被 ban。

**第七条：两处窗口判定差一但语义对齐。** `prepare_bans` 用 `num_completion_tokens + 1 >= min_tokens`（抽样前，
banned 的是"将要生成的第 n+1 个"），`_finish_reason` 用 `num_completion_tokens < min_tokens`（追加后），
两边都落在同一个窗口上：矩阵里 `min_tokens=3`、已完成 1 → None，已完成 3 → stop。

**第八条：收尾干净。** 所有引擎臂跑完 `0/0/16` 块、`is_fatal False`；seed 搜索在 0–6 内命中（seed=6 的第 6 个 token 是 eos），
每次 `generate` 都返回正常结果，没有把引擎留在坏状态。

caveats:

- toy 模型 + `w<id>` 词表，eos 是 `<eos>` = id 1；真实 tokenizer 的 eos 文本形态（`<|im_end|>` 等）不同，
  但第五条的机制（`finalize` 只认识 `stop_token_ids`）与词表无关；
- `skip_special_tokens` 是 `SamplingParams` 的字段（默认 True），本轮把它关掉只是为了**看见**差异，默认配置下客户端看不到；
- seed 搜索只到 6，且只用一个 prompt；换 prompt/模型时 eos 出现的位置会变，第四条的"换成哪个 token"不可外推；
- greedy 臂只用一个 `stop_token_ids=[100]`，没有测多个 id 同时被 ban 的交互；
- 没有量时间与吞吐（`prepare_bans` 的 per-step 成本在 `sampling_params.py` 注释里有 85ms/step@1e6 的历史测量，本轮未复测）；
- async 引擎（`async_engine.py`）的 abort → `_finish(state, "abort")` 路径本轮只读代码、未跑；
- 本轮是 release-safety 文档记录，未跑门禁、未改代码；第一/二/五/六条都是既有实现的行为，本轮第一次量到。

探针：`/data/home/lucasbai/dsh_output/061005/eos_reason/{eos_probe.py,eos_probe.json}`。
### 7.256 异步门面（`AsyncLLMEngine`）与同步引擎逐 token 完全一致，但 **abort / 断连的请求不计入 `stats()` 的 token 总量**（`requests` 计入、token 不计入）；abort 的终止帧 delta 为空、且粒度是一个 step

§7.255 顺着 `finish_reason` 走到 eos 与 `min_tokens`，两条线索都停在同步引擎（`LLMEngine`）里。
真正被客户端摸到的是异步门面 `AsyncLLMEngine`：它有独立的工作线程、自己的 detokenizer 副本、自己的提前停止与取消逻辑
（`async_engine.py:_process` / `_finish` / `_abort_request`）。本轮把同一台引擎从门面外面走一遍，
问的问题是"同步里量到的东西，异步是否也成立"，以及"abort 一个正在流式的请求到底发生什么"。
配置：toy 模型、`max_model_len=16`、`max_num_seqs=4`、`max_num_batched_tokens=16`、block=4、`num_kvcache_blocks=0`（哨兵 → 16 块）、
prompt `"w1 … w10"`（10 token）、greedy（`temperature=0.0`）、`ignore_eos=True`、`max_tokens=6`。

| A. 六个场景（同一配置，每个场景一个独立引擎） | 帧数 | 终止帧 | 结果 |
| --- | --- | --- | --- |
| 同步 `LLM.generate` | — | — | `"w100 w96 w5 w5 w5 w5"` / `[100,96,5,5,5,5]` / **length** |
| 异步单流（`request_id="r1"`，读完） | 6 | delta `" w5"`、reason length | 与同步**逐字节相同** |
| 第 2 帧后 `await engine.abort("abort-me")` | 4 | delta **`""`**、reason **abort**、文本 `"w100 w96 w5"` | 多生成 1 个 token 才停 |
| 第 2 帧后客户端 `break` + `aclose()` | 2（客户端只收到 2） | 无终止帧 | 引擎侧被 abort，无孤儿 |
| `gather` 两个并发（`c1`/`c2`，`max_tokens=4`） | 4 / 4 | 都是 length | 逐请求保序、互不串味 |
| `abort("never-existed")` 后发新请求 | 3 | length | abort 静默 no-op |
| `shutdown()` 之后 | — | — | `generate` 抛 `RuntimeError("engine has been shut down")`，`abort` **不抛** |

`parity` 块把三条独立证据对起来：`"".join(delta)` = 最终 `text` = 同步 `text`（`delta_join_equals_final` /
`equals_sync` / `ids_equal_sync` / `reason_equal_sync` 全 True，6 帧）。单流的 usage 也是逐帧单调的：
`11 → 12 → 13 → 14 → 15 → 16`（prompt 恒为 10）。

| B. `stats()` 的计数账本（每个场景跑完、引擎仍存活时读） | requests | prompt_tokens | generation_tokens | active |
| --- | --- | --- | --- | --- |
| 单流（1 个正常结束） | 1 | 10 | 6 | 0 |
| abort 臂（abort + 1 个正常结束） | **2** | **10** | **4** | 0 |
| 断连臂（break + 1 个正常结束） | **2** | **10** | **4** | 0 |
| 并发臂（2 个都正常结束） | 2 | 20 | 8 | 0 |
| 未知 abort 臂（1 个正常结束） | 1 | 10 | 3 | 0 |

**第一条：门面没有改写语义。** 单流的 6 个 delta 拼接、最终 `text`、`token_ids`、`finish_reason` 与同步
`LLM.generate` **逐字节相同**（`parity` 四个布尔全 True）。也就是说 §7.251–§7.255 在同步侧量到的 token 预算、
stop 切点、reason 折叠，从异步门面出去以后一个都没变。

**第二条：两种终止帧的 delta 语义不一样。** 正常结束时终止帧的 delta 是**非空**的（`_process` 里
`delta += detokenizer.finalize(...)`，`async_engine.py:480`），本臂第 6 帧 delta `" w5"`；
而 abort 的终止帧 delta 是**空串**——因为终止帧不是 `_process` 造的，是 `_finish` 直接
`CompletionOutput(index=0, text=..., token_ids=..., finish_reason=reason)`（`:400-425`），**根本没传 delta**（默认 `""`）。
本臂 `"".join(delta)` 仍等于 `text`，但只是因为多出来的那个 token 已经在上一帧用 delta 发过了；
客户端若写 `if out.delta:` 来判断"有没有新内容"，在 abort 帧上会以为没内容，而 `text`/`token_ids` 其实可能已经变长。

**第三条：abort 不是即时的，粒度是一个 step。** 客户端在第 2 帧（2 个 token）时发 abort，最终停在 3 个 token——
`_finish` 用的是 `detokenizer.emitted` 与 `seq.completion_token_ids` 的**当时值**，而在途的 step 已经把 token 追加进序列了，
所以这一个 token 既进了 `text`/`token_ids`，也进了终止帧的 `usage.completion_tokens=3`。
abort 的控制消息在 worker 循环**顶部**被 drain（`_engine_loop` 里 `_drain_control()` 在 `step()` 之前，`:291-306`），
因此它能拦住"下一个 step"，但撤不掉"已经 step 完、还没发帧"的那一个 token。取消是"最多再生成一个 step"，不是零成本。

**第四条：断连（客户端 `break`）不留孤儿。** `generate` 的 `finally` 置 `state.cancelled = True` 并往控制队列投
`("abort", request_id)`（`:236-253`）；随后同一个引擎上的新请求拿到完整 4 帧、reason length，`active_requests` 回到 0，
16 块全空闲。断连路径没有把序列留在解码到 `max_tokens` 的状态。

**第五条：abort / 断连的请求不进 token 总量——这是本轮唯一一条缺陷类行为。** `requests` 在 `_submit` 里加
（`async_engine.py:364`，即"被接纳"就加），而 `prompt_tokens` / `generation_tokens` 只在 `_process` 的**正常结束**分支里累加
（`:483-484`）；`_finish`（abort/错误路径，`:400`）从头到尾没碰 `_totals`。于是 B 表第二、三行：
**requests=2 但 prompt_tokens=10**（被 abort 的那 10 个 prompt token 蒸发），
abort 臂连已经生成并交付给客户端的 3 个 token 也没进总量（generation_tokens=4 全部来自第二个请求）。
第四行的并发臂两个都正常结束，20/8 完全正确——所以这不是"并发漏账"，是"非正常结束漏账"。
用 `stats()` 算平均 prompt 长度或平均生成长度会系统性偏低，且偏低程度取决于 abort 比例。

**第六条：未知 id 的 abort 是静默 no-op。** `_abort_request` 里 `state is None` 直接 `return`（`:378-380`），
不抛、不记日志；随后同一引擎的新请求完整跑完（3 帧、length），计数 `requests=1` 也说明那个幽灵 abort 没有留下任何痕迹。

**第七条：`shutdown()` 之后 `generate` 与 `abort` 的态度不对称。** `generate` 走 `_raise_if_closed()` 并对
"关闭与入队之间"的竞态再补一次检查（`:215-231`），抛 `RuntimeError("engine has been shut down")`；
`abort` 只调 `_raise_if_fatal()`（`:254-256`），**没有** closed 检查，所以关闭后调用它静默成功（`abort_raised: null`）。
`is_fatal()` 在所有臂都是 False——本轮没有触发工作线程死亡的路径。

**第八条：收尾干净。** 六个场景每个都 `0/0/16` 块、`kv_cache_usage 0.0`、`active_requests 0`、`is_fatal False`；
所有引擎都在 `finally` 里 `shutdown()`，没有留下线程。

caveats:

- toy 模型 + `w<id>` 词表、greedy、单 prompt；真实 tokenizer 的增量解码（多字节 UTF-8 被切开）会改变 delta 的切法，
  但第二条（`_finish` 不填 delta）与第五条（`_totals` 只在 `_process` 累加）与词表无关，是代码结构；
- 第三条"多生成一个 token"是**观察**不是保证：它取决于 abort 消息落到 worker 队列的时间点，
  区间是 0 到"一个 step 内能生成的 token 数"，本轮只跑了这一次；
- 第五条只读记账，本轮按 release-safety 约定**不改代码**；`requests` 与 token 总量口径不一致是否需要修，
  留给有代码变更额度的 cycle；
- 没测 `_fail` / `_fail_with` 的致命路径（工作线程死亡、`_fatal` 置位后 `_fail_pending`），那需要人为制造 step 异常；
- 没测 HTTP/OpenAI 兼容层（仓库里只有本地门面），也没量延迟与吞吐（`asyncio` 开销未测）；
- 本轮是 release-safety 文档记录，未跑门禁、未改代码；第一/二/四/六/七条是既有行为，本轮第一次量到。

探针：`/data/home/lucasbai/dsh_output/063207/async_parity/{async_probe.py,async_probe.json}`。
### 7.257 工作线程崩溃时门面不会让调用方挂死（异常包成 `RuntimeError("engine is in a fatal state: …")` 且保留 `__cause__`），但 **`_fail` 不回收序列**：`active_requests=0` 的同时 `running=1`、KV 块仍被占着

§7.256 量的是门面正常工作的样子（流式、abort、断连、并发、shutdown），唯一没碰的是"工作线程死掉"这条路径——
`_engine_loop` 的 `except BaseException` 把 `_fatal` 置位，然后 `finally` 里 `_fail_pending()` + `_abort_all("abort")`。
本轮从外面把 `LLMEngine.step` 换成"第 N 次调用抛 `RuntimeError("boom-step")`"（只在本进程内 monkeypatch，
不改仓库代码），看调用方与看护线程各看到什么。配置同 §7.256：toy 模型、`max_model_len=16`、`max_num_seqs=4`、
block=4、`num_kvcache_blocks=0`（→16 块）、greedy、prompt `"w1 … w10"`。

| A. 崩溃注入矩阵（`step` 第 2 次调用抛 `boom-step`，除非另注） | 请求 | 崩溃前帧数 | 调用方收到 | `__cause__` | `is_fatal()` |
| --- | --- | --- | --- | --- | --- |
| 单请求在飞 | `crash-me` | 1（`"w100"` / length null） | `RuntimeError: engine is in a fatal state: boom-step` | `RuntimeError: boom-step` | True |
| 崩溃后的新请求 | `after-fatal` | 0 | 同上（`_raise_if_fatal` 直接拒） | 同上 | True |
| 两个并发在飞 | `c1` / `c2` | **1 / 0** | 同上，**两个都拿到** | 同上 | True |
| 第一次 `step` 就崩（两个都还在队列） | `q1` / `q2` | **0 / 0** | 同上，两个都拿到 | 同上 | True |
| 崩溃后 `abort("anything")` | — | — | 同上（**不是**静默 no-op） | 同上 | True |
| 崩溃后 `shutdown()` | — | — | **不抛**，0.001s 退出 | — | True |
| 崩溃 + shutdown 之后再 `generate` | `after-shutdown` | 0 | 同上（**fatal 优先于 closed**） | 同上 | True |

| B. `stats()` 在 fatal 之后（看护线程读到的东西） | waiting | running | kv_cache_usage | 空闲块 | requests | prompt_tokens | generation_tokens | active_requests |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 单请求臂 | 0 | **1** | **0.1875**（3/16 块） | **13** | 1 | **0** | **0** | **0** |
| 两个并发臂 | **1** | **1** | **0.1875** | **13** | 2 | **0** | **0** | **0** |

**第一条：崩溃不会变成"永远 await"。** 三个臂（在飞 1 个、在飞 2 个、两个都还在队列）全部在崩溃后立刻收到异常，
没有一个请求停在半路等下一次输出。`_fail_pending` 先把 `_inbound` 队列排干、再遍历 `_requests`（`async_engine.py:170-187`），
所以"还没被接纳"的请求与"已经在跑"的请求走的是同一条叫醒路径，`await engine.generate(...)` 不会挂死。

**第二条：异常被包成门面自己的 `RuntimeError`，但根因留在 `__cause__`。** 调用方看到的是
`RuntimeError("engine is in a fatal state: boom-step")`，`exc.__cause__` 是原始的 `RuntimeError("boom-step")`
（`_fatal_runtime_error` 里 `err.__cause__ = self._fatal`，`:96-105`）。好处是"引擎崩了"和"你的参数不对"一眼能分开；
代价是**原始类型被抹掉**——如果根因是 `KeyError`/`ValueError`，`except KeyError` 抓不到，只能看 `__cause__` 或 message 字符串。
`fatal_error` 属性则原样返回根因对象（`RuntimeError: boom-step`），两者不矛盾但需要调用方知道区别。

**第三条：fatal 优先于 closed，且 `abort` 在 fatal 后也会抛。** `_raise_if_closed` 先 `_raise_if_fatal` 再看 `flag`
（`:112-122`），所以崩溃后即使已经 `shutdown()`，`generate` 抛的仍是 fatal 错误而不是 `"engine has been shut down"`；
`abort` 只查 fatal（`:254-256`），此刻也会抛。对照 §7.256 第七条：**干净** shutdown 之后 `abort` 是静默成功的——
同一个 API 在两条关闭路径上态度不同。

**第四条：fatal 之后 `shutdown()` 仍然干净。** 0.001s 返回、不抛、`is_fatal()` 保持 True（fatal 不会被 shutdown 清掉），
线程 join 没有卡住；`_engine_loop` 的 `finally` 在 fatal 分支里照样跑 `_fail_pending` / `_abort_all` / `_engine.exit()`。

**第五条：`_fail` 不回收序列，留下"门面说空、调度器说忙"的自相矛盾视图。** 这是本轮唯一一条缺陷类行为。
B 表：`active_requests` 已经是 0（`_fail` 把 state 从 `_requests` 里摘掉了），但 `running=1`（并发臂还有 `waiting=1`）、
`kv_cache_usage=0.1875`、只剩 13 个空闲块——被崩溃打断的那个序列**没有** `abort_request`，KV 块一个没退。
原因在代码里很直接：`_fail`（`:144-153`）只做 `_seq_to_request.pop` + `_requests.pop` + `_emit`，没有
`self.engine.abort_request(seq.seq_id)`；而兄弟函数 `_fail_with`（`:155-169`）第一件事就是 `self.engine.abort_request(seq.seq_id)`。
`LLMEngine.exit()`（`llm_engine.py:62-70`）也只 `model_runner.call("exit")` + join 子进程，不 deallocate。
后果：如果宿主进程在 fatal 后继续活着（看护线程定期读 `stats()` 做健康检查、或同一进程里换了新引擎但读旧 stats），
会看到一个永远 `running=1`、3 块被占、`active_requests=0` 的状态，且 flush 不掉。

**第六条：`_fail_with` 那条单请求失败路径本轮仍然不可达。** 它要求 `state.detokenizer is None`，而 `_submit`
把 seq 与 detokenizer 绑在同一次绑定里（`:331-357`），所以 `RuntimeError("request ... has no detokenizer")` 只在
未来记账出 bug 时才可能出现（注释自己也这么写）。本轮没有构造出这条路径，也不假装测过。

**第七条：崩溃请求同样不进 token 总量。** B 表 `requests` 计了 1 / 2，而 `prompt_tokens`、`generation_tokens` 都是 0——
与 §7.256 第五条同一个口径（`requests` 在 `_submit` 加，token 只在 `_process` 正常结束分支加）；崩溃路径连"已交付的
那 1 个 token"也不计。所以 `stats()` 的 token 总量在 abort / 断连 / 崩溃三种非正常结束下都偏低。

**第八条：`stats()` 在 fatal 后不抛异常。** 它读的是 `_stats` 缓存 + `_totals`，不碰已死的线程，所以看护线程能读到数字，
只是这些数字里 `waiting/running/kv_cache_usage` 是最后一次成功刷新时的快照，而 `active_requests`/`requests` 是最新的——
两半来自不同时刻，第五条那个矛盾就是这么来的。

caveats:

- 崩溃是**注入**的：探针在进程内把 `LLMEngine.step` 换成抛 `RuntimeError`，不改仓库代码；真实崩溃（例如 CUDA OOM、
  `model_runner` 子进程死亡）可能停在一半 append 之后，状态会比本轮更脏，本轮只覆盖"`step` 整体抛异常"这一种；
- CPU + `enforce_eager=True` 单进程，没有 `ps` 子进程与共享内存，`exit()` 的 join 路径没被真正压到；
- 并发臂的 `waiting=1` 与 `running=1` 取决于崩溃时调度器批次里的位置，是这一次的观察，不是保证（队列里 0~2 个都可能）；
- 没有测 `_emit` 的 "loop already closed" 分支（需要先关事件循环），也没有测 `_fail_pending` 里那个 per-request 的
  `except BaseException` 兜底；
- toy 模型 + 固定 prompt，`max_tokens` 只用来让请求活到第 2 个 step；
- 本轮是 release-safety 文档记录，未跑门禁、未改代码；第二条/第三条/第五条是既有实现的行为，本轮第一次量到。

探针：`/data/home/lucasbai/dsh_output/065732/fatal_path/{fatal_probe.py,fatal_probe.json}`。
### 7.258 抢占只发生在 decode pass，victim 永远是 `running` 队尾（最近进来的那条）；抢占丢掉**整条序列**的 KV 与 `num_cached_tokens`（已生成 token 保留），重算量被残留的 prefix cache 部分抵消；输出与不抢占时逐字节相同

§7.250 只量到"池子合法但不够大时会等/会抢占"，§7.248 量到 `_requeue_unaccounted` 这个不计数版的"退回重算"。
抢占本身（谁被踢、踢掉什么、重算多少、输出会不会变）一直没量过。本轮分两层：调度器层逐 pass 记录状态转移（假 token，
完全确定），引擎层用紧/松两种池子跑同一组真实请求对比输出。配置：toy 模型、`max_model_len=32`、block=4、
`max_num_batched_tokens=32`（两序列臂）/48（三序列臂）、prompt 各 16 token、`max_tokens=6`、greedy。

| A. 两序列、8 块（16+16 prompt 恰好占满） | pass | 调度 | 块（A / B） | 空闲 |
| --- | --- | --- | --- | --- |
| 0 | prefill | `[A,B]`，32 token（预算 32 一次用满） | 4 / 4 | **0** |
| 1 | decode | `[A]`：A 要第 5 块 → **抢占 B** | 5 / **0** | 3 |
| 2–4 | decode | `[A]`（B 在 waiting，但需 5 块 > 3 空闲，`can_allocate == -1` 直接 break） | 5 / 0 | 3 |
| 5 | decode | `[A]` 撞 `length` 结束 | 0 / 0 | **8** |
| 6 | prefill | `[B]` 只重算 **9** 个 token（cached 8，命中自己留下的 2 块） | 0 / 5 | 3 |
| 7–10 | decode | `[B]` 到 `length` | 0 / 0 | **8** |

B 被抢占时的状态：`cached 16 → 0`、`blocks 4 → 0`、`status RUNNING → WAITING`，但 `num_tokens` 仍是 **17**
（16 prompt + 1 个已生成的 token 留着）。也就是说丢的是 KV，不是进度。

| B. 三序列、12 块（12 块恰好占满） | pass | 调度 | 事件 |
| --- | --- | --- | --- |
| 0 | prefill | `[0,1,2]`，48 token | 12 块全占，空闲 0 |
| 1 | decode | `[0,1]` | **队尾的 2 被踢**（`victims_in_order = [2]`），空闲 4 → 2 |
| 2–4 | decode | `[0,1]` | 2 在 waiting 等块 |
| 5 | decode | `[0,1]` | 两条同时撞 `length` 结束，空闲 12 |
| 6 | prefill | `[2]` | 重算（部分命中自己的 prefix cache），空闲 7 |
| 7–10 | decode | `[2]` | 到 `length` |

| C. 引擎层对比（真实 tiny 模型，两个不同 prompt，`max_tokens=6`） | 池 | 文本 / ids / reason | `preemptions` | 结束时空闲块 |
| --- | --- | --- | --- | --- |
| tight | 8 块 | 与 roomy **逐字节相同** | **1** | 8 / 8 |
| roomy | 64 块 | — | 0 | 64 / 64 |

**第一条：抢占只发生在 decode pass。** prefill 准入遇到 `can_allocate == -1` 是 `break`（`scheduler.py:84-86`），
不会去抢已经在跑的序列；只有 decode pass 的 `while not self.block_manager.can_append(seq)` 里才会 `preempt`
（`:111-117`）。后果是新请求在池子满时只能等：两序列臂里 B 从 pass 1 等到 pass 5（4 个 pass 什么都没跑），
三序列臂里 2 等到两条都结束。短请求插不进长请求的批次，哪怕"踢掉一条马上能腾出空间"。

**第二条：victim 永远是 `running` 的队尾，也就是最近被接纳的那条。** decode pass 先 `popleft` 队头，
需要块时 `self.running.pop()` —— 踢的是剩下的最后一条。两序列臂踢 B（B 在 A 后面），三序列臂
`victims_in_order = [2]`（队尾的 2，而不是更早的 0 或 1）。所以策略是"保护最老的、牺牲最新的"，
不是按长度或剩余 token 选 victim；队头只有在自己是唯一在跑的序列时才会踢自己（`else: preempt(seq)`）。

**第三条：抢占丢的是整条序列的 KV，粒度不是"最旧的一块"。** `preempt` 调 `block_manager.deallocate`
（`block_manager.py:182-189`），它按块表逆序减引用计数、`num_cached_tokens = 0`、`block_table.clear()`——
4 块一起退，`cached 16 → 0`。但序列的 `num_tokens`、`completion_token_ids` 不动（B 仍是 17 个 token），
所以它回来时要把这 17 个 token 重新 prefill 一遍，而不是从断点续上。

**第四条：重算量被残留的 prefix cache 部分抵消，且量不确定。** A 表 pass 6：B 只需要重算 **9** 个 token 而不是 17，
因为 `can_allocate` 在 B 自己的旧块里还认出了 2 个（8 token）仍带 hash、且 `token_ids` 对得上，
`allocate` 直接把它们重新持有（`num_cached_tokens = 2*4 = 8`）。剩下 2 个块在 B 被踢后已经分配给了 A 的 decode，
`_allocate_block` 里的 `_retract_hash` 把 hash 撤了，所以断链。**重算量 ∈ [0, 全部 token]**，取决于被回收了几块，
不是固定成本；这也意味着"抢占代价"没有单一数字，只能给区间。

**第五条：被抢的序列回到 waiting 队头，但它下一轮仍可能轮不到。** `preempt` 里 `self.waiting.appendleft(seq)`
（`scheduler.py:166-172`），所以它排在所有新请求前面；A 表 pass 2–4 它确实被优先看，但 `can_allocate` 需要 5 块、
只有 3 块空闲，于是每轮都 break —— 优先级不等于能跑，块不够还是要等。

**第六条：抢占不改变输出。** C 表 tight（8 块，抢占 1 次）与 roomy（64 块，抢占 0 次）的 `text`、`token_ids`、
`finish_reason` 三元组逐字节相同（`text_equal` / `ids_equal` / `reasons_equal` 全 True），三序列臂的 completion 也一致
（差异只是 seq_id 全局计数器不同：紧池子造的是 0/1/2，松池子造的是 3/4/5）。抢占只是让某些序列晚一点跑完，
不是让它们跑出别的内容——至少在 greedy、`enforce_eager`、toy 模型下如此。

**第七条：计数口径。** 一次抢占 `num_preemptions += 1`（`scheduler.py:167`），`stats()["preemptions"]` 直接透出；
两序列臂 1 次、三序列臂 1 次、roomy 0 次。`_requeue_unaccounted`（§7.248 的"步被丢弃"修复路径）**不加**这个计数，
所以不能用 `preemptions` 判断"有没有发生过重算"，只能用 `passes` 里 prefill 是否重跑。

**第八条：收尾干净。** 两种池子在引擎层跑完后 `waiting = running = 0`、空闲块回到 8/8 与 64/64、
两条请求都是 `length`；调度器臂的 `cached` 在结束时归 0（结束即 deallocate）。

caveats:

- toy 模型 + 假 token（调度器臂用固定 id 100），只保证调度与记账正确，与真实采样无关；引擎臂用的是真模型但只有一个 prompt 组合；
- 8 / 12 块的池子是**故意**卡在"刚好占满"的边界上，抢占的时机对块数极敏感，换一个块数可能一次都不抢；
- 第四条的重算量依赖 `hash_to_block_id` 里哪些条目还活着，本轮只观察到一个实例（9 token），不能当作典型值；
- 没有测一次 decode pass 连续抢多条（`while` 循环最多踢到只剩一条）——本轮两条臂都只踢了一条就够用了；
- 没有测抢占发生在 chunked prefill 半途（waiting 里的序列不会被抢占，prefill 半途的序列已经在 running 里，
  但本轮 prompt 都在一个 pass 内填完，没有半途状态）；
- 没有量时间：抢占本身（deallocate + 重新 prefill）的墙钟成本、以及它对 TPOT 的影响，需要计时路径，本轮不跑；
- 本轮是 release-safety 文档记录，未跑门禁、未改代码。

探针：`/data/home/lucasbai/dsh_output/071833/preempt/{preempt_probe.py,preempt_probe.json,preempt_three.py,preempt_three.json}`。


### 7.259 前缀缓存按**整块**命中且**永不共享最后一块**：16 token / block 4 的相同 prompt 最多命中 3 块（12 token），`block_size=1` 下只命中 15；命中语义完全透明，但 `stats()` 里没有任何命中计数

§7.253 量到"同一条 prompt 的块能被复用"，§7.258 量到"抢占后重算量被残留缓存部分抵消"，但**命中粒度**一直没量：
多长的公共前缀才算命中？块内不对齐的那部分算不算？为什么完全相同的 prompt 也要重算一截？缓存什么时候失效？
本轮分三层：`BlockManager.can_allocate` 纯查询（无副作用，先让一条序列真 prefill 一遍把 hash 登记上）、
`Scheduler.schedule` 的排队记账、以及真模型引擎层的"共享 vs 独跑"输出对比。配置：toy 模型、
`max_model_len=32`、block 默认 4、`num_kvcache_blocks=64`、prompt 由 `w1..wN` 的 id 组成、greedy。

| A. 先跑 base(16 token) 再查询候选（block=4，池 64） | base | 候选 | `can_allocate` | 命中 token | `num_cached_tokens` | 重算 token |
| --- | --- | --- | --- | --- | --- | --- |
| 完全相同 | 16 | 16 | **3** | **12** | 12 | **4** |
| 完全相同、base 已结束并释放 | 16 | 16 | 3 | 12 | 12 | 4 |
| 公共前缀 8 | 16 | 8+8 | 2 | 8 | 8 | 8 |
| 公共前缀 11 | 16 | 11+5 | **2** | **8** | 8 | 8 |
| 公共前缀 5 | 16 | 5+11 | 1 | 4 | 4 | 12 |
| 无公共前缀 | 16 | 16 | 0 | 0 | 0 | 16 |
| 完全相同、`enable_prefix_caching=False` | 16 | 16 | 0 | 0 | 0 | 16 |
| 候选更长（16+8 = 24） | 16 | 24 | **4** | **16** | 16 | 8 |
| 候选更短（8 token，前缀全在缓存里） | 16 | 8 | **1** | **4** | 4 | 4 |

| B. block_size 变体（其余同上） | block | 候选 | `can_allocate` | 命中 token | 重算 token |
| --- | --- | --- | --- | --- | --- |
| 完全相同 16 token | 1 | 16 | **15** | 15 | **1** |
| 完全相同 8 token（base 恰好 1 块） | 8 | 8 | **0** | 0 | 8 |
| 同一 base，候选长到 16 token（2 块） | 8 | 16 | 1 | 8 | 8 |

| C. 命中之后怎么排 | 观察 |
| --- | --- |
| 候选 `num_tokens=16` / `cached=12` | `num_scheduled_tokens = 4`，块表 4 项，直接进 `RUNNING` |
| 该 pass 的产出 | 只有候选这一条（4 token），`is_prefill=True`；base **没被调度** |
| 下一个 pass | `[(base,1,decode), (cand,1,decode)]` —— base 的 decode 被推迟一步 |
| 同一 pass 内到达两条相同 prompt | 准入时 `cached = [0,0]`；`postprocess` 之后各自 `num_cached_tokens = 16` |

| D. 引擎层：共享复用是否语义透明（真 tiny 模型，`max_tokens=8`） | 文本 / ids / reason 与"独跑"比较 |
| --- | --- |
| A（16 token）跑完后 B（共享前 8 token）复用 | `text_equal` / `ids_equal` / `reason_equal` 全 **True** |
| C（与 A 完全相同，命中 3 块） | 全 **True** |
| 关掉前缀缓存的同一组 | 输出同上，`stats()` 全是 0/0/64 |

| E. 淘汰：跑完 → 释放 → 块被回收（池 16，block 4，base 占 0–3） | 事件 | hash 条目 | base 4 块条目存活 | `can_allocate(base)` |
| --- | --- | --- | --- | --- |
| warm 后 | 块表 `[0,1,2,3]` | 4 | — | 3 |
| `deallocate` 后（空闲表 `[4…15,3,2,1,0]`） | 引用计数归零 | **仍 4** | 0/1/2/3 全 True | 3 |
| 回收块 3 | `_retract_hash` | 3 | 3 → False | 1（短候选） |
| 回收块 2 | 同上 | 2 | 2 → False | 1（短候选） |
| 回收块 1 | 同上 | 1 | 1 → False | −1（空闲不够） |
| 回收块 0 | 同上 | **0** | 0 → False | −1 |

**第一条：命中粒度是整块，且必须是"从第 0 块开始的连续块"。** `can_allocate`（`block_manager.py:141-161`）逐块
`compute_hash` 并把 `h` 链进上一块的 hash，任何一块查不到（或 `blocks[block_id].token_ids != token_ids`）
就 `break`。所以公共前缀 11 个 token 只命中 2 块 = 8 token，**块内那 3 个对齐 token 不算**——18 token / block 4
时命中率是 floor(18/4)*4 = 16，误差上界是 block_size − 1。想让误差变小只能调小 `kvcache_block_size`，
代价是块表和块数变多。

**第二条：最后一块永不共享，`can_allocate` 里的循环是 `range(seq.num_blocks - 1)`（`:150`）。**
注释写明理由："最后一块可能还没填满"。后果是**完全相同的 prompt 也必然重算一截**：16 token / block 4
命中 3 块（12 token），重算 4 token；block_size = 1 时这条规则最刺眼——16 token 只命中 **15**，永远差最后 1 个 token。
也就是说"前缀缓存命中率"的上限不是 100%，而是 (num_blocks − 1) / num_blocks，prompt 越短、块越大，损失比例越高。

**第三条：尾块的 hash 其实登记了，只是等它不再是尾块才能用。** `hash_blocks`（`:207-221`）把
`(cached + scheduled) // block_size` 之前的块全部登记，16 token 恰好 4 块，所以第 4 块的 hash 也在表里；
候选长到 24 token 时 `range(5)` 覆盖到它，命中立刻变成 **4 块 / 16 token**（A 表最后两行）。
同理 block_size = 8 且 base 恰好 8 token 时 base 的**唯一**一块就是尾块，命中 **0**；候选长到 16 token 后命中 1 块。
可以把它理解成"缓存是按块写的，但读取端保留了一块的安全余量"。

**第四条：候选能命中的上限还受它自己的块数限制，短请求吃不到全部缓存。** base 16 token 的 2 块（8 token）
都在缓存里，候选只有 8 token 时 `num_blocks = 2`、`range(1)`，只能命中 **1 块 / 4 token**（A 表最后一行）。
所以"缓存里有什么"和"这次能拿多少"是两个数：前者是 base 的块数，后者是 `min(公共前缀块数, 候选块数 − 1)`。
短请求（一个块的 prompt）永远命中 0。

**第五条：命中只影响 prefill 要跑的 token 数，账算得很干净。** 准入时
`num_tokens = seq.num_tokens - num_cached_blocks * block_size`（`scheduler.py:84-87`），
`allocate` 把 `num_cached_tokens` 设成 `num_cached_blocks * block_size`（`block_manager.py:180`），
于是 16 token / 命中 3 块 → `num_scheduled_tokens = 4`，块表仍然 4 项（命中的 3 块共享、尾块新分配），
序列直接进 `RUNNING`（C 表第一行）。重算是"补最后一块"，不是"从头再来"。

**第六条：省的是算力，不是 step。** prefill pass 一有产出就 `return`（`scheduler.py:105-106`），
所以哪怕只是 4 个 token 的"缓存命中 prefill"，也会独占这一个 pass，把已经在跑的序列的 decode 推迟一步
（C 表：pass1 只有候选，pass2 才是 base 与候选各 1 个 token）。高频短请求 + 大 prompt 共享前缀的场景里，
这条会让 TPOT 抖动，而不只是吞吐问题。

**第七条：同一 pass 内到达的两个相同 prompt 不共享。** `hash_blocks` 在 `postprocess` 里跑，
准入时两条都还查不到对方的条目，`cached = [0,0]`；`postprocess` 之后两条各自把 4 块登记上
（`num_cached_tokens = 16`，是"我自己已 prefill 的 token 数"，不是"我命中别人的"）。
这条和 §7.253 的结论一致，放在这里是为了说明：**缓存命中发生在"跨 pass"**，批内并发相同 prompt 不省。

**第八条：`enable_prefix_caching=False` 时根本不做查询。** `can_allocate` 第一步
`if not self.enable_prefix_caching: return 0`（`:143-144`），`hash_blocks` 也直接 `return`；
A 表那一行是 0 命中、0 条目，和"没有公共前缀"在结果上无法区分——所以关掉缓存不会引入正确性差异，
只会多算。

**第九条：跑完不等于失效，块被回收才失效。** `deallocate` 里 `_deallocate_block` 调 `_handoff_hash`
（`:133-136`），把 hash 条目的所有权移交给还在共享这条前缀的 twin，**并不删除**条目（E 表第二行：释放后条目仍是 4，
`can_allocate(base)` 仍是 3，A 表"base 已结束"那行同样命中 12 token）。真正删除发生在
`_allocate_block` → `_retract_hash`（`:114-119`），也就是块被别的请求拿走时。E 表把这条链逐块量了：
每回收一块，恰好对应那一条 hash 消失（`entries_alive` 由 True 变 False），回收满 4 块后条目归 0、命中归零。
空闲表是 FIFO（`popleft`），所以淘汰顺序只由分配顺序决定，**没有 LRU、没有按命中率加权**——一个刚用完的前缀
可能比一个冷门前缀更早被回收。

**第十条：共享复用是语义透明的。** 引擎层 A（16 token）跑完后 B（共享前 8 token）与 C（与 A 完全相同）
在同一引擎里复用缓存，输出与"每条都在全新引擎里独跑"逐字节相同（`text_equal` / `ids_equal` / `reason_equal`
全 True，D 表）。命中块被多条序列共享时 `ref_count += 1`（`block_manager.py:169-171`），释放走引用计数，
没有"谁先结束就把别人的 KV 清了"的问题——至少在 greedy、单进程、toy 模型下如此。

**第十一条：可观测性缺口。** 同步 `LLMEngine.stats()` 只有
`waiting / running / num_kvcache_blocks / num_free_kvcache_blocks / kv_cache_usage / preemptions` 六个字段
（D 表最后一列全是 0），**没有**命中块数、命中率、节省的 prefill token 数；异步门面的 `stats()` 多了 token 总量，
也同样没有缓存指标。运维侧无法回答"缓存到底生效了没有"，只能靠计时推断。

caveats:

- toy 模型 + 构造 token（`w1..wN`），只保证调度与记账正确，与真实文本前缀的 hash 分布无关；
- 命中块数对 `block_size` 极敏感，本轮只扫了 1 / 4 / 8 三档，没有扫 16 / 32 / 256（引擎默认 256，
  那样 16 token 的 prompt 连一块都占不满，命中恒为 0）；
- 没有构造 hash 碰撞去触发 `can_allocate` 里 `blocks[block_id].token_ids != token_ids` 那条防御分支，
  该分支本轮始终是"查不到就 break"的路径；
- 淘汰实验是手工 `_allocate_block` 推空闲表的，不是真实并发压力下的自然淘汰；没有量"缓存被误淘汰后重算"的成本；
- 单进程、`enforce_eager`、无 TP；跨进程/跨引擎的缓存不共享（每引擎自己一份 `hash_to_block_id`）；
- 没有计时：命中带来的端到端加速比、以及第六条对 TPOT 的影响，需要计时路径，本轮不跑；
- 本轮是 release-safety 文档记录，未跑门禁、未改代码。


### 7.260 HTTP 层把 `n` 扇出成 n 条独立序列：引擎侧 prompt token 是 n 倍，但响应 `usage.prompt_tokens` 只记一次（实测 5 个请求/8 条序列：响应合计 20 vs 引擎 32）；`max_tokens` 超上下文被静默夹到 28 而不是报错

§7.256 量的是异步门面，§7.259 量的是前缀缓存，中间那层"OpenAI 兼容 HTTP 接口"一直只靠 `tests/test_api_server*.py`
的单点断言。本轮把它整层的翻译规则量一遍：一次请求变成几条序列、每条带什么参数、响应体里的 `usage` 与
`/metrics` 里的引擎计数是不是同一个口径。两条臂：桩引擎（记录每次 `engine.generate(prompt, params, request_id)`
的入参，输出固定两帧，无需模型）与真 tiny 模型引擎（`AsyncLLMEngine` + `TestClient`，`max_model_len=32`、
block 4、greedy/温度 1 各一组）。

| A. 扇出（桩引擎，单条 prompt 16 token） | `generate` 调用 | request_id | 候选 seeds | 响应 `usage.prompt_tokens` | 引擎侧 prompt 合计 |
| --- | --- | --- | --- | --- | --- |
| `n=1` | 1 | `cmpl-…-0-0` | null | 16 | 16 |
| `n=2` | **2** | `cmpl-…-0-0`、`-0-1` | null, null | **16** | **32** |
| `n=3, seed=7` | 3 | `…-0-0/1/2` | **7, 8, 9** | 16 | 48 |
| 同一请求重放（`n=3, seed=7`） | 3 | 同上 | **7, 8, 9** | 16 | 48 |
| `prompt=[p1,p2]` × `n=2` | **4** | `…-0-*`、`…-1-*` | null | **32** | **64** |

| B. 参数翻译（桩引擎抓到的 `SamplingParams`） | 请求 | 交给引擎 |
| --- | --- | --- |
| `max_tokens` 缺省 | `{"prompt": …}` | `max_tokens=256`（`default_max_tokens`） |
| chat 同时给两个上限 | `max_tokens=5, max_completion_tokens=3` | **3**（`effective_max_tokens` 用 `or`） |
| chat 只给 `max_tokens` | `max_tokens=5` | 5 |
| `stop` 4 条 | `["a","b","c","d"]` | 4 条，全应用 |
| `stop` 5 条 | 同上加 `"e"` | **400** `stop must contain at most 4 sequences, got 5` |
| `stop` 带空串 | `["","a","","b","c"]` | `["a","b","c"]`（空串在计数前被丢掉，仍是合法 3 条） |
| `stop_token_ids` 128 / 130 | `range(128)` / `range(130)` | 128 应用 / **400** `at most 128 ids, got 130` |
| 未知字段 | `logprobs=5, best_of=3, suffix="xx", echo=true` | **200**，`choices[0]["logprobs"]` 恒为 **null** |

| C. 流式帧（桩引擎，`n=2`） | 帧数 | 帧序列 | usage 块 |
| --- | --- | --- | --- |
| `stream=true` | 5 | delta ×4 → `[DONE]` | **无** |
| `+ stream_options.include_usage` | 6 | delta ×4 → **usage** → `[DONE]` | `choices: []`，prompt 16（只记一次）、completion 8 |

| D. 真引擎（prompt 4 token，`max_model_len=32`） | 结果 |
| --- | --- |
| `n=2, temperature=0` | 两份候选文本**完全相同**（`w65 w65`），`finish_reason=length`，usage prompt 4 / completion 8 |
| `n=2, temperature=1, seed=11` | 两份不同（`w98 w71 w70 w37` / `w9 w26 w31 w21`）；同请求重放 → `choices` **完全一致** |
| `max_tokens=100` | 200，`completion_tokens=28`、`finish_reason=length`（上下文只剩 28，静默夹紧） |
| `max_tokens` 缺省（256） | 同上：28 / `length` |
| 5 个 HTTP 请求 / 8 条序列 | `/metrics`：`requests_total 8`、`prompt_tokens_total 32`；响应 usage 合计 **20** |

**第一条：`n` 是"扇出成 n 条完全独立的序列"，不是一份 prompt 复制 n 次。** 服务端按
`i * body.n + j` 生成 job，request_id 是 `<request_id>-<prompt_index>-<candidate>`（A 表），每条候选都会走一遍
`engine.generate` → `add_request` → 独立的 KV 块与 prefill。所以引擎侧 prompt token 是 **n × 单条**
（`prompt=[p1,p2]` × `n=2` 时是 4 × 16 = 64），而响应 `usage.prompt_tokens` 只记一次（32）——
差额 (n−1) × prompt 完全由服务端吞掉。真引擎臂给出同方向的数：5 个请求 / 8 条序列，`/metrics` 是 32，
响应 usage 合计是 20（D 表最后一行）。做容量评估必须看 `/metrics`，做计费必须看响应，两个口径都不假，但不能混用。

**第二条：候选之间靠 `seed + j` 拆开，`seed=None` 时没有这个保护。** `_candidate_params`
（`api_server.py:190-200`）在 `j > 0` 时返回 `replace(params, seed=params.seed + j)`，A 表量到 7/8/9；
`check_seed_overflow` 保证 `seed + n − 1` 不越过 int64。重放同一请求拿到同样的 seeds（可复现）。
但 `seed=None` 时 n 条候选共用进程全局 RNG 流（`SamplingParams` 注释明确保留这条历史路径），
既不可跨重启复现，也不保证两份不同。更极端的是 greedy：`temperature=0` 下 n 条候选算出**逐字节相同**的文本
（D 表第一行 `w65 w65`），服务端没有任何去重，n 倍算力换 1 份结果。

**第三条：`max_tokens` 缺省值是 256，而这个值可以超过上下文长度，超出部分被静默夹紧。** `_build_sampling_params`
用 `raw_max_tokens or default_max_tokens`（`api_server.py:165-187`），HTTP 层不检查"请求的 token 数 + prompt
是否超过 `max_model_len`"；夹紧发生在引擎里（`_finish_reason` 的 `length_limit = min(max_tokens, max_model_len - prompt)`）。
实测 `max_tokens=100` 与缺省的 256 都返回 **200** + `completion_tokens=28` + `finish_reason=length`，
响应体里没有任何"你要的 100 被砍到 28"的字段。客户端只能靠 `length` 猜，而 `length` 在正常撞上限时也是同一个值。

**第四条：`stop` / `stop_token_ids` 超限是 400 而不是静默截断。** 5 条 stop → 400
`stop must contain at most 4 sequences, got 5`；129+ 个 stop id → 400 `at most 128 ids`。
上限检查在**空串过滤之后**（`sampling_params.py:201-213`），所以 `["","a","","b","c"]` 是合法的 3 条，
不会因为"请求里写了 5 个位置"被拒——这两条规则一起量才看得出边界在哪。

**第五条：未知字段被静默接受，`logprobs` 永远是 null。** `protocol.py` 的模型全是 `extra="allow"`，
`logprobs=5` / `best_of=3` / `suffix` / `echo` 都拿到 200，`choices[0]["logprobs"]` 是 `null` 而不是缺字段。
对 OpenAI SDK 的调用方来说，"要了 logprobs 拿到 null"和"支持但这次没算"在类型上无法区分。

**第六条：流式默认不带 usage。** 不开 `stream_options.include_usage` 时只有 delta 帧和 `[DONE]`（C 表），
开了之后多一个 `choices: []` 的 usage 块（OpenAI 的形状），prompt 仍然只记一次、completion 累加所有候选。
所以"流式 + n>1"下，客户端要么自己累加 delta，要么打开 include_usage 拿服务端聚合值，没有第三条路。

**第七条：greedy + `n>1` 是纯浪费，但服务端不阻止也不提示。** 没有任何"`temperature=0` 时 n 必须为 1"的校验，
也没有"n 份候选文本相同则合并"的逻辑。反过来说这也意味着 `n` 的正确性不依赖采样：greedy 下多份候选共享同一轨迹，
结果一致反而是个免费的确定性检查。

**第八条：request_id 的命名把"哪个 prompt 的第几个候选"编码进去了。** `<cmpl-uuid>-<i>-<j>`
（A 表），因此同一请求的多个候选在引擎侧是不同 request，ack/abort/日志都能分开；但客户端只看得到外层
`id`（`cmpl-uuid`），流式帧里也是外层 id——按候选追踪只能靠 `choices[].index`。

**第九条：这一层的 4xx 都是 OpenAI 形状的 `{"error": {...}}`。** 本轮实测的两条（stop 超限、stop_token_ids 超限）
都是 `type=invalid_request_error` 的 400，空 prompt / 超长 prompt 走同一套 `HTTPException` → `error_response` 路径
（`api_server.py:386-421`）；`ValueError` 由 `value_error_handler` 统一兜住
（`api_server.py:711-713`），未预期异常走 500 `server_error`。也就是说 schema 校验失败与引擎参数校验失败
对客户端是同一个形状，只有 message 不同。

caveats:

- 桩引擎的输出是固定的两帧，只用于观察"HTTP 层传了什么"，不涉及真实采样；真引擎臂才量真实文本；
- 真引擎臂的 prompt 只有 4 token（`w1 w2 w3 w4`），`max_model_len=32`，所以"上下文只剩 28"这个数字只对这套配置成立；
- `n` 的算力倍数是从引擎 `prompt_tokens` 反推的，没有直接计时；n 条候选是否真的并行 decode 取决于调度器（§7.253/§7.258 已量）；
- 没有覆盖鉴权、断连、fatal 流（`tests/test_api_server_*` 已有单点断言），也没有压测并发；
- 没有量 `usage` 在流式下多候选的边界（部分候选失败时 usage 块是否仍然发出）——本轮桩引擎不失败；
- 本轮是 release-safety 文档记录，未跑门禁、未改代码。

### 7.261 分页 KV 索引在 float64 下与手写参考逐元素相等（1e-16 级）：block_size 1–32、乱序块表、GQA/MQA/MHA、ragged 批次全对上；但 ragged decode 是"按 max_len 统一 gather 再 mask"，屏蔽不是算术护盾——padding lane 里放一个 NaN 就能把该行输出打成 NaN，而 KV cache 是 `torch.empty`

§7.259 量的是"哪些 token 能命中前缀缓存"，§7.258 量的是"预占时丢哪些块"，两者都假设分页索引本身是对的。
本轮单独量这一层：把 KV 随机写进分页缓存，块表故意打乱（非连续、乱序、带 `-1` 填充），再用一个
独立的手写 float64 注意力（repeat_interleave 展开 GQA + 显式 softmax，不走 SDPA）当参考，逐元素比
`_naive_decode` / `_naive_prefill` / `_cache_view` / `_gather_cached` 的输出。两条臂：21 个 decode 例
（block_size 1/2/4/8/32 × (Hq,Hkv) = (8,2)/(4,4)/(8,1) × 长度组合 [1,3,5,8,9]/[7,7]/[12,1]，外加升序块表与
poison 例）和 12 个 prefill 例（cached 5 + new 3 的分块、以及 cached 0 的整段）。

| A. decode 精确性（float64，块表乱序） | 例数 | 最大绝对误差 batch vs 参考 | batch=1 vs 参考 | batch vs batch=1 |
| --- | --- | --- | --- | --- |
| block_size=1 | 3 | 6.7e-16 | 6.7e-16 | 0 |
| block_size=2 / 4 / 8 | 9 | 4.4e-16 ~ 6.7e-16 | 3.3e-16 ~ 6.7e-16 | 0 |
| block_size=32 | 3 | 6.7e-16 | 5.3e-16 | 0 |
| ragged / uniform / skewed | 15/2/1 | 全部 < 1e-15 | 全部 < 1e-15 | 0 |

| B. `_cache_view` 快路径（batch=1 分支先试零拷贝视图） | 块表形态 | 返回值 | 与 `_gather_cached` 之差 |
| --- | --- | --- | --- |
| 升序连续段，first=0（block_size 1/4/8） | `[0]` / `[0,1]` / `[0,1,2]` | 非 None，启用 | **0.0** |
| 升序连续段，first≠0（第二/第三条序列） | `[3,4,5]` 等 | 非 None，启用 | **0.0** |
| 乱序块表（15 个 shuffle 例） | 如 `[4,1,0]` | **None** → 回退 gather | 0.0（gather 本身正确） |

| C. ragged decode 的读放大（block 4，lens `[1,3,5,8,9]`） | 值 |
| --- | --- |
| max_len / 每行 gather 的块数 | 9 / `ceil(9/4)=3` |
| 每行读的 slot 数 / batch 合计 | 12 / **60** |
| 活跃 token 数 | 26 |
| 白算的 lane 数（被 mask 掉） | **34（2.3×）** |

| D. 屏蔽与数据（poison 例，lens `[1,9]`，NaN 放在第 0 行 padding lane） | 结果 |
| --- | --- |
| 零填充缓存（同布局） | 两行都与参考一致（< 1e-15） |
| NaN 在"第 0 行 context_len 之外"的 lane | **第 0 行输出 NaN**，第 1 行正常 |
| 块表 `-1` 填充条目（decode 前 → 后） | 2 → **0**（int64 输入被就地 clamp） |

| E. prefill gather（分块，cached 5 + new 3） | 例数 | 最大绝对误差 |
| --- | --- | --- |
| block_size 1/4/8 × (8,2)/(4,4) | 8 | 4.4e-16 ~ 1.1e-15 |
| cached 0 整段 | 4 | 4.4e-16 ~ 8.9e-16 |

**第一条：分页索引数学是精确的。** 19 个正常 decode 例（除 poison 外全部）与手写参考的最大绝对误差
6.7e-16（float64 的舍入量级，即"逐元素相等"），且 batch 内一次 gather 与逐条 batch=1 的结果**完全相同**
（差 0）。覆盖 block_size 1/2/4/8/32（含 `block_size > 序列长度`、`block_size=1` 的退化）、乱序/非连续/带洞
块表、GQA（8 头查 2 个 KV 头）、MQA（8 查 1）、MHA（4 查 4）、ragged/uniform/skewed 三种批次形状，
以及 `_naive_decode` 的两个分支（batch==1 与 batched）。

**第二条：`_cache_view` 的启用条件就是"块表是一段升序连续"。** 它允许从任意 `first` 块开始
（`_cache_view` 用 `first * block_size` 算偏移），升序例全部启用、与 `_gather_cached` 差 0.0；
15 个乱序块表全部返回 `None` 走 gather（`attention.py:180-202`）。也就是说快路径不会"悄悄读错"：
要么精确命中，要么退回拷贝路径，没有第三条分支。`block_size=1` 时 `num_blocks=length`，判定不变。

**第三条：ragged decode 的语义是"按 max_len 统一 gather，再靠 mask 后置屏蔽"，不是"不读 padding"。**
批内每行都按 `max_len`（最长那行）取 `ceil(max_len/block_size)` 个块，短行块表末尾的 `-1` 被
`clamp_(min=0)` 成 **block 0**，于是短行会真的去读 block 0 的 KV；这些位置最后由
`key_mask = arange(max_len) < context_lens`（`attention.py:326`）置零。C 表就是代价：
lens `[1,3,5,8,9]` 时读 60 个 slot、只有 26 个是活跃 token，**2.3 倍白算**——这也是 §7.254 里
decode 的 batch 缩放不线性的一个来源。

**第四条：mask 不是算术护盾——padding lane 里的 NaN 会污染整行输出。** D 表：同一布局、同一块表，
缓存零填充时两行都对；只把 NaN 写进"第 0 行 context_len 之外"的那个 slot（block 0 slot 3），
第 0 行输出直接变 NaN，第 1 行不受影响。原因是 bool mask 走 SDPA 的 `masked_fill(-inf)` 语义，
而 `softmax` 里 `0 * NaN = NaN`——被屏蔽的分数仍是 NaN。这不是纯理论：KV cache 用的是
**`torch.empty`**（`model_runner.py:271`、`:319`）而不是 `torch.zeros`，未初始化内存里出现 NaN/inf
取决于分配器历史（同一进程先前放过 NaN 张量、或页复用），一旦出现，任何一个"本批里最短的序列"
都会拿到 NaN 输出。正确性目前靠"这类值不会出现"的隐含假设，而不是靠代码。

**第五条：`clamp_` 会就地改写调用方的块表，只在 int32 下侥幸无害。**
`ids = block_tables[:, :num_blocks].to(torch.long).clamp_(min=0)`（`attention.py:325`）：`Tensor.to`
在 dtype 已经匹配时返回 `self`（不拷贝），`clamp_` 就写回了原张量。D 表最后一行是实测——
int64 块表的两个 `-1` 在 decode 之后变成 `0`。生产路径 `prepare_block_tables` 返回 `torch.int32`
（`model_runner.py:467-470`），`.to(long)` 必然拷贝，所以现在没影响；但这条依赖很隐蔽：一旦有人把
runner 的 block_tables 改成 int64（省一次 cast），同一步里后续依赖 `-1` 的读者就会被静默破坏
（`_cache_view` 的 `if ids[0] < 0: return None`、`_gather_cached` 的 `if b >= 0`）。

**第六条：前缀缓存/分块 prefill 的 gather 也精确，没有 off-by-one。** E 表：块表乱序、cached 5 + new 3
（`first_pos = seqlen_k - seqlen_q = 5`）时，`_naive_prefill` 用显式 mask
（`k_pos <= q_pos`，`attention.py:239-241`）而不是 `is_causal`，12 个例子最大误差 1.11e-15。
"从缓存里 gather 前缀、但 causal 偏移少算/多算一位"是这类代码最典型的 bug，本轮没有复现。

**第七条：精确性只在 naive 后端成立，flash 后端的分页约定没有量。** `_flash_forward` 把
`context.block_tables` 直接交给 `flash_attn_with_kvcache` / `flash_attn_varlen_func`
（`attention.py:358-384`），其对"块表含 `-1` 填充""短行按 max_len 取块"的约定与本轮量到的
naive 语义并不必然一致（flash-attn 通常要求块表有效项连续、且不读 `context_lens` 之外的块）。
CPU-only 环境跑不了，这里只能记为未覆盖面。

caveats:

- 只在 naive 后端、CPU、float64 上量；flash-attn 的两条路径（`flash_attn_varlen_func` 的 `block_table`、
  `flash_attn_with_kvcache` 的 `block_table`）没有 GPU 可跑，未覆盖；
- 参考实现是手写 softmax（float64），不是第二套内核；GQA 的 head 映射按 `repeat_interleave` 约定，
  与 `_sdpa(enable_gqa=True)` 的语义对齐，但没有跨 torch 版本验证 `enable_gqa` 的映射顺序；
- poison 例是人为构造（把 NaN 写进 padding lane），生产是否真会遇到未初始化 NaN 取决于分配器历史，
  本轮没有尝试在真引擎里复现；
- 没有量 dense decode mirror（`k_mirror`/`v_mirror`）：`mirror_index=None` 强制走 paged gather，
  而 mirror 同样是 `torch.empty`（`model_runner.py:319`），内存风险同第四条但未实测；
- 没有量 block table 的"洞"（如 `[0,-1,2]`）——`prepare_block_tables` 只会尾部填充，中间有洞说明上游有 bug；
- 没有直接计时，C 表的读放大是从 gather 形状算出来的，不是 wall-clock；
- 本轮是 release-safety 文档记录，未跑门禁、未改代码。

### 7.262 增量反分词在真实字节级 BPE 上逐字节等价：5/5 文本（含 CJK/emoji/混合）流式拼回与一次性 decode 相同、0 个 U+FFFD 泄漏；跨 token 的 4 字节字符（"𠀀" = 3 个 token，单体 decode 全是 U+FFFD）也能逐字节重建；stop 字符串在 update 阶段就冻结；唯一窄口是 min_tokens 未达成而提前结束时，finalize 的截断撤回不了已经发出去的文本

§7.256 量的是异步门面把 delta 送出去，§7.260 量的是 HTTP 层怎么组装帧，中间那个真正决定"客户端看到什么字"的
`IncrementalDetokenizer` 一直没单独量过。它的难点全在边界上：一个汉字的 UTF-8 字节可能被 BPE 切成多个 token，
每个 token 单独 decode 都是 `U+FFFD`；stop 字符串可能横跨两个 token；`min_tokens` 又要求"窗口内出现的 stop 不算数"。
本轮只用 tokenizer + 这个类，不加模型：把 token 一个个喂给 `update()`，把 delta 串起来，再和一次性
`tokenizer.decode(ids)` 逐字节比。tokenizer 是 Qwen3-0.6B 的 fast 字节级 BPE。

| A. 流式拼回 vs 一次性 decode（无 stop） | token 数 | 字符数 | 完全相等 | 流里 U+FFFD | 空 delta | 单帧最大字符 |
| --- | --- | --- | --- | --- | --- | --- |
| ASCII 句子 | 10 | 44 | 是 | 0 | 0 | 6 |
| 中英混排（"分页 KV 缓存…"） | 22 | 33 | 是 | 0 | **1** | 6 |
| emoji + 中文（"🙂🙃 … 你好，世界！"） | 13 | 29 | 是 | 0 | 0 | 6 |
| 制表符/换行/重音（"a  b\t\tc\n\n…"） | 17 | 27 | 是 | 0 | **1** | 6 |
| 多空格（"  leading and   multiple   spaces  "） | 8 | 35 | 是 | 0 | 0 | 9 |

| B. UTF-8 被切成多个 token 的字符 | token 序列 | 每个 token 单体 decode | 流式结果 | 流里 U+FFFD | 空 delta |
| --- | --- | --- | --- | --- | --- |
| "𠀀"（U+20000，4 字节） | `[172, 63219, 222]` | `�` / `��` / `�` | **"𠀀"** | 0 | 2 |
| "🧋"（U+1F9CB） | `[123908, 233]` | `�` / `�` | **"🧋"** | 0 | 1 |
| "󠄀"（U+E0100） | `[175, 254, 226, 222]` | 4 个 `�` | **"󠄀"** | 0 | 3 |

| C. stop 字符串（流式文本 / 是否泄漏 / 冻结标志） | 请求文本 | 流式输出 | stop 泄漏 | `finished_by_stop` | final delta |
| --- | --- | --- | --- | --- | --- |
| stop=`###` | `The answer is 42### trailing junk` | `The answer is 42` | 否 | True | `""` |
| stop=`42###`（跨 token） | 同上 | `The answer is ` | 否 | True | `""` |
| stop=`\n\n` | `line one\n\nline two` | `line one` | 否 | True | `""` |
| stop=`####`（长度 4） | `x####y` | `x` | 否 | True | — |

| D. `min_tokens` 的两种命运 | 请求 | 结果 |
| --- | --- | --- |
| 窗口后还有合法 stop（`min_tokens=6`） | `ab##cd##efgh##ij`（8 token） | 切在**第二个** `##` → `ab##cd##efgh`，`finished_by_stop=True` |
| 窗口永远没到（`min_tokens=99`，length 结束） | `ab##cd##ef`（5 token） | 流式已发 `ab##cd##e`（含 `##`），finalize 返回 `""`，**截断撤不回来** |

| E. `stop_token_ids` 按 reason 门控（`hello ###`，最后一个是 stop id） | 流式 delta | final | 最终文本 | 裁掉 stop 文本 |
| --- | --- | --- | --- | --- |
| `reason="stop"` | `["hello", " ", ""]` | `""` | `hello ` | 是 |
| `reason="length"` | `["hello", " ", ""]` | `"###"` | `hello ###` | **否**（该 token 是普通内容） |
| `reason=None`（legacy） | 同上 | `""` | `hello ` | 是 |

| F. `skip_special_tokens`（`done` + EOS） | 开关 | 流式文本 | 一次性 decode | 相等 |
| --- | --- | --- | --- | --- |
| 默认 | True | `done` | `done` | 是 |
| 关掉 | False | `done<|im_end|>` | `done<|im_end|>` | 是 |

**第一条：增量拼回与一次性 decode 逐字节等价。** A 表 5/5 完全相等，长度从 27 到 44 字符都对上；
`_emit` 的"客户端已看到的前缀被 tokenizer 改写"回退分支（`_emit` 里 `text.startswith(self.emitted)` 的 else）
一次都没触发——在这一组正常文本上，增量缓冲始终是最终文本的前缀。空 delta 只出现在
"这一步还没凑出一个完整字符"的 token 上（CJK 1 次、混合 1 次、4 字节字符 2–4 次），不是丢字。

**第二条：跨 token 的多字节字符是两道防线的合力。** B 表：`"𠀀"` 被 Qwen3 切成 3 个 token，每个 token 单独
`decode` 都是 `U+FFFD`，但流式输出 0 个 `U+FFFD`、拼回正好是 `"𠀀"`；`"🧋"`（2 token）、`"󠄀"`（4 token）同样。
机制是 `_commit` 在 `not final and text.endswith("\ufffd")` 时直接返回（推迟提交，`detokenizer.py:238-241`），
加上 `_safe_prefix` 对缓冲尾部 `rstrip("\ufffd")`（`:203-212`）——前者防"提交半个字符"，后者防"已提交缓冲里
的尾部半个字符被算进可发长度"。少了任何一道，客户端都会看到 `�`。

**第三条：stop 字符串在 `update` 阶段就冻结，不靠 finalize 兜底。** C 表三种 stop（含跨 token 的
`42###`、纯换行的 `\n\n`）流式文本都恰好是 stop 之前的全部内容，`finished_by_stop=True`、`finalize` 的
delta 为空。也就是说 normal 路径下 stop 的"扣住"由每步的 `_first_stop` + `_holdback` 完成，
finalize 只是补最后一刀；`_holdback = max(len(stop))-1` 保证最坏情况下最多扣 3 个字符（长度 4 的 stop），
代价是最后一个字符最多晚一步发出。

**第四条：`min_tokens` 的 floor 语义是"从 floor 起找最早匹配"，不是"过滤掉窗口内的匹配"。**
D 表第一行：`ab##cd##efgh##ij`、`min_tokens=6`，窗口内（token 6 之前）那个 `##` 不切，窗口后的
第二个 `##` 切成 `ab##cd##efgh`。这条正是 `_floor` 注释里说的差别——若实现成"先在全文找最早匹配、
发现它在窗口内就拒绝"，这个请求会**永远不停**；现在它停在第一个合法位置。

**第五条：`min_tokens` 没达成而提前结束时，finalize 的截断撤不回已发出的文本。**
D 表第二行：`min_tokens=99`、只有 5 个 token，`##` 出现在第 3 个字符。流式阶段 `_floor` 返回
`len(text)`（整个文本都受保护），所以 `_first_stop` 找不到匹配、`_safe_prefix` 每步只扣 1 个字符，
客户端已经收到 `ab##cd##e`。finalize 按"没到 min_tokens → floor=0 走 legacy 截断"算出 `ab`，
但 `_emit` 只能把 `emitted` 改短、无法撤回已发送的字符，于是返回的 final delta 是 `""`，
客户端手里的文本仍是 `ab##cd##e`——**含 stop 字符串**。这是 stream/final 不一致的一个窄口：
只在 `min_tokens` 未达成且请求因 length/max_model_len 提前结束时出现（正常 stop 结束不会走到这里）。

**第六条：`stop_token_ids` 的裁剪按 reason 门控，且 update 阶段会临时扣住末尾那个 id。**
E 表：`reason="stop"` 裁掉 `###`、`reason="length"` 保留（同一个 id 在长度结束时是普通内容）、
`reason=None` 按 legacy 裁。三次的流式 delta 都是 `["hello", " ", ""]`——最后一个空串就是
`update` 里 `pending = token_ids[:-1]` 把末尾 stop id 扣住的结果；length 结束由 finalize 补发 `"###"`，
所以"扣一个 token"不会丢字，只延迟一步。这与 §7.247 量的 abort/长度路径是同一条设计。

**第七条：`skip_special_tokens` 只影响 decode 参数，流式与一次性同口径。** F 表：默认 `<|im_end|>` 被吞掉，
关掉后作为普通文本流出（`done<|im_end|>`），两种都与一次性 `decode` 相等。因此"EOS 会不会出现在 completion 里"
完全由这个开关决定，与 stop 字符串/stop id 逻辑无关——客户端要干净文本就必须保持默认 True。

caveats:

- 只量了 Qwen3-0.6B 的 fast 字节级 BPE；sentencepiece/慢速 tokenizer 的 `decode` 语义（前导空格、`▁`）
  没有覆盖，`_decode_pending` 的"上下文窗口不前缀稳定 → 全量重 decode"回退分支在本轮一次都没触发；
- `_floor_prefix` 的"孤立 decode 比真实文本长"（`clean_up_tokenization_spaces` 把 `" ."` 改成 `"."`）
  这条防御分支没有构造出来，Qwen3 fast tokenizer 不做这种改写；
- 没有接引擎/HTTP，所以 `min_tokens` 与调度器 `_finish_reason` 的交互（长度优先于 stop id）是按 reason
  参数手工模拟的，不是端到端实测；
- 没有量 `reason="abort"` 与 `n>1` 多候选共享同一个 detokenizer 的情形；
- 没有量性能（每步 decode 窗口的 CPU 开销），本轮只关心文本正确性；
- 本轮是 release-safety 文档记录，未跑门禁、未改代码。

### 7.263 采样器的"批次无关性"实测成立：同一 seed 的 12 行 batch、逐行、打乱、重复四种调用逐 token 相同，每行独立 temperature/top_k/top_p 也不串味；top_k 并列按索引填满恰好 k 个、与同批 max_k 无关；但 top_p 的边界在"起点恰等于 p"时由 fp32 舍入决定（p=0.8 时边界 token 被丢掉）

§7.260 记到 `seed+j` 把候选拆开、重放可复现，§7.251 记过 top_k/top_p 的向量化开销，但采样器最要紧的性质——
**同一请求的采样结果不能取决于它和谁同批**——一直只有代码注释在声明。本轮用一个只读探针（CPU float32、
词表 32、逐行与整批对照）把这条连同 top_k 并列、top_p 边界、重复惩罚、greedy 短路和退化行一起量了。

| A. 批次无关性（12 行，seeds 0–11，temperature=1） | 结果 |
| --- | --- |
| 整批一次调用 | `[29,26,25,0,27,22,16,13,7,15,28,15]` |
| 逐行单独调用（batch=1） | 与整批**逐 token 相同** |
| 打乱行序 `[7,2,11,0,5,9,1,10,3,8,4,6]` 后调用 | 与整批对应行相同 |
| 同样入参重复调用 | 与第一次相同 |

| B. 异构批次（每行独立参数） | 值 |
| --- | --- |
| temperatures | `[1.0, 0.7, 1.3, 0, 1.0, 0.5, 1.7, 0.9, 1.0, 1.1, 0.6, 1.0]`（第 3 行 greedy） |
| top_k | `[-1, 3, 5, -1, 1, 10, -1, 2, 8, -1, 4, 16]` |
| top_p | `[1.0, .9, .5, 1.0, .7, 1.0, .8, 1.0, .99, .3, 1.0, .95]` |
| 整批 vs 逐行 | **完全一致**（batch 与 alone 的 12 个 token 逐个相同） |

| C. top_k 并列与批次 max_k（行 `[5,5,5,4,3,2,1,0,…]`） | k=1 | k=2 | k=3 | k=4 |
| --- | --- | --- | --- | --- |
| 单行调用保留的索引 | `[0]` | `[0,1]` | `[0,1,2]` | `[0,1,2,3]` |
| 与 max_k=8 的批次同批 | `[0]` | `[0,1]` | `[0,1,2]` | — |
| 同批里 `top_k=-1` 的行 | 原样保留（未被夹成 k=1） | | | |

| D. top_p 核边界（probs `[.50,.30,.15,.05]`） | p=0.5 | p=0.8 | p=0.95 | p=0.99 | p=1.0 |
| --- | --- | --- | --- | --- | --- |
| 保留 token 数 | 2 | **2** | 4 | 4 | 4 |
| 保留索引 | `[0,1]` | `[0,1]` | `[0,1,2,3]` | 同上 | 同上 |

| E. 重复惩罚（logits `[2,-2,0,1]`，penalty 作用于 id 0/1） | penalty=1.5 | penalty=0.5 | penalty=1.0 |
| --- | --- | --- | --- |
| 结果 | `[1.333,-3,0,1]` | `[4,-1,0,1]` | `[2,-2,0,1]`（no-op） |

| F. greedy / 退化行 / 种子 | 结果 |
| --- | --- |
| temperature=0 的 argmax | token **1** |
| 同上但对 token 1 下 ban | token **2**（ban 优先于 greedy 短路） |
| 全 `-inf` 行（温度 1，seed 3） | token **0**，输出有限，不抛异常 |
| 全 `-inf` 行 + 禁掉 0–29 | token **31**（只在未禁 id 里取） |
| seed 7 连续 5 次 | **1** 种结果 |
| 64 个不同 seed | **27** 种结果（词表 32） |
| 不传 seed：同入参连续两次 | **不同**；batch 与逐行也**不同** |

**第一条：批次无关性成立，四种调用方式逐 token 相同。** A 表：12 行、seeds 0–11、temperature=1，
整批、逐行（batch=1）、行序打乱、重复调用四者的 token 完全一致。这条是 §7.260 "seed+j 重放可复现"的底层保证：
可复现不是"整个进程重跑一次结果一样"，而是"该请求的 token 只由 (seed, 自己的 probs) 决定"。

**第二条：异构批次也不串味。** B 表把每行的 temperature/top_k/top_p 都设成不同值（含一行 greedy），
整批与逐行仍然完全一致。机制是 `_seeded_multinomial` 给每一行单独建 `torch.Generator` 并 `manual_seed`，
greedy 行直接 `continue` 不构造也不推进随机流（`sampler.py:132-146`）；如果改用整批一次
`torch.multinomial`，一行的 token 就会随它前面有几行而变。

**第三条：不传 seed 的路径确实依赖全局流。** F 表最后两行：同样入参连续调用两次结果不同，batch 与逐行也不同。
所以 README/HTTP 层说的"可复现"只在显式 `seed` 下成立；`seed=None` 时（§7.260 的缺省）同一请求两次调用
可以给出不同 completion，这是设计而非 bug，但客户端不能把它当幂等。

**第四条：top_k 的并列处理是"按值切、按索引升序填满恰好 k 个"。** C 表：`[5,5,5,4,…]` 上 k=1/2/3 分别保留
`[0]`/`[0,1]`/`[0,1,2]`，即并列组按索引从小到大补足；同一行放进 `max_k=8` 的批次里结果不变——
这消除了 `torch.topk` 并列顺序随 k 变化带来的批次依赖（`_apply_top_k` 的注释正是这个意思）。

**第五条：top_k 禁用的行不会被同批"带跑"。** C 表最后一行：`top_k=-1` 的行原样保留整行 logits，
不会因为同批另一行 k=3 而被夹到 k=1（那会静默把该行变成 greedy）。这是"per-row active mask"的直接结果。

**第六条：top_p 的边界语义是"起点 ≤ p 的 token 都保留"，恰好在边界时由 fp32 舍入决定。**
D 表：`drop = (cumsum - probs) > p`（严格大于才丢），所以 p=0.5 时起点恰好 0.5 的 token 1 被保留（2 个）；
p=0.95/0.99/1.0 保留全部 4 个。但 p=0.8 只保留 2 个而不是 3 个——起点恰好 0.8 的 token 2 在 fp32 里算成
`0.80000001 > 0.8` 被丢掉。也就是说"边界 token 含不含"在数学上是含、在浮点上不一定；对 p 恰好等于某个
累积概率的请求，客户端会看到核比预期小一个 token。

**第七条：重复惩罚的公式和文档一致，且 `penalty<1` 真是 boost。** E 表：penalty=1.5 时正 logit
`2→1.333`（除）、负 logit `-2→-3`（乘）；penalty=0.5 时 `2→4`、`-2→-1`；penalty=1.0 原样。
no-op 判据是 `|p-1| ≤ 1e-5`（不是 `p ≤ 1+eps`），所以 0.5 这种"奖励"不会被当成 no-op 静默忽略。

**第八条：greedy 短路与退化行都 fail-safe。** F 表：temperature=0 走 `argmax`，但 ban 在短路之前应用
（argmax 的 token 1 被禁后取 2，`sampler.py:161-186`）；整行 `-inf`（合法的溢出惩罚能造出来）不会抛
`invalid multinomial distribution`，而是返回一个有限 token；整词表 ban 时只在未禁 id 里均匀取（31），
不会"复活"被 min_tokens 禁掉的 eos/stop。

caveats:

- CPU + float32、词表只有 32；`maybe_compile` 在 CPU 上是 no-op，编译路径（CUDA graph 冻结 buffer 的
  out-of-place 约束）没有覆盖；
- 只验证了确定性/支撑集，没有做分布正确性检验（没有卡方/KS，也没有验证 temperature 缩放后的熵）；
- top_p 边界只用了 `[.50,.30,.15,.05]` 一组分布，fp32 舍入的结论对别的分布不一定逐位复现；
- 没有接调度器量 `min_tokens` 的 ban 布线（`prepare_bans`），也没有量 `stop_token_ids` 与 ban 的交互；
- 没有量性能（`_seeded_multinomial` 的 Python 循环每行一个 generator 在 batch 大时的开销是已知代价）；
- 本轮是 release-safety 文档记录，未跑门禁、未改代码。
### 7.264 RoPE 的约定、精度与位置布线实测：半维交错（rotate_half）约定正确、fp32 三角表在 40960 位置内最大偏差 3.2e-3、分块预填的绝对位置与 slot 对齐；但 `rope_scaling` 只认 `rope_theta`，linear/yarn 被静默忽略

位置是唯一从请求侧进入模型的连续量，而 RoPE 是唯一消费它的算子；§7.260/§7.255 只记过 `n`/分块预填的
`positions` 布线，从没量过旋转约定本身、cos/sin 表的精度和位置越界行为。本轮用一个只读探针
（CPU float32、Qwen3-0.6B 的真实几何 `head_dim=128`、`base=1e6`、`max_position=40960`，另配 `head_dim=8`
的约定实验）把这几件事一起量了。探针不写仓库：`/data/home/lucasbai/dsh_output/093525/rope/`。

| A. 旋转约定（head_dim=8，position=3，输入是 dim 0 的 one-hot） | 半维交错（本实现） | 逐维交错（另一种常见约定） |
| --- | --- | --- |
| 非零输出维度 | dim 0 = **-0.989992**、dim 4 = **+0.141120** | dim 0 = -0.989992、dim 1 = +0.141120 |
| 配对 | `(0,4),(1,5),(2,6),(3,7)` | `(0,1),(2,3),(4,5),(6,7)` |
| 结论 | 等于 HF `rotate_half`/GPT-NeoX | 不是本实现 |

| B. 数值精度（T=96，H=16，KV=2，D=128，位置含 0/1/1023/16383/32767/40959） | query | key |
| --- | --- | --- |
| 端到端 vs float64 参考，max abs | 1.83e-5 | 1.55e-5 |
| 只用 float64 表、fp32 旋转的误差 | 2.45e-7 | 2.25e-7 |
| 范数相对误差（normwise） | 4.88e-7 | — |
| 输出幅值 max abs | 4.72 | — |
| dtype | float32 进 / float32 出 | 同 |

| C. fp32 三角表误差（`base=1e6`、D=128、表 40960×1×128，占 20 MB） | 值 |
| --- | --- |
| position 0 / 1 / 255 | 0 / 4.8e-8 / 9.9e-6 |
| 1023 / 4095 / 16383 | 3.45e-5 / 2.65e-4 / 6.54e-4 |
| 32767 / 40959 | 1.26e-3 / 2.02e-3 |
| 全表 max abs（position 40897） | **3.20e-3** |
| 全表最大角度误差 | 3.30e-3 rad（出现在最高频维，`inv_freq≈0.806`） |

| D. 不变量与边界 | 结果 |
| --- | --- |
| 旋转保范数（相对变化 max） | 8.58e-8 |
| 同一向量、同一位置两次旋转 | 逐位相同 |
| 同一位置两个不同向量的点积 | 等于未旋转点积（误差 2.6e-7） |
| 位置 5 与 913（Δ=908）的点积 | 70.584159 vs fp64 公式 70.584025（误差 1.3e-4，相对 1.9e-6） |
| position = 40960（= `max_position`） | `IndexError: index 40960 is out of bounds …` |
| position = -1 | **不报错**，等价于 position 40959（静默回绕到表尾） |
| int32 位置的张量 | 接受 |
| float 位置的张量 | `IndexError: tensors used as indices must be long, int, byte or bool` |
| 空位置 `[]` | 输出 shape `[0,1,128]`，不抛 |

| E. dtype 与奇数 head_dim | 结果 |
| --- | --- |
| fp16 入参 | 输出 fp16，vs float64 误差 1.62e-3 |
| bf16 入参 | 输出 bf16，vs float64 误差 1.41e-2（约为 fp16 的 8.7 倍） |
| 表 dtype（fp16/bf16 模型下） | 始终 float32 |
| `RotaryEmbedding(7,7,…)` 构造 | 接受（只断言 `rotary_dim == head_size`） |
| `apply_rotary_emb` 收到奇数 D | `RuntimeError: The size of tensor a (4) must match … (7)` |

| F. 分块预填的位置与 slot（block_size=4，block_table `[7,9,11]`，共 10 token） | 结果 |
| --- | --- |
| 第一块 cached=0/scheduled=4 | positions `[0,1,2,3]`，slots `[28,29,30,31]` |
| 第二块 cached=4/scheduled=6 | positions `[4..9]`，slots `[36,37,38,39,44,45]` |
| 从块中间开始：cached=2/scheduled=4 | positions `[2..5]`（输入 `[104..107]`），slots `[30,31,36,37]` |
| decode（len=10，cached=9） | 输入 `[109]`，position `[9]` |
| 两条序列同批预填 | positions `[0,1,2,3, 0,1,2,3,4]`（每条序列从 0 起，不是全局连续） |

| G. `get_rope` 缓存、平台与 `rope_scaling` | 结果 |
| --- | --- |
| 同参数两次调用 | 同一对象（`lru_cache(maxsize=8)`） |
| base 10000 vs 10000.5 | 不同对象、不同表 |
| 9 个不同 key | 首 key 被逐出，重建一次表 0.36 ms |
| 表 buffer | `persistent=False` |
| CPU 上 `compile_enabled()` / `torch.compile` 包装 | `False`；`forward` 就是原函数（`maybe_compile` no-op） |
| `rope_scaling={"type":"linear","factor":2.0}` | 表与不传时**逐位相同**（被忽略） |
| `rope_scaling={"type":"yarn","factor":4.0,…}` | 同上（被忽略） |
| `rope_scaling={"rope_theta":500000.0}` | 生效（row1 第 2 维 0.99929297 vs 0.99950004） |

**第一条：旋转约定是半维交错，不是逐维交错。** A 表：给 dim 0 一个 one-hot，旋转后只有 dim 0 和 dim 4 非零，
说明配对是 `(i, i+D/2)`，即 HF `rotate_half`/GPT-NeoX 约定；逐维交错（GPT-J 式）会把能量放进 dim 1。
这决定了端口权重的写法：任何按 `(x[2i], x[2i+1])` 旋转的实现都会与仓库静默错位，且错位不报错、只损失精度。
`apply_rotary_emb` 里 `chunk(2, dim=-1)` + `cat` 就是这一约定的直接实现（`rotary_embedding.py:15-24`）。

**第二条：表布局是「前半 cos、后半 sin」，与 float64 参考逐位一致。** 缓存 shape `[maxpos,1,D]`，
`forward` 里再 `chunk(2,-1)` 拆开；A 表位置 3 的 cos/sin 与 fp64 参考差 0 / 1.9e-9（后者只是 fp32 三角函数的舍入）。

**第三条：旋转算术本身是 fp32 精确的，端到端误差全部来自 fp32 三角表。** B 表：给定表时 fp32 旋转与
float64 只差 2.5e-7（就是 fp32 乘加的舍入）；把 float64 表塞进同一个 buffer 后端到端误差从 1.83e-5 降到同一量级，
证明 1.83e-5 全是表误差。对 0.6B 的 logits 来说这个量可以忽略，但它意味着"与 float64 参考实现对齐"只能到 1e-5。

**第四条：fp32 表的误差随位置增长，长上下文最大 3.2e-3。** C 表：position 1023 时 3.4e-5，16383 时 6.5e-4，
40897 时 3.2e-3。原因是 `positions × inv_freq` 用 fp32 算角度，pos=40959 时角度到 8765 rad，
fp32 在该量级的间距已经 ~1e-3；最高频维（`inv_freq≈0.806`，每 token 约 0.8 rad）最先受影响。
3.2e-3 的 cos/sin 偏差落在幅值约 4.7 的激活上仍是 fp32 噪声级，但如果哪天真要 32k+ 外推或与 fp64 基准比
token 级一致，先要把表升级成 fp64 或做分段归约。

**第五条：保范数与相对位置语义都成立。** D 表：范数相对变化 8.6e-8（纯舍入）；同一位置旋转同一向量逐位相同；
同一位置两个向量的点积等于未旋转点积（2.6e-7）；Δ=908 的点积与 `Σ(x1²+x2²)cos(908·θ)` 的 fp64 公式
只差 1.3e-4（相对 1.9e-6）。也就是说 RoPE 只编码相对位移，缓存里存的是"绝对位置旋转过的 key"，
query 用自己位置旋转后点积自动得到相对角——这正是 §7.261 里 KV cache 能跨 chunk 复用的前提。

**第六条：位置边界是「上界排他、下界静默回绕」，不对称。** D 表：`max_position=40960` 时传 40960 抛
`IndexError`（不会静默取到 0），但传 -1 不报错而是取到最后一行（40959）。当前 `prepare_prefill`/`prepare_decode`
只会产生 `range(start,end)` 和 `len(seq)-1`，永远非负，所以生产路径安全；但任何外部直接调
`RotaryEmbedding.forward` 的测试/工具把 -1 当"填充"就会拿到一个看起来合法、其实是最后一个位置的旋转。
另外 int32 位置被接受（索引会提升），float 位置被拒绝——说明这条边界由 torch 索引规则决定，不是仓库自己校验的。

**第七条：分块预填的绝对位置与 slot 映射逐 token 对齐。** F 表三种切法（整块边界、块中间、跨块）下，
positions 严格是 `0..n-1` 的连续切片，slots 是 `block_table[i]×block_size + offset`，长度与 positions 相同；
块中间开始（cached=2）时前 2 个 token 落在 block 0 的偏移 2/3（slots 30/31），后 2 个落在 block 1 的 36/37。
decode 的 position 是 `len(seq)-1`，与 KV cache 里已有 `len-1` 个 token 的偏移一致。两条序列同批时
positions 每条从 0 重新开始（`prepare_prefill` 的 `range(start,end)` 是 per-seq 的），不是全局累加——
这正是 §7.261 里 batched decode 需要 `context_lens` 逐行区分的原因。

**第八条：`rope_scaling` 只读 `rope_theta`，linear/yarn 被静默忽略。** G 表：传
`{"type":"linear","factor":2.0}` 或 `{"type":"yarn","factor":4.0,…}` 时 cos/sin 表与不传逐位相同（甚至连对象都相同，
被 `lru_cache` 合并）；只有 `{"rope_theta":500000.0}` 生效。源码就是 `qwen3.py:54-55` 的一句
`rope_theta = rope_scaling.get("rope_theta", rope_theta)`，`factor`/`type`/`original_max_position_embeddings`
都没有被消费。Qwen3-0.6B 本身的 `config.json` 是 `rope_scaling: null`，所以本模型不受影响；但任何
带 `factor` 的 Qwen3 变体（或把 Llama/YaRN 配置直接搬过来）都会"加载成功、位置编码悄悄不对"，
而且不抛异常、不留日志。这是一条应该在文档里明说的限制，而不是继续假装支持 `rope_scaling`。

**第九条：半精度模型的表仍是 fp32，bf16 的舍入比 fp16 差 8.7 倍。** E 表：fp16/bf16 入参时
`apply_rotary_emb` 先 `x.float()` 再算、最后 `.to(dtype)` 回来，表不降精度；fp16 端到端 1.62e-3、
bf16 1.41e-2。bf16 的尾数只有 8 位，这个量级是格式本身决定的，不是 RoPE 的 bug；但它提醒 bf16 部署时
"位置编码误差"已经和 fp32 表误差（3.2e-3）同量级，二者不能再互相抵消地讨论。

**第十条：奇数 head_dim 是「构造能过、前向才炸」的潜伏路径。** E 表：`RotaryEmbedding(7,7,…)` 只断言
`rotary_dim == head_size`，能构造；`apply_rotary_emb` 里 `chunk(2,-1)` 得到 3/4 两半，`cat` 时
`RuntimeError`。仓库里所有模型的 `head_dim` 都是偶数（Qwen3-0.6B 是 128），所以这是一条潜伏约束：
换一个奇数 head_dim 的架构（或用户自定义）会在第一次前向才失败，而不是在加载时。

**第十一条：CPU 上 `@maybe_compile` 是恒等装饰器，本轮量到的就是线上路径。** G 表：
`compile_enabled()` 为 False（`platform.py:116-121` 在 CPU 上默认关）、`triton_available()` 为 False，
`RotaryEmbedding.forward` 没有被 Dynamo 包装。所以上面所有数字都是 `enforce_eager=True` 的 CPU 门禁配置下
真实执行的代码，不是编译后的另一种语义；反过来，CUDA graph/`torch.compile` 冻结 buffer 的场景没有覆盖
（`cos_sin_cache` 是 `persistent=False` 的 buffer，冻结后按位置索引读，理论上安全但未验证）。

caveats:

- CPU + float32，只测了 Qwen3-0.6B 的一组几何（D=128、base=1e6、max_position=40960）；别的 base/head_dim
  没有扫，C 表的绝对误差不能直接外推到 base=1e4 或 D=64；
- float64 参考是"数学真值"，但没有和 HF `transformers` 的 fp32 实现做 token 级 logits 对照，1.83e-5 是
  对数学而不是对另一个工程实现；
- 约定实验用的是 one-hot + 单头小表（D=8），足以分辨配对方式，但没有覆盖非连续/带 stride 的 q/k 布局
  （layout 一节只验证了 strided 输入与 contiguous 逐位相同、输入未被原地修改）；
- 位置越界只测了 `RotaryEmbedding.forward` 一层，没有走完整 `LLM.generate`（`max_model_len` 在
  `config.py:77-81` 已按 `max_position_embeddings` 夹紧，理论上到不了 40960）；
- 没有量 RoPE 的性能（每次 forward 两次 `chunk`+`cat` 的拷贝开销是已知代价，未在本轮 gate 口径下计时）；
- `rope_scaling` 的结论来自源码 + 表对照，没有构造一个真实带 `factor` 的 Qwen3 权重验证端到端输出偏移；
- 本轮是 release-safety 文档记录，未跑门禁、未改代码。
### 7.265 调度器的预算与生命周期账本实测：token 预算/`max_num_seqs` 是硬上限、只有队头能分块、新请求到达会整步压掉 decode；掉步的两条修复路径一条是全量重预填、一条是幂等重排；抢占牺牲队尾且被抢者要等赢家腾块

§7.258/§7.256 记过抢占挑谁、§7.264 记过分块预填的 positions/slot，但调度器自己的账本——
`max_num_batched_tokens` 是否真的封顶、`max_num_seqs` 是否把常驻请求算进去、被丢弃的 step 怎么补救、
抢占后受害者的块从哪来——一直只有注释在声明。本轮用只读探针（真实 `Scheduler`+`BlockManager`，
合成序列 + 只做记账的 postprocess，不做模型前向）把这些量了一遍：
`/data/home/lucasbai/dsh_output/095953/sched_budget/`。

| A. 预算与并发上限（budget=8，max_num_seqs=3，prompt 5/4/3/10） | 结果 |
| --- | --- |
| 第 1 步 | prefill，只收 seq0 的 **5** token（剩 3 也不切下一个 4-token 请求） |
| 第 2 步 | prefill，收 seq1 4 + seq2 3 = 7 token |
| 第 3–7 步 | decode，每步 3 token |
| 等 3 个常驻都结束后 | seq3 才进：prefill 8 + 2 两块 |
| 每步 token 数 max / 预算 | **8 / 8** |
| 每步序列数 max / 上限 | **3 / 3** |

| B. 只有队头能分块（prompt 20 在前，prompt 3 在后） | 结果 |
| --- | --- |
| 大队列切分 | `8, 8, 4` |
| 后面的 3-token 请求 | 等 **2 步**，轮到后一次收满 3 token |
| 小请求是否被切 | 否（首块就是 3） |

| C. 新请求到达时的 prefill 优先（max_num_seqs=3，2 个常驻在 decode） | 结果 |
| --- | --- |
| 新请求那一步 | **只有 prefill**（1 条、4 token），两个常驻的 decode 被整步推迟 |
| 下一步 | decode 3 条（2 常驻 + 新请求），每步 1 token |
| prefill 时已用块 | 6 |

| D. 被丢弃的 decode step（拿到 1 token 的活、从不 postprocess） | 结果 |
| --- | --- |
| 丢步前 | prompt 6 已 prefill 并追加 1 token，`num_tokens=7` |
| 下一次 `schedule` 看到 | 该序列回到 `waiting`，`num_cached_tokens=0`，block_table 清空 |
| 实际重跑 | **prefill 7 token**（不是补 1 token），块表重建 2 项 |
| 抢占计数 | 不变（0） |

| E. 被丢弃的 prefill 分块（队头已拿到 8 token 的活、从不 postprocess） | 结果 |
| --- | --- |
| 陈旧计数 | `num_scheduled_tokens=8`、`num_cached_tokens=0`、块表 5 项 |
| 下一次 `schedule` | 重新排 **8** token，`num_cached_tokens` 仍 0（幂等） |

| F. 抢占（4 块 × 4 token，两条 8-token 序列） | 结果 |
| --- | --- |
| 两条都 prefill 后 | used 4 / free 0 |
| 赢家要第 3 块时 | 抢占队尾受害者，free 变 1、赢家 used 3，`num_preemptions=1` |
| 受害者等待 | 连续 **6 步** free 只有 1（需要 2 块）无法重预填 |
| 赢家结束释放后 | 受害者才 prefill，free 4 → 1 |

| G. 错误路径 | 消息 |
| --- | --- |
| 池子装不下单条 | `KV cache is too small to run a single sequence: 2 total blocks x 4 tokens, sequence 13 needs 5 blocks …` |
| 空调度器 | `scheduler has nothing to run` |

| H. 随机负载（78 步、24 个随机 prompt、6 块池、4 并发） | 结果 |
| --- | --- |
| 违反预算 / 并发上限 | 0 / 0 |
| 块守恒（used+free=total）违反 | 0 |
| 同一序列同时在两个队列 / 块表超用 | 0 / 0 |
| `num_cached_tokens > num_tokens` 或空块表却有缓存 | 0 |
| 抢占次数 / 完成 prompt | 10 / 24 |

**第一条：token 预算是硬上限，且宁可不填满也不切第二个请求。** A 表第 1 步：预算 8、队头要 5，
后面的请求需要 4，剩余 3 不够——调度器**不**把 4 切成 3+1，而是让这 3 个 token 的位置空着进入下一步。
原因是 `remaining < num_tokens and scheduled_seqs` 这条 break（`scheduler.py:92`）：只有队头可以跨步切分，
后面的请求要么整条收下、要么整条等。好处是不让长 prompt 永远骑在短请求前面，代价是每步预算可能留空。

**第二条：`max_num_seqs` 把常驻请求算进去，所以新请求会被推迟而不是挤掉老请求。** A 表里 3 个常驻在 decode 时，
第 4 个 10-token 请求一直等到它们结束才被接纳；`num_active = len(self.running)`（`scheduler.py:77`）是这条的开关。
这也是 §7.232 里"请求到达后 running 集合不再无限膨胀"的机制——没有它，`waiting` 会一直并入直到 KV 池耗尽。

**第三条：prefill 优先会整步压掉 decode，ITL 会看到一次台阶。** C 表：2 个常驻正在逐 token 解码，
一个新请求到达的那一步只跑了 prefill（1 条 4 token），两个常驻的 decode 被推迟一整步；下一步才恢复成 3 条 decode。
`if scheduled_seqs: return scheduled_seqs, True`（`scheduler.py:105-106`）是"本步是 prefill 步"的语义，
不是"顺手再 decode 一点"。对在线服务这意味着新请求的首 token 不会被 decode 饿死，但已在线请求的 ITL 会抖一下。

**第四条：被丢掉的 decode step 走"全量重预填"，不是"补 1 token"。** D 表：拿到的活是 1 token 的 decode，
没有 postprocess 就丢了；下一次 `schedule` 先跑 `_requeue_unaccounted`（`scheduler.py:68`），
它做的是 `preempt` 的三件事减去计数，而 `BlockManager.deallocate` 会把 `num_cached_tokens` 清 0、块表清空
（`block_manager.py:182-189`），于是下一轮从头 prefill 整个 7 token。正确性没问题（不会把没写过的 KV 当成已有），
代价是整条 prompt 的重算；这也解释了为什么"异常后恢复"在长 prompt 上很贵——它不是免费重试。

**第五条：被丢掉的 prefill 分块是幂等重排，不会重复计账。** E 表：队头已经拿到 8 token 的活但没跑，
`num_scheduled_tokens` 是陈旧的 8；下一次 `schedule` 重新算出同样的 8（`num_tokens - num_cached_tokens`），
因为 `num_cached_tokens` 只在 `postprocess` 里推进，所以不会出现"缓存了 16 个 token 的账、只写了 8 个"。
这一条和第 4 条合起来说明：掉步的两种形态（running 里的 decode、waiting 队头的 chunk）都由
"缓存计数只在 postprocess 推进 + deallocate 清 0"这两个不变量兜住。

**第六条：抢占牺牲队尾，且受害者要等赢家腾出块才能回来。** F 表：4 块池、两条 8-token 序列各占 2 块；
赢家要第 3 块时 `can_append` 失败，`preempt(self.running.pop())` 把队尾受害者整条释放（2 块），
赢家拿到 1 块继续；接下来 6 步 free 只有 1，受害者需要 2 块所以起不来，直到赢家跑完释放 4 块才重预填。
`num_preemptions` 只加 1（不是每次重试都加）。这个"宁可让受害者等、也不反复抢占"的取舍避免了抖动，
但受害者可能被一条不断变长的赢家饿住——§7.258 记的尾部策略在这里表现为可观测的延迟。

**第七条：错误路径的消息带足了排障数字。** G 表：池子装不下单条时消息里有总块数、块大小、序列需要的块数
（"2 total blocks x 4 tokens, sequence 13 needs 5 blocks"），并且是 `RuntimeError` 而不是静默空转；
空调度器是明确的 "scheduler has nothing to run"。注意 `Config` 在构造期就会拦住
`num_kvcache_blocks < ceil(max_model_len/block_size)`（本轮先撞到的是 `ValueError`），所以调度器这条
RuntimeError 只在"prompt 比 `max_model_len` 还长"这类运行时输入上才可达。

**第八条：随机负载下账本守恒，0 违反。** H 表：78 步、24 个随机 prompt（1–10 token）、6 块池、4 并发，
每一步检查预算、并发、块守恒、块表不超用、队列无重复、缓存不超序列长度、空块表不带缓存——全部 0 违反；
期间发生 10 次抢占、24 条全部完成。这条是对上面各条的交叉验证：单点行为正确不代表组合起来守恒，
而组合起来确实是守恒的。

caveats:

- 探针不跑模型前向：postprocess 只做记账（`num_cached_tokens += num_scheduled_tokens`、追加一个 dummy token、
  调 `_finish_reason`），所以"KV 是否真的写对"由 §7.264/§7.261 覆盖，本轮只验证调度账本；
- 全部用 CPU + tiny 配置（block_size 4、词表 128、`enable_prefix_caching=False`）；前缀缓存开启时的
  块共享/引用计数没有覆盖，§7.259 只覆盖了整块命中；
- 抢占场景是手工构造的 4 块小池，生产 256 块的时序、以及 prefill 抢占（`can_allocate == -1` 那条 break）
  没有在本轮复现；
- "受害者等 6 步"是这套 4 块配置下的观测，不能当成一般延迟上界；
- 没有量性能（每步的 Python 调度开销未计时，本轮也不构造 perf 变量）；
- 本轮是 release-safety 文档记录，未跑门禁、未改代码。
### 7.266 逐层数值与形状契约实测：norm 权重永远是 fp32（fp16 输入被提升回 fp32）、1e19 输入整行静默变 0、`chunk` 不检查偶数宽度、面板 `bmm` 与 `F.linear` 逐位相同、空序列在词表头里静默借用最后一行

§7.263 记过采样、§7.264 记过 RoPE、§7.265 记过调度账本，但模型里真正逐 token 跑的四个算子——
`RMSNorm`（含融合残差）、`SiluAndMul`、`_linear` 的 decode 面板路径、`ParallelLMHead` 的
"prefill 只取每序列最后一个 token"——一直只有 docstring 在声明契约，没有实测过边界。
本轮用只读探针（真实模块、CPU、fp32，除 dtype 专项外不碰半精度）逐条量：
`/data/home/lucasbai/dsh_output/102351/layers/`。

| A. RMSNorm 数值（hidden=1024，eps=1e-6，随机权重） | 结果 |
| --- | --- |
| `[4,1024]` 随机输入 vs fp64 参考 | max abs err **4.96e-7**、max rel err **6.78e-8** |
| 输出 rms / 输入 rms | 1.1240 / 0.9853（权重把尺度拉到 1.12） |
| 全零行 | 全 0（`x*rsqrt(0+eps)`） |
| 全 1 行 | `1/sqrt(1+eps)*w[0]` = 0.4370798767，`w[0]`=0.4370800853 |
| rms 只有 1e-8 的行 | 被放大到 max abs **3.05e-5**（不是保持原样） |

| B. eps 与尺度等变性（同一行输入乘常数 c 后再 norm） | 结果 |
| --- | --- |
| c = 7.5 | 与不乘时差 **4.29e-6** |
| c = 1000 | 差 **4.29e-6** |
| c = 0.001 | 差 **2.28**（eps 与 c²·var 同量级，等比性失效） |

| C. 数值上溢（fp32，整行同值） | 结果 |
| --- | --- |
| x = 1e19 | 输出首元素 **0.0**，全 finite |
| x = 1e20 | 整行 **全 0**，全 finite |
| 机理 | `x²` 溢出成 `inf`，`rsqrt(inf)=0`，`x*0=0`；没有 NaN、没有异常 |

| D. `add_rms_forward` 的返回契约 | 结果 |
| --- | --- |
| 返回 | `(归一化结果, 残差)` 二元组 |
| 残差 vs `x+residual` | **逐位相等**（max abs err 0.0） |
| 归一化结果 vs `norm(x+residual)` | **逐位相等** |
| 残差是否被归一化 | 否 |
| 数值 vs fp64（对 `x+residual`） | 5.64e-7 |
| 链式第二步（把上一步的输出再喂残差） | `res3 == y2 + res2` 成立，abs max 10.33 |

| E. dtype 契约（half / bf16 输入） | 结果 |
| --- | --- |
| fp16 输入 + fp16 源权重 | 输出 **fp32**；权重 copy 后仍是 **fp32** |
| 同上 vs 纯 fp32 路径 | max abs err **2.25e-3** |
| bf16 输入 + bf16 源权重 | 输出 **fp32**；vs fp64 **1.76e-2** |
| 融合残差（fp16 输入） | 归一化输出 fp32，**残差 fp16**，且等于 `(x.float()+x.float()).half()` |

| F. `SiluAndMul` | 结果 |
| --- | --- |
| `[5,2048]` 输出形状 | `[5,1024]` |
| vs `silu(x[:, :D]) * x[:, D:]` | **0.0**（逐位相同） |
| vs 反过来的 `silu(up) * gate` | 差 **6.92**（可据此确认门控在前半） |
| vs fp64 | 2.63e-7 |
| 奇数宽 `[2,3]` | `chunk(3,2)` 切成 `(2,1)`，广播后静默输出 **`[2,2]`**，不报错 |
| 门控全 0 行 | 输出全 0 |

| G. `_linear` 面板路径（out=1024，in=256） | 结果 |
| --- | --- |
| rows = 1 / 2 / 3 / 8 | vs `F.linear` max abs err **全 0.0** |
| rows = 9（预填） | 走原路径，差 0.0 |
| 列序 | 8 个 128 列块各自全 1（是块拼接，不是隔 8 取一） |
| 行数 1004（不整除 8） | `_panel_plan` 返回 None，回退，差 0.0 |
| 权重非连续 `[256,1024].t()` | 回退，差 0.0 |
| 带 bias、rows=1 | 回退到 padding 路径，vs `F.linear` 差 **1.14e-5** |

| H. 面板计划与缓存 | 结果 |
| --- | --- |
| LM head `151936×1024`（155.6M 元素） | **4** 面板，视图 `[4,1024,37984]` |
| gate_up `6144×1024` / qkv `4096×1024` / down `1024×3072` | 8 / 8 / 8 |
| 阈值 | 元素数 **64,000,000**，不是行数 |
| `64,000,000×1` 细高权重 | 也走 **4** 面板（元素数达标即切换） |
| 计划缓存（按 `data_ptr`） | 首次 1 项、第二次仍 1 项、权重重绑后 2 项 |

| I. 词表头与 embedding 契约 | 结果 |
| --- | --- |
| prefill `cu_seqlens_q=[0,3,7]`、packed 7 行 | 输出 `[2,100]`，取 packed 行 **2、6** |
| decode（`is_prefill=False`） | 输出 `[7,100]`，全部行 |
| 空序列 `cu_seqlens_q=[0,0,7]` | **不报错**，`[1:]-1 = [-1,6]`，第 0 行等于 packed **最后一行** |
| embedding 正常加载 100 行 | 逐位相等，tp=1 时 forward 等于 `weight[ids]` |
| 加载 101 行 / 99 行 | `ValueError`，消息带 `101 rows but … num_embeddings=100` / `99 rows …` |
| `ColumnParallelLinear(64, 127)`（tp=1） | **不报错**，本地权重 `[127,64]`，输出 `[1,127]` |

**第一条：RMSNorm 的公式与精度都对得上，误差在 fp32 的舍入量级。** A 表：`[4,1024]` 随机输入对 fp64
参考的 max abs err 4.96e-7、max rel err 6.78e-8；全 1 行的首元素 0.4370798767 正好是
`w[0]/sqrt(1+eps)`（w[0]=0.4370800853），说明实现是 `x * rsqrt(mean(x²)+eps) * w`
（`layernorm.py:12-14`），不是 LayerNorm（没有减均值）。输出 rms 1.1240 只由权重决定，
输入 rms 0.9853——这也是为什么 norm 之后 hidden 的尺度稳定在 ~1.1。

**第二条：eps 是绝对下限，所以"小尺度输入"不等变、近零行会被放大。** B 表：c=7.5 与 c=1000
都只差 4.29e-6（fp32 舍入），但 c=0.001 差 2.28——因为 `c²·var` 掉到 1e-6 量级，和 eps 同量级了。
A 表最后一行同理：rms 只有 1e-8 的行被放大到 3.05e-5，而不是保持 1e-8。对 fp16 激活来说这不算问题
（fp16 最小值 6e-5，早就下溢了），但对"把 rms 当特征尺度"的诊断脚本是个陷阱：
norm 之后的尺度只反映权重，不反映输入。

**第三条：fp32 上溢被静默吞掉成 0，不是 NaN。** C 表：x=1e19 时 `x²=1e38` 已经溢出（fp32 max 3.4e38），
x=1e20 时 `x²=1e40` 必溢出；两种情况 `rsqrt(inf)=0`，整行输出 0，`torch.isfinite` 全是 True。
也就是说一条被污染的激活（比如 KV 里混进了 inf/巨大值）经过 norm 会**变成一条全零向量**，
继续往下算不报错、不产生 NaN，最后表现为"这个 token 的输出像没训练过"。这条和 §7.264 的
"pos 越界直接 IndexError"形成对比：RoPE 越界是响的，norm 上溢是哑的。

**第四条：`add_rms_forward` 的残差就是 `x+residual`，且归一化结果与"先加再 norm"逐位相同。**
D 表：残差与 `x+residual` 逐位相等、归一化结果与 `norm(x+residual)` 逐位相等，残差**没有**被归一化
（`residual_is_normalised=False`），链式第二步也满足 `res3 = y2 + res2`。这说明融合写法没有偷偷
改变数值路径：模型里 `h, residual = norm(x, residual)` 的语义就是"残差流累加 + 对累加和做 norm"，
与分开写等价（逐位，不只是"误差内"）。fp32 下 `total = x + residual` 直接加，没有 upcast
（`layernorm.py:36-38`），所以这条只在半精度下才有精度取舍（见第五条）。

**第五条：norm 权重永远是 fp32，于是半精度输入被提升回 fp32 输出；残差却留在半精度。**
E 表：`nn.Parameter(torch.ones(hidden))` 固定 fp32，`copy_` 只拷贝数值不改 dtype，所以即使源权重是
fp16，`self.weight` 仍是 fp32；`rms_forward` 把结果转回输入 dtype 后乘 fp32 权重，乘法的类型提升
让输出变成 **fp32**。fp16 路径 vs 纯 fp32 差 2.25e-3、bf16 差 1.76e-2——误差主要来自输入被截断，
不是 norm 本身。同一函数返回的残差却是 fp16（`total.to(orig_dtype)`），所以一个"半精度模型"实际是
混合精度：norm 输出 fp32、残差 fp16、下一层 GEMM 再把 fp32 激活和 fp16 权重相乘（又一次提升）。
这不是错误，但任何"这个模型是 fp16"的声明都不准确；也解释了为什么 CPU 上 fp32 路径没有这个问题
（orig_dtype 就是 fp32，全程不转换）。

**第六条：`SiluAndMul` 的门控在前半，且不检查宽度是否为偶数。** F 表：与 `silu(x[:, :D]) * x[:, D:]`
逐位相同（0.0），与反向映射差 6.92，所以 `gate, up = chunk(x, 2, -1)` 的顺序是确定的。
但 `torch.chunk(3, 2)` 返回 `(2, 1)` 两块，广播后**静默**输出 `[2,2]`——宽度 3 的输入不会报错，
只会得到半宽的结果。模型里 `intermediate_size` 永远是偶数，所以生产路径碰不到；但任何
"把任意宽度喂进 SwiGLU"的实验都会得到一个形状对不上预期、却不报错的结果。

**第七条：decode 面板 `bmm` 与 `F.linear` 在 1–8 行上逐位相同，列序是块拼接。** G 表：rows=1/2/3/8
的 max abs err 全是 **0.0**（不是"1e-6 内"，是逐位），说明面板路径没有改变求和顺序到能看见的程度
（同一 BLAS、同一 K 序）。列序检查用一个"第 j 个 128 列块在第 j 个输入维度上为 1"的权重，
输出 8 个块各自全 1——如果视图把列交错，1 会每隔 8 列出现一次。回退条件也都对：
行数不整除 8、权重非连续、带 bias、rows>8 都落到 `F.linear`，差 0.0；唯一有差的是带 bias 的 rows=1
（padding 到 2 行再切回，1.14e-5），因为那是一次不同形状的 GEMM。

**第八条：面板数由元素数决定，所以"细高"权重也会切 4 面板。** H 表：LM head 155.6M 元素 → 4 面板
（视图 `[4,1024,37984]`，每面板 37984 行）；gate_up/qkv/down 都是 8 面板；阈值 64M 元素。
注释里写"行数在这里不可达"（`linear.py:22-27`），但判断的是 `numel`：`64,000,000×1` 的权重
numel 正好达标、行数也整除 8，于是走 4 面板——所以"只有 LM head 会切 4 面板"这个说法只在
"其余权重都远小于 64M 元素"的模型上成立。计划缓存按 `data_ptr` 键：同指针两次调用只占 1 项，
权重重绑（tied LM head 那种）后变 2 项，不会无限增长（每个模块最多"权重数"项）。

**第九条：词表头在 prefill 只取每序列最后一个 token，空序列会静默借用最后一行。** I 表：
`cu_seqlens_q=[0,3,7]` 时取 packed 行 2、6，输出 `[2,100]`；decode 全取 `[7,100]`。
但 `cu_seqlens_q=[0,0,7]`（第一个序列为空）时 `cu_seqlens_q[1:]-1 = [-1,6]`，`-1` 是合法的负索引，
于是空序列那一行拿到的是**整个 batch 的最后一行**，不报错、不警告。正常路径不会有空序列
（调度器不会把 0-token 的序列放进来），但任何手工构造 batch 的脚本（比如本轮探针、
或未来的 CUDA graph 捕获）都可能踩到：输出的第一行看起来"有值"，其实来自别的序列。

**第十条：embedding 的行数校验是严格的，但列并行的整除校验只在 tp>1 时才有意义。**
I 表：加载 101 行或 99 行都抛 `ValueError`，消息里带实际行数与 `num_embeddings`，
这正是 §7.238 那条"narrow 会静默截断"的修复；tp=1 时 forward 等于 `weight[ids]`。
但 `ColumnParallelLinear(64, 127)` 在 tp=1 下**不报错**（`divide(127, 1)` 恒成立），
得到本地权重 `[127,64]`、输出 `[1,127]`；也就是说输出维度是否被 tp_size 整除这件事，
在单卡配置下完全没有被检查，只有多卡才会在 `divide` 里炸。对单卡用户这不是问题，
但它意味着"127 个输出特征"这类配置能一路跑到 GEMM 才因为别的原因失败。

caveats:

- 探针不跑完整模型前向，也不加载 checkpoint：权重是随机初始化/手工 copy 的，
  所以"真实模型的 norm 权重分布"没有覆盖；
- fp16/bf16 专项是手工把张量转 dtype 再喂模块，不是真的半精度加载；
  而且 `copy_` 不改 dtype 这一点意味着"半精度模型"在 norm 处实际是混合精度（见第五条），
  真正加载半精度 checkpoint 的行为需要单独验证；
- `_linear` 的面板计时（docstring 里的 34.8→18.9 ms 等）没有复测，本轮只验证数值与形状；
- `64,000,000×1` 的权重是 `torch.empty` 只测形状决策，没有真正做 bmm（内存 256 MB，
  做 GEMM 没有意义）；生产里不会有这种形状；
- 多卡（tp>1）路径全部未覆盖：本轮 tp_size 恒为 1，`mask`/`all_reduce`/`gather` 分支只读了代码；
- 空序列借最后一行是 `ParallelLMHead` 的行为，调度器正常不会产生空序列，属于"手工 batch"的陷阱；
- 没有量性能，本轮不构造 perf 变量；release-safety 文档记录，未跑门禁、未改代码。
### 7.267 checkpoint 加载器拒绝矩阵实测：形状广播 / int8 / fp8 / 缺失分片 / 重复键 / 绑定别名都会报错，但报错不是原子的——拒绝发生在第二阶段，排序在前的权重已经写进参数，打包投影会留下"一半是 checkpoint、一半是哨兵"

§7.266 记了 norm 权重永远是 fp32，其中一条推论是"checkpoint 里的 dtype 不会改参数 dtype"。本轮顺着这条
把 `utils/loader.py` 的整张拒绝矩阵跑了一遍：用一个 5 参数的 tiny 模型（qkv 打包、gate_up 打包、
o_proj、embed、lm_head）+ 手工写的 safetensors，逐条验证哪些坏 checkpoint 会被拒、消息带什么数字，
以及**被拒之后模型被写到了什么程度**：`/data/home/lucasbai/dsh_output/104648/loader/`。

| A. 正确加载（8 个 key，5 个参数） | 结果 |
| --- | --- |
| 5 个参数与期望值 | 全部逐位相等 |
| qkv 行序 | q `[0:64]`、k `[64:96]`、v `[96:128]`（8/4/4 头 × head_dim 8） |
| gate_up 行序 | gate `[0:32]`、up `[32:64]` |
| fp16 checkpoint 载入 fp32 模型 | 加载成功，参数仍是 **fp32**，值等于 `half().float()`（逐位） |

| B. 拒绝矩阵（safetensors key 按字母序处理） | 异常 / 关键词 | 写入足迹 |
| --- | --- | --- |
| `q_proj.weight` 形状 `(1,64)`（目标 `(64,64)` 分片） | `ValueError`：`right-align the tensor and repeat its size-1 dimensions` | 5/5 参数被改动（见 C） |
| `q_proj.weight` 形状 `(128,64)`（整块 qkv 塞进 q 分片） | 同上，`sizes differ at dimension(s) 0` | 同上 |
| `embed_tokens.weight` int8 | `ValueError`：`which is not a floating-point weight` | **5/5 仍是哨兵** |
| `embed_tokens.weight` fp8_e4m3fn | `ValueError`：`sub-byte floating-point *storage* format` | **5/5 仍是哨兵** |
| 缺 `k_proj`+`v_proj` 分片 | `ValueError`：`packed projection(s) did not arrive in full: qkv_proj.weight received ['q'] but needs ['k','q','v']` | **5/5 仍是哨兵**（第一阶段拦下） |
| 缺 `o_proj` 整参数 | `ValueError`：`1 parameter(s) never arrived … o_proj.weight` | o_proj 仍是哨兵，其余 4 个已加载 |
| 同一 key 出现在两个文件、值不同 | `ValueError`：`appears in both 00.safetensors and 01.safetensors`、`mismatch … : 1` | 5/5 已加载（拒绝在第二次写入时） |
| 同一 key 两个文件、值相同 | 加载成功（幂等拆分） | 5/5 已加载 |
| 绑定别名（lm_head 与 embed 同存储）值相同 | 加载成功（4 个参数） | 4/4 已加载 |
| 绑定别名值不同 | `ValueError`：`tied alias, but they carry different values (mismatch … : 7.04503)` | 1/4 仍是哨兵 |
| 纯未知 key `rotary_emb.inv_freq` | **不报错**，warning：`matches no parameter of Tiny; skipping it` | 5/5 已加载 |
| 未知的打包分片 `model.layers.99…q_proj.weight` | `ValueError`：`is a shard of the packed projection 'qkv_proj' … no destination parameter` | **5/5 仍是哨兵** |
| 已融合 key `gate_up_proj.weight` | `ValueError`：`stores the already-fused projection` | **5/5 仍是哨兵** |
| 空目录 / 不存在的目录 | `FileNotFoundError`：`no *.safetensors found in …` | **5/5 仍是哨兵** |

| C. 拒绝的写入足迹（哨兵 `-777`；key 字母序 embed→gate→k→lm→o→q→up→v） | 结果 |
| --- | --- |
| 坏 key 是 `q_proj`（第 6 个） | qkv **mixed**（只有 k 的 64:96 被写）、gate_up **mixed**（只有 gate 的 0:32）、o/embed/lm 已加载，up/v 从未处理 |
| 坏 key 是 `v_proj`（最后） | qkv **mixed**（q、k 已写，v 缺）、gate_up/o/embed/lm 全部已加载 |
| 坏 key 是 `embed_tokens`（第 1 个） | 5/5 仍是哨兵 |

**第一条：正确加载是逐位可验证的，打包行序就是 q/k/v 与 gate/up。** A 表：8 个 key 写进 5 个参数后
每个参数都与手工拼出来的期望张量逐位相等；qkv 的三段按 `q`、`k`、`v` 顺序拼接，gate_up 按 `gate`、
`up` 顺序拼接，与 `QKVParallelLinear.weight_loader` 里 `shard_offset` 的加法一致
（`linear.py:203-215`）。这条是下面所有拒绝的基准：没有它，"拒绝"就只是在拒绝一个本来也装不对的东西。

**第二条：checkpoint 的 dtype 不会改模型 dtype，fp16 文件装进 fp32 模型就是 fp32。**
A 表最后一行：把 8 个张量全部存成 fp16 再加载，加载成功，参数仍是 **fp32**，且值与
`half().float()` 逐位相等——也就是说精度在 `copy_` 那一刻按 checkpoint 截断，之后模型继续用 fp32 算。
这与 §7.266 第五条是同一件事的两端：模型精度由**参数创建时的 dtype**决定，`--dtype float16` 要想真的
改变计算精度，必须在建模型时就建 fp16 参数，而不是靠加载一个 fp16 checkpoint。

**第三条：形状广播是最危险的一类，拒绝消息把"会被复制成 2048 行"讲清楚了。** B 表前两行：
`(1,64)` 塞进 `(64,64)` 分片、`(128,64)` 塞进 `(64,64)` 分片都被拒，消息里带源形状、目标形状、
以及"它是 `qkv_proj.weight`（形状 `(128,64)`）的分片视图"三层信息，并说明 `copy_` 会右对齐 + 广播。
第二种情况值得单独记：一个**完整的** qkv 张量（形状正好是打包参数的总形状）也不能顶替一个分片，
因为 loader 先 `narrow` 到 shard，此时形状对不上就拒绝——它不会"聪明地"把整块切开。

**第四条：整数码与 fp8 码都被当成"不是权重"拒绝。** int8 那条走 `_require_float_kind` 的
`is_floating_point()` 分支；fp8_e4m3fn 的 `is_floating_point()` 是 True，所以靠 `itemsize < 2` 拦
（`loader.py:17-26`），消息点明"fp8 是带 scale 的编码、这个 loader 不读 `*_scale_inv` 侧车"。
两条都在**第一个 key**（embed 字母序最前）就拒绝，所以模型 5/5 参数保持哨兵——这类错误是干净的。

**第五条：打包分片缺失在第一阶段就被拦，整参数缺失要到第二阶段末尾。** B 表第 5、6 行：
缺 k/v 时 `arrived` 集合只有 `{'q'}`，与 mapping 要求的 `{'k','q','v'}` 不等，
在第一阶段（`loader.py:251-283`）就抛，一个字节都没写；而"整个 `o_proj` 没出现"只能在所有文件读完后
从 `named_parameters()` 反查，此时其它 4 个参数已经写好，o_proj 保持哨兵。这也意味着
"缺一个打包分片"比"缺一个普通参数"更早失败、代价更小。

**第六条：重复 key 的判定是"同槽位且值不同"，值相同则允许。** B 表第 7、8 行：同一个
`o_proj.weight` 出现在两个文件、值差 1.0 时抛 `appears in both …`，并给出最大元素差 1；
值完全相同时加载成功。这是对的取舍——分片导出偶尔会在两个文件里重复同一个 key（值相同），
真正的危险是两个副本不一致时的"后写覆盖"，所以判定放在 `(data_ptr, shard)` 槽位上而不是 key 名上。

**第七条：绑定别名（tied embedding）用同一条规则，值不同就拒绝并报出差异量级。**
B 表第 9、10 行：`lm_head.weight` 与 `embed_tokens.weight` 共享存储时，值相同则加载成功（4 个参数），
值不同则抛 `tied alias, but they carry different values (mismatch … : 7.04503)`。这条把
`config.tie_word_embeddings` 的真假变成了可检查的事实：一个声明 tied 但导出了两份不同权重的
checkpoint 不会被"最后一个 key 赢"悄悄吞掉。

**第八条：未知 key 有两副面孔——普通 key 只 warning，打包分片 key 直接拒绝。**
B 表第 11、12 行：`rotary_emb.inv_freq` 这种与任何参数都不匹配的普通 key 只记一条
`matches no parameter of Tiny; skipping it`，加载继续且 5/5 参数正确；但
`model.layers.99…q_proj.weight` 的 owner 是 `q_proj`、在打包 mapping 里，于是会被改写成
`…qkv_proj.weight` 并去 `get_parameter`，找不到就抛"checkpoint 声明了模型没有的层/模块"。
同一个"未知 key"因为是否属于打包投影而得到完全不同的处理，这是有意的（普通多余张量无害，
打包分片缺失会留下 `torch.empty` 垃圾），但读代码的人容易以为"未知 key 一律跳过"。

**第九条：报错不是原子的——拒绝发生在第二阶段，排序在前的权重已经写进参数。**
C 表是本轮最值得记的一条：`load_model` 的 docstring 说"The whole checkpoint is planned, and
validated, before a single byte is copied"（`loader.py:235`），但形状/dtype 校验其实在第二阶段的
`_admit` 里逐张量做（`loader.py:322`），所以一个坏张量只会阻止**它自己和它之后**的写入。
坏 `q_proj`（字母序第 6）时：embed、o、lm 已完整加载，gate_up 只有 gate 那半、qkv 只有 k 那半，
up/v 从未被处理——两个打包参数处于"一半 checkpoint、一半 `-777` 哨兵"的状态。
坏 `v_proj`（字母序最后）时只差 v，但 qkv 同样是 mixed。
第一阶段能保证的只是"名字/完整性"，不能保证"每个张量的形状和 dtype"。

**第十条：这条足迹的实际影响取决于调用方，但它把"重试一次就好"变成了错误假设。**
如果调用方在异常后丢弃模型对象（当前 `LLM` 初始化路径就是这样），半写状态随对象一起被回收，
影响为零；但任何"加载失败后原地重试/换一个 checkpoint 再试"的调用方会拿到一个
qkv 里混着上一份 checkpoint 的 k、这一份的 q 的参数，而且没有任何标记说明它是脏的。
干净的修法是在第一阶段把每个 `(dst, src)` 的形状/dtype 也预演一遍（`_admit` 已经能做到不写字节），
代价是对每个张量多一次 `f.get_tensor` + 一次 `copy_` 拦截——本轮只记录，不改代码。

caveats:

- tiny 模型是手工搭的 5 参数模型（qkv 8/4 头、gate_up 2×32、词表 32），不是 Qwen3-0.6B；
  真实的 300+ 张量、多分片、`model.layers.N` 命名没有覆盖；
- 全部 `tp_size=1`：`ColumnParallelLinear`/`RowParallelLinear`/`VocabParallelEmbedding` 的
  多卡 `narrow`/`chunk` 路径只读了代码，没有在 tp>1 下跑；
- safetensors 的 key 顺序是实现细节（本轮观测到是字母序），C 表的足迹依赖它；
  换一个写入顺序，"哪些参数已写"会变，但"非原子"这个结论不变；
- `load_model` 内部会临时替换 `torch.Tensor.copy_`（`_admit`），本轮探针与它共存，没有单独验证
  多线程/并发加载下这个替换的行为；
- 没有量加载耗时；`--dtype float16` 的真实建模型路径未覆盖（第二轮 §7.266 第五条只测了模块级 dtype）；
- release-safety 文档记录，未跑门禁、未改代码。
### 7.268 平台策略实测：四个环境变量对"设成空串"有四种反应、设备字符串一路透传到 `torch.set_default_device` 才炸、`MINI_VLLM_ATTN=flash` 在纯 CPU 主机上被无条件接受、prefill 线程加宽对每个 prefill 都生效（短 prefill 也从 8 抬到 16）、cgroup headroom 对 usage 失败关闭而对 limit 失败打开

§7.265 到 §7.267 走的是"引擎内部的行为契约"（调度、逐层数值、加载器拒绝）。本轮换到最外面一层：
`platform.py` 的运行时策略——设备解析、注意力后端选择、`torch.compile` 开关、prefill 线程数、
cgroup 内存余量。这些函数都不需要跑模型，所以探针是纯函数的：把环境变量逐个设过去、把
`os.cpu_count` 与 `torch.cuda.*` 打桩、用 `MINI_VLLM_CGROUP_ROOT` 搭假 cgroup 树，再读回返回值；
`_run_prefill` 用一个只记录 `torch.get_num_threads()` 的 stub 模型调用，验证加宽与 `finally` 还原。
证据在 `/data/home/lucasbai/dsh_output/111903/platform/{platform_probe.py,platform_probe.json,device_downstream.py,downstream.json}`；
本轮无 perf 变量、不跑门禁、不改代码。

| A. 设备解析（本机 `torch.cuda.is_available()=False`） | `resolve_device` | `is_cuda` |
| --- | --- | --- |
| `"auto"` / `"Auto"` / `"AUTO"` / `""` | `cpu` | `False` |
| `"cpu"` | `cpu` | `False` |
| `"CPU"` | **`CPU`**（原样） | `False` |
| `"cuda"` / `"cuda:1"` | 原样透传 | `True` |
| `"cudafoo"`（不是合法设备） | **原样透传** | **`True`** |
| `"xpu"`（本机无此设备） | 原样透传 | `False` |
| `" auto"`（前导空格） | **`" auto"`**（不 strip） | `False` |
| `MINI_VLLM_DEVICE=cuda` + `"auto"` | `cuda` | — |
| `MINI_VLLM_DEVICE=cuda` + 显式 `"cpu"` | `cpu`（显式优先） | — |
| `MINI_VLLM_DEVICE=""` + `"auto"` | `cpu`（空串当没设） | — |
| `MINI_VLLM_DEVICE=bogus` + `"auto"` | **`bogus`** | — |

| B. 透传之后由谁拒绝 | 结果 |
| --- | --- |
| `torch.device("cudafoo")` | `RuntimeError: Expected one of cpu, cuda, ipu, xpu, … device type at start of device string: cudafoo` |
| `torch.device("CPU")` | 同上（大写类型名不被接受） |
| `torch.device(" auto")` | `RuntimeError: Invalid device string: ' auto'` |
| `torch.device("xpu")` | 成功（只解析字符串，不看硬件） |
| `Config(model=Qwen3-0.6B, device="cudafoo")` | **成功**，`config.device == "cudafoo"` |
| `Config(..., device=" auto")` / `device="cuda:7"`（0 卡） | **成功** |
| `torch.cuda.manual_seed_all(0)`（CPU build） | 静默 no-op，不抛 |

| C. `attention_backend` / `compile_enabled`（`flash_attn` 与 `triton` 均未安装） | 结果 |
| --- | --- |
| `MINI_VLLM_ATTN` 未设 / `auto` | `naive` |
| `flash` / `FLASH` / `Flash` | **`flash`**（小写化后接受，不查可用性） |
| `naive` / `Naive` | `naive` |
| `flashattn` | `ValueError: unknown MINI_VLLM_ATTN='flashattn'` |
| `""`（设了但为空） | **`ValueError: unknown MINI_VLLM_ATTN=''`** |
| `MINI_VLLM_COMPILE` 未设 | `False`（CPU 默认关） |
| `1` / `true` / `TRUE` / `yes` / `on` | `True` |
| `0` / `false` / `no` / `off` / `""` / `2` | `False` |
| `"True "`（尾空格） | **`False`**（不 strip） |
| `maybe_compile(fn)` 关闭时 | 返回原函数本身（`wrapped is fn`），`@maybe_compile` 同理，调用正常 |

| D. `prefill_threads`，按 `os.cpu_count()` 打桩（本机 logical 32 / physical 16） | `wide=True` | `wide=False` |
| --- | --- | --- |
| logical 1 / 2 | 1 / 1 | 1 / 1 |
| logical 4 / 8 / 12 | 2 / 4 / 6 | 2 / 4 / 6 |
| logical 16 | **12** | 8 |
| logical 24 | **18** | 12 |
| logical 32（本机） | **24** | 16 |
| logical 48 / 64 / 96 | 24（封顶） | 16（封顶） |
| `configured=0` / `-5` | 1 / 1 | 1 |
| `configured=4` / `32` | **24 / 24**（正数被忽略） | — |
| env `8` / `24` | 8 / 24 | — |
| env `0` / `-3` | 1 / 1 | — |
| env `" 10 "` | 10（`int()` 吃空白） | — |
| env `4` + `wide=False` | — | **16**（env 只作用于 wide） |
| env `abc` | `ValueError: MINI_VLLM_PREFILL_THREADS='abc' is not an integer` | — |

| E. `wide_prefill_applies(positions)`（下限 `_WIDE_PREFILL_MIN_TOKENS=256`） | 结果 |
| --- | --- |
| 单序列 0..255（正好 256） | **`True`**（`< 256` 才拒） |
| 单序列 0..254（255 个） | `False` |
| 单序列 0..299 / 500..799 / 1000..1255 | `True`（只看是否严格 +1，起点无关） |
| 两条 128 + 128 / 两条 200 + 200 | `False`（每个序列边界都重置） |
| 0..199 接 201..256（有缺口） | `False` |
| 空 tensor / decode 的 0..7 | `False`（空走长度早退，不碰 `[1:]`） |

| F. `_run_prefill` 的线程切换（stub 模型记录调用时的 `torch.get_num_threads()`） | 进入时 | 返回后 |
| --- | --- | --- |
| configured 8 + 300 token 单序列 | **24** | 8 |
| configured 8 + 100 token 单序列 | **16** | 8 |
| configured 16 + 300 token | 24 | 16 |
| configured 16 + 100 token | 16（不切换） | 16 |
| configured 32 + 300 token | 32（`target<=configured`，不切换） | 32 |
| configured 8 + 300 token + env `4` | **8**（不切换，4 ≤ 8） | 8 |
| configured 8 + 300 token + env `24` | 24 | 8 |
| configured 8 + 300 token，模型抛 `RuntimeError` | 24 | **8**（`finally` 还原，异常继续上抛） |

| G. `cgroup_memory_headroom_bytes`（假树，路径取本进程真实的 `/proc/self/cgroup`） | 结果 |
| --- | --- |
| 本层 `memory.max=1GiB`、`current=300MiB` | 724 MiB（759169024） |
| 只有 `memory.high=512MiB`、`current=300MiB`（未超） | 212 MiB（222298112） |
| 只有 `memory.high=512MiB`、`current=600MiB`（**已超**） | **`None`**（跳过该层，无祖先 limit） |
| 有 `max=1GiB`、缺 `memory.current` | **0**（usage 不可证 → 失败关闭） |
| `memory.current="max"` | **0** |
| `max=100MiB` < `current=300MiB` | 0（clamp） |
| `max="max"` 且 `high="max"` | `None` |
| `max="abc"`（乱码） | **`None`**（当成没限制，继续往上） |
| 本层无文件、父层 `max=2GiB`/`current=1GiB` | 1 GiB |
| 两层祖先都 `max=2GiB`、`current` 1GiB 与 0 | 1 GiB（取最紧） |
| 本层 2GiB/1GiB + 父层 1200MiB/1GiB | **176 MiB**（父层更紧） |
| 整棵树没有 `memory.*` 文件 | `None` |
| `available_memory_bytes()`（本层 `max=400MiB`、`current=100MiB`） | 300 MiB（314572800），本机 MemAvailable 约 41.95 GiB |
| `cuda_device_count()` | 0，`cache_info()` = hits 1 / misses 1 / maxsize 1 |

**第一条：同一个"设了但为空"的环境变量，四个开关有四种反应。** C 表与 A 表对照：
`MINI_VLLM_ATTN=""` 直接 `ValueError` 让引擎建不起来；`MINI_VLLM_DEVICE=""` 被 `if env:` 当成没设、
静默回落到 auto；`MINI_VLLM_PREFILL_THREADS=""` 同样被 `if env:` 忽略、静默用默认宽度；
`MINI_VLLM_COMPILE=""` 被 `is not None` 接住、`"" not in (…)` 判成 `False`（恰好等于默认）。
也就是说 `export MINI_VLLM_ATTN=`（清空而不是 unset）这种常见写法是唯一会炸的一个，而且错误消息里
打印的是**小写化之后**的空串 `unknown MINI_VLLM_ATTN=''`，看不出原始大小写。同一张表里还有第二处
不对称：`MINI_VLLM_COMPILE="True "`（尾空格）判成 `False`，而 `MINI_VLLM_PREFILL_THREADS=" 10 "`
因为走 `int()` 反而被正确接受——两个"布尔/整数环境变量"对空白的处理是相反的。

**第二条：设备字符串从不校验，坏值一路活到 `ModelRunner` 里的 `torch.set_default_device`。**
A 表：`resolve_device` 只把 `auto`（大小写无关）翻成 cuda/cpu，别的一律原样返回——`"CPU"`、`"cudafoo"`、
`" auto"`、`"cuda:7"` 全部原样。B 表是后果：`Config.__post_init__`（`config.py:74`）只调一次
`resolve_device` 就把值存进 `config.device`，所以 `Config(device="cudafoo")`、`Config(device=" auto")`、
`Config(device="cuda:7")` 在一台 0 卡机器上**全部构造成功**，真正的拒绝发生在后面
`torch.set_default_device(self.device)`（`model_runner.py:113`），抛的是 torch 自己的
`Expected one of cpu, cuda, …` / `Invalid device string`——**消息里没有 `MINI_VLLM_DEVICE`、也没有
`--device` 字样**，用户拿着这条错误很难定位到是哪个环境变量。更隐蔽的是 `is_cuda` 用的是
`str(device).startswith("cuda")`：`"cudafoo"` 判为 `True`，于是 `seed_everything`（`llm_engine.py:268`）
会走进 CUDA 分支调 `torch.cuda.manual_seed_all`；本机 CPU build 上这个调用是静默 no-op，所以
"设备名拼错"在 0 卡机器上不会立刻暴露，要等到建模型的 `set_default_device` 才炸。

**第三条：`MINI_VLLM_ATTN=flash` 是"请求"不是"承诺"，读它的地方不查可用性，真正决定路径的是
`q.is_cuda`。** C 表：本机 `flash_attn_available()` 与 `triton_available()` 都是 `False`，但
`MINI_VLLM_ATTN=flash` 照样返回 `flash`——`attention_backend` 只做字符串合法化。这个值到
`attention.py:414` 才被和设备一起检查（`if self.backend == "flash" and q.is_cuda and …`），所以纯 CPU 上
它有两种结局：`kvcache_block_size=256` 时静默走 naive（后端字段仍是 `flash`，日志里看不出来）；
默认的 `block_size=32` 时先在 `model_runner.py:103` 撞上
`the flash-attn paged backend requires kvcache_block_size % 256 == 0`——**这条消息只提 block size，
一个字都没提"你在 CPU 上没有 flash-attn"**，是最容易误诊的一条。合法化与可用性检查分开本身不算错
（可用性检查在热路径上更贵），但错误消息应该把"请求了 flash 但本机不可用"说出来。

**第四条：`wide_prefill_applies` 只决定"16 还是 24"，而 `_run_prefill` 对每一个 prefill 都加宽。**
E 表给出谓词边界：256 个 token 是**包含**的（`< 256` 才返回 False），并且只看"严格 +1"，所以从
偏移 500 或 1000 开始的 256/300 个位置（chunked prefill 的续块）也算 wide，而两条 prompt 拼起来
（128+128、200+200）即使总数超过 256 也不算。F 表是本轮最值得记的一行：`configured=8` 时，
300 token 的单序列进入时是 24 线程，**100 token 的单序列进入时也是 16**——因为
`prefill_threads(wide=False)` 返回"每个物理核一线程、封顶 16"，而 `_run_prefill` 只在
`target <= configured` 时才跳过切换。这与 docstring 里"everything else must keep the shipped 16"
是一致的（它说的就是 16，不是 decode 的 8），但和"只有单条长 prompt 才加宽"的直觉不一致：
短 prefill 同样要付一次 `set_num_threads(16)` + 还原（docstring 说这对是 0.50 µs，所以代价可忽略），
真正的 SMT 宽度（24）才由谓词把关。

**第五条：`target <= configured` 意味着只加宽、不下调，env 覆盖在实践中也只能抬高。**
F 表两行：`configured=32` 时 `target=24`，直接 `return self.model(...)`，进入时仍是 32；
env `4` + `configured=8` 时 `target=4 ≤ 8`，同样不切换，预填阶段跑在 8 线程上。
D 表还给出一个更极端的组合：logical 8（physical 4）的主机上 `wide=4`、`narrow=4`，
若用户 `--threads 8`，预填时既不会降到 4 也不会升，完全等于 decode 的线程数。
所以 `MINI_VLLM_PREFILL_THREADS` 的真实语义是"**上限**，且只有比当前线程数大时才生效"，
想用它把预填线程压小是做不到的（只能改 `--threads`，而那会同时压低 decode）。

**第六条：`available_memory_bytes` 的 CUDA 分支是死代码。** 它第一行是 `if is_cuda():`——**不带参数**，
而 `is_cuda(None)` 是 `str(None).startswith("cuda")`，永远 `False`（A 表 "None" 行）。
本轮把 `torch.cuda.is_available` 打桩成 `True`、把 `torch.cuda.mem_get_info` 打桩成"一被调用就抛"，
`available_memory_bytes()` 仍返回 MemAvailable（45042106368），说明它根本没进 CUDA 分支。
当前唯一调用点在 `model_runner.py:251` 的 CPU `else` 里，所以没有现实后果；但函数名与 docstring
承诺的是"CUDA 上返回显存空闲"，任何新调用点（比如以后给 CUDA 路径复用）都会静默按主机内存算。

**第七条：cgroup headroom 对 usage 失败关闭、对 limit 失败打开——方向相反。**
G 表：`memory.current` 缺失或写成 `"max"` 时 headroom = **0**（代码注释里写明"usage we cannot prove
is usage we must assume: fail closed"），下游是启动时那句
`not enough memory for a single KV-cache block`；而 `memory.max` 写成 `"abc"` 时
`_cgroup_int` 返回 `None`，被当成"这个 cgroup 没有限制"继续往祖先找，最终 `None` →
`available_memory_bytes` 返回整机的 41.95 GiB。也就是说一个**拼错的 limit 文件**会静默退化成
"无限制"，而一个拼错的 usage 文件会硬拒——两者都是"读不懂"，但风险方向相反：前者让进程
按整机内存规划 KV cache 然后被内核杀，后者只是让启动失败。取最紧的逻辑本身是对的
（本层 2GiB/1GiB + 父层 1200MiB/1GiB → 176 MiB；两层祖先取 1 GiB；只在祖先设 limit 也生效）。

**第八条：`memory.high` 单独存在且已经超限时，"最紧的那层"被整个丢掉。**
G 表第 3 行：`memory.high=512MiB`、`current=600MiB`、没有祖先 limit 时返回 `None`。
代码注释（`platform.py:230-237`）解释了取舍：`memory.high` 只是强制回收的节流阀不是杀开关，
"已经超了"说明内核此刻在限流而不是即将 OOM，报 0 会把一个还活着的进程变成硬启动拒绝，
所以跳过该层、让真正的 `memory.max` 决定。代价是：如果没有祖先 `memory.max`，
调用方看到的是"完全没有限制"，而这恰恰是最应该紧张的一种状态。未超时它又确实当 ceiling 用
（212 MiB 那行），所以同一个文件"超了就当没限制、没超就当限制"——这个非单调性是刻意设计的，
但读 docstring 的"The result is clamped at 0: a limit below current usage means no headroom"
很容易以为超限一律返回 0。

**第九条：本机实测量级。** logical 32 / physical 16 的 EPYC 7K62 上，`prefill_threads()` 默认
**24**、`wide=False` 为 **16**，即默认配置下每个 prefill 都会从 `--threads` 的计数切到 16 或 24
再切回来；`cuda_device_count()` 为 0 且 `lru_cache(maxsize=1)` 已生效（hits 1 / misses 1）；
本机 cgroup 是 `user.slice/…/dsh-subprocess-*.scope`，真实树里没有 `memory.max`，
所以 `available_memory_bytes()` 等于 MemAvailable（约 41.95 GiB），KV cache 预算按整机算。

caveats:

- 探针是纯函数级的，没有建引擎、没有跑模型；`_run_prefill` 用的是只记录线程数的 stub 模型，
  `self.model` 的真实 `compute_logits` 路径没走到；
- 线程矩阵靠给 `os.cpu_count` 打桩，真实 16c/32t 主机只验证了 logical 32 这一列
  （wide 24 / narrow 16）；`physical = logical // 2` 在非 SMT 主机上是错的这一已知简化没有重新验证；
- cgroup 全部用 `MINI_VLLM_CGROUP_ROOT` 假树 + 本进程真实 `/proc/self/cgroup` 路径，
  没有真的把进程放进 `MemoryMax` 限制里跑（真限制会直接影响 pytest 本身）；
  `_cgroup_self_path` 的"非 v2 主机返回空串"分支无法伪造，只读了代码；
- `MINI_VLLM_ATTN=flash` 在 GPU 主机上的真实路径无法验证（本机 0 卡、无 flash-attn），
  只验证了 CPU 上"接受 + 被 `q.is_cuda` 挡回 naive"与 block_size 检查两条；
- `torch.compile` 在本机恒为关闭（CPU 默认），`maybe_compile` 只验证了"关闭时返回原函数"，
  编译路径（`torch.compile` 成功/失败回退）没有触发；
- release-safety 文档记录，未跑门禁、未改代码。
### 7.269 增量 detokenizer 的流式契约实测：多字节字符被扣到完整才发、`min_tokens` 是"永久丢弃窗口内的 stop"而不是"延后"、stop id 只在 reason 为 stop 时裁剪、重写型 tokenizer 的 delta 拼不回全文

§7.268 走的是平台策略，本轮回到最贴近用户的一层：`utils/detokenizer.py` 的
`IncrementalDetokenizer`。流式接口的正确性没法从最终字符串看出来——最终串对了，客户端收到的
delta 序列仍可能多一个字符、少一个字符或者出现 `\ufffd`。所以本轮用三个 tokenizer 逐 token 喂：
真实的 Qwen3 tokenizer（多字节汉字与特殊 token）、一个字节级 fake（可控地制造半个 UTF-8 字符）、
一个会重写前一个字符的 fake（`decode(["a"," "])` 是 `"a "` 而 `decode(["a"," ","."])` 是 `"a."`，
即 `clean_up_tokenization_spaces` 的行为），每次记 delta、`emitted`、`finalize` 与是否冻结。
证据在 `/data/home/lucasbai/dsh_output/114718/detok/{detok_probe.py,detok_probe.json}`；
本轮无 perf 变量、不跑门禁、不改代码。

| A. 无 stop 的普通流（Qwen3 tokenizer，`CONTEXT_TOKENS=4`） | 结果 |
| --- | --- |
| `你好，世界`（3 token）逐步 delta | `["你好", "，", "世界"]` |
| 每一步 `emitted == decode(ids[:i])` | **3/3 全等**（词表头/前导空格的重写没有发生） |
| 4 字节字符 `𠀀` 被切成 3 个 token（`[172, 63219, 222]`） | delta `["", "", "𠀀"]`，**任何一步都没有 `\ufffd`** |
| 上述流的最终 `emitted` | `𠀀`，与 `decode(整段)` 逐位相等 |
| 中间夹一个 eos token，`skip_special_tokens=True` | delta `["你好", "", "世界"]`（eos 贡献空串） |
| 同上，`skip_special_tokens=False` | delta `["你好", "<\|im_end\|>", "世界"]` |
| 两种 skip 设置的 `emitted` | 都等于各自的 `decode(整段)` |

| B. stop 字符串（Qwen3 tokenizer） | delta / finalize | 是否泄漏 stop |
| --- | --- | --- |
| `"你好，世界。"`，stop `["。"]`（len 1，holdback 0） | delta `["你好，世界"]`，一次切掉 | 否 |
| `"你好，世界"`，stop `["世界"]`（holdback 1） | delta `["你好，"]` | 否 |
| `"你好，世界"`，stop `["END"]`（不出现） | delta `["你好，"]` + finalize `"世界"` | 否 |
| `"你好"`，stop `["你好，世界"]`（stop 比全文长，holdback 4） | delta `[""]` + finalize `"你好"` | 否 |
| stop 列表含空串 `["", "。"]` | 等价于 `["。"]`（空串被 `if s` 过滤） | 否 |

| C. `min_tokens` 与 stop `["。"]`，文本 `。a。`（3 token，`decode(ids[:2])="。a"`） | 发出的文本 | 停在哪 |
| --- | --- | --- |
| `min_tokens=0` | `""` | 第 1 个 token（index 0）立刻停 |
| `min_tokens=1` | `"。a"` | 第 3 个 token（index 2），**第 1 个 `。` 被永久忽略** |
| `min_tokens=2` | `"。a"` | 同上（保护 `"。a"`） |
| `min_tokens=3` | `"。a。"` | **不停**（`finished_by_stop=False`），跑满长度 |

| D. `stop_token_ids=[5]`，token 序列 `a b !`（`!` 是 stop id） | update 阶段 | finalize 之后 |
| --- | --- | --- |
| `reason="stop"` | `"ab"`（尾 token 被扣住） | `"ab"`（裁剪） |
| `reason="length"` | `"ab"` | **`"ab!"`**（保留，长度结束） |
| `reason="abort"` | `"ab"` | **`"ab!"`**（保留） |
| `reason=None`（旧调用方） | `"ab"` | `"ab"`（裁剪） |
| 尾部连续两个 stop id `[a b ! !]`，`reason="length"` | `"ab!"`（只有最后一个被扣住） | `"ab!!"` |

| E. 半个 UTF-8 字符 + stop holdback（字节级 fake，stop `["XY"]`，holdback 1） | 结果 |
| --- | --- |
| `[a, b, 中_byte1]` | `""`（`_commit` 见尾部 `\ufffd` 不推进 `_committed`） |
| `[a, b, byte1, byte2]` | `""` |
| `[a, b, byte1, byte2, byte3]`（字符完整） | `"ab"`（holdback 1 留住 `中`） |
| `finalize` | `"中"` |
| 拼起来 | `"ab中"`，无 `\ufffd`、无丢字 |

| F. 会重写前一个字符的 tokenizer（`decode(["a"," "])="a "`、`decode(["a"," ","."])="a."`） | 结果 |
| --- | --- |
| 逐步 delta | `["a", " ", "."]`，拼起来 **`"a ."`** |
| `emitted` | **`"a."`**（= `decode(整段)`） |
| delta 串接 == 全文？ | **否**（多一个空格；`_emit` 的 resync 只改内部 buffer，撤不回已发出的字符） |
| 加 stop `["."]` | delta `["a", " ", ""]`，拼起来 `"a "`，比最终文本 `"a"` 多一个空格 |

**第一条：无 stop 时契约很强——每一步的 `emitted` 都等于"到目前为止整体解码"，delta 串接就是全文。**
A 表第二行：`你好，世界` 三个 token 的每一步 `emitted` 与 `tokenizer.decode(ids[:i])` 逐位相等，
delta 依次是 `"你好"`、`"，"`、`"世界"`。这说明 Qwen3 的 tokenizer 对这三步是前缀稳定的，
`_decode_pending` 的"窗口结果必须以 context 独立解码为前缀"检查通过、没有走全量重解码。
`CONTEXT_TOKENS=4` 是这套增量解码的窗口宽度，探针把每一步都验了一遍，没有出现"少一个字/多一个字"。

**第二条：跨 token 的多字节字符是"整窗重试"，不是"记住半个字符"。**
`𠀀`（U+20000）在 Qwen3 里正好被切成 3 个 token，单 token 解码分别是 `\ufffd`、`\ufffd\ufffd`、`\ufffd`。
A 表第三行：delta 是 `["", "", "𠀀"]`——前两步一个字符都不发，第三步一次发完，
并且**任何一步都没有 `\ufffd`**。机制在 `_commit`：`if not final and text.endswith(_REPLACEMENT_CHAR): return`，
它连 `_committed` 都不推进，所以下一次 update 会从同一个位置重新解码整个待定窗口
（`_decode_pending` 的 `new_ids` 仍是全部未提交 token）。这比"把半个字符存起来"简单，代价是
最坏情况下多解一次窗口；对 4 字节字符最多重试 3 次。

**第三条：特殊 token 的"跳过"是空 delta，不是"少一个字符"。**
A 表后四行：`skip_special_tokens=True` 时 eos 那一步 delta 是空串，前后两段文本各自成 delta，
`emitted` 与 `decode(整段, skip_special_tokens=True)` 相等；`False` 时 `<|im_end|>` 原样出现在流里。
两种设置都与对应的整体解码逐位相等，说明 `decode()` 的 `skip_special_tokens` 被原样传给了 tokenizer，
detokenizer 自己没有再做过滤——这是对的（否则 `<|im_end|>` 会被双份处理）。

**第四条：stop 的 holdback 是"按最长 stop 留 n-1 个字符"，且切点落在 stop 之前。**
B 表：stop `。`（holdback 0）时最后一步直接吐出全部正文并冻结；stop `世界`（holdback 1）时
只发到 `"你好，"`；stop 不出现时正文照常流出、`finalize` 补齐尾部；stop 比全文还长
（holdback 4）时整段被压到 `finalize` 才吐出，delta 是空串。四行都没有泄漏 stop 文本。
另有一处实现细节：`_holdback = max(len(s)) - 1`，空串留在列表里不影响（`max` 取最长那个），
而 `_first_stop` 用 `if s` 把空串过滤掉——所以 `stop=["", "。"]` 与 `["。"]` 等价，不会每步都在
位置 0 匹配到空串。

**第五条：`min_tokens` 的语义是"永久丢弃保护窗口内的 stop"，不是"延后到窗口结束再停"。**
C 表是本轮最容易误读的一条。`min_tokens=0` 时第一个 `。`（index 0）就让请求立刻停在空串；
`min_tokens=1` 的保护窗口是 `decode(ids[:1])="。"`、`=2` 的是 `decode(ids[:2])="。a"`，两者都覆盖第一个 `。`，它**再也不会被考虑**
（`_floor` 从窗口长度开始 `find`），请求一直到第三个 token 的 `。`（index 2）才停，发出 `"。a"`；
`min_tokens=3` 时保护窗口覆盖了全文，两个 `。` 都在窗口内，于是**请求根本不停**
（`finished_by_stop=False`），一路跑到长度上限。docstring 只写了"窗口内的 match 不能遮蔽后面合法的
match"（这条本轮验证了：`min_tokens=1/2` 确实停在后面那个），但没有写反面——
"如果窗口内那一个是全文唯一的 stop，它就被彻底丢弃"。这个语义本身与 `min_tokens` 的定义
（前 N 个 token 不允许被停）一致，但用户很容易以为"先忍到第 N 个 token 再停"。

**第六条：`stop_token_ids` 只在 `reason == "stop"` 时裁剪，`update` 阶段先扣住尾 token 保证不泄漏。**
D 表：三种 reason 下 update 阶段发出的都是 `"ab"`（stop id 的文本 `!` 还没提交），
差别在 `finalize`：`"stop"` 裁掉、`"length"`/`"abort"` 保留、`None` 按旧行为裁掉。
`update` 里那句 `pending = token_ids[:-1] if token_ids[-1] in stop_token_ids` 是"暂扣"，
下一次 update（或 finalize）会带着完整列表重新提交，所以长度结束的合法 token 最多晚一步、不会丢。
D 表最后一行说明暂扣只作用于**最后一个** token：`[a b ! !]` 在 update 阶段已经提交了第一个 `!`
（发出 `"ab!"`），finalize 只处理末尾那个，于是长度结束时结果是 `"ab!!"`——两个 stop id 的文本
都保留，符合"长度结束 = 普通内容"的规则。

**第七条：holdback 的算术作用在"剥掉尾部 `\ufffd` 之后"的末端，所以不会把配额浪费在不发射的字符上。**
E 表：`[a, b, 半个中]` 与 `[a, b, 两个字节]` 两步都是空串（`_commit` 因尾部 `\ufffd` 不推进），
字符完整的那一步一次发出 `"ab"`——注意不是 `"ab中"`，因为 stop `XY` 的 holdback 是 1，
`_safe_prefix` 先把尾部 `\ufffd` 剥掉、再从那个末端扣 1 个字符。若按 `len(text)` 扣，
半个字符那一步就会提前放出 `"ab"` 里的 `b`，那正是源码注释里记的 bug
（"spending one holdback character on the U+FFFD that is not being emitted"）。finalize 补发 `"中"`，
整条流拼起来是 `"ab中"`，无 `\ufffd`、无丢字。

**第八条：对"会重写前一个字符"的 tokenizer，delta 拼不回全文——这是流式协议本身的缺口。**
F 表：`decode(["a"," "])="a "`、`decode(["a"," ","."])="a."` 时，逐步 delta 是 `["a", " ", "."]`，
拼起来 `"a ."`，而 `emitted` 与最终文本都是 `"a."`。`_emit` 里的 resync 分支（公共前缀 + 取差集）
只能把内部 buffer 修正到新值，**已经发给客户端的那个空格收不回来**；加 stop `["."]` 时同样多一个空格
（delta `["a", " ", ""]` 对最终 `"a"`）。真实 Qwen3 tokenizer 上本轮没有触发（A 表 plain 流逐位相等，
它用 byte-level BPE 自己处理空格，不靠 `clean_up_tokenization_spaces`），但这条分支正是为
`clean_up_tokenization_spaces=True` 的老式 tokenizer 写的——在那类 tokenizer 上，流式客户端会看到
比最终答案多一个空格的文本，而服务端 `emitted` 看起来完全正确。

**第九条：`finalize` 幂等，冻结之后 `update` 返回空串。**
E/F 之外的补充测：第一次 `finalize([a,b])` 返回 `"ab"`，第二次返回 `""`，之后 `update([a,b,.])`
也是 `""`，`emitted` 停在 `"ab"`。这对"客户端断流后又调了一次 finish"的路径是必要的，
但要注意它意味着 **finalize 之后再 append 的 token 永远不会出现**——如果上层有"先 finalize 再
补一个 token"的用法，那个 token 会被静默吃掉。

caveats:

- 只测了 `IncrementalDetokenizer` 本身，没有跑 `async_engine`/`api_server` 的流式出口，
  所以"客户端实际收到的 SSE 分片"与这里的 delta 之间的映射没有验证；
- Qwen3 tokenizer 只用了 `你好，世界`、`𠀀`、eos 三类样本；BPE 的 merge 跨窗口边界导致
  `_decode_pending` 返回 `None`（全量重解码）的分支在真实 tokenizer 上没有触发，
  只用 fake 覆盖了"重写型"这一种；
- `min_tokens` 只测了 `。a。` 这一组短文本，`min_tokens` 很大（如 2048）时的 `_floor_len`
  增量缓存没有单独测（§未覆盖：`_floor_len` 只在 `_text` 被整体重写时重置）；
- 字节级 fake 的 `decode` 用 `errors="replace"`，与真实 tokenizer 对半个字符给出的 `\ufffd`
  个数可能不同（一个 vs 两个），只影响中间态字符串，不影响"是否发出 `\ufffd`"的结论；
- release-safety 文档记录，未跑门禁、未改代码。
### 7.270 `SamplingParams` 的校验矩阵实测：float 字段收 `bool` 而 int 字段拒 `bool`、numpy 标量在同一个文件里有两套口径、空白 stop 能计入名额、`stop_token_ids` 不做词表范围检查

§7.269 走的是 detokenizer，本轮往上游一层：`sampling_params.py` 是"用户输入到引擎"之间唯一的
关口，它的 `__post_init__` 决定了哪些请求在分配 Sequence/KV 块之前就被 400 掉。本轮只构造
`SamplingParams`、读它的两个 property、调 `check_seed_overflow`，不开引擎、不跑模型；
另外用三行 torch 证明了 `bool` 温度进到采样器张量之后到底是什么。
证据在 `/data/home/lucasbai/dsh_output/121151/sampling/{sampling_probe.py,sampling_probe2.py,sampling_probe.json}`；
本轮无 perf 变量、不跑门禁、不改代码。

| A. `temperature` 与 `greedy`（`greedy = temperature <= 1e-5`） | 构造结果 | `greedy` |
| --- | --- | --- |
| `0` / `0.0` / `-0.0` / `5e-324`（denormal） | 全部接受 | `True` |
| `1e-6` / `1e-5` | 接受 | **`True`** |
| `1.0000001e-5` / `1e-4` / `1.0` / `2.0` | 接受 | `False` |
| `-0.1` | `ValueError: temperature must be >= 0` | – |
| `nan` / `inf` / `-inf` | `ValueError: temperature must be finite, got nan`（等） | – |
| `"1.0"` / `None` | `ValueError: temperature must be a finite number, got '1.0'` | – |
| `True` / `False` | **接受**，字段原样保存为 `bool` | `False` / `True` |

| B. 三个 float 字段的接受阶梯（`temperature` / `top_p` / `repetition_penalty`） | 结果 |
| --- | --- |
| `top_p` = `1e-300` / `1e-9` / `0.5` / `1.0` | 接受（下界只要求 `> 0`，没有最小概率） |
| `top_p` = `0.0` / `-0.0` / `-0.1` / `1.0000001` | `ValueError: top_p must be in (0, 1]` |
| `top_p` = `nan` / `inf` | `ValueError: top_p must be finite, got ...` |
| `top_p` = `"0.5"` / `None` | `ValueError: top_p must be a finite number, got ...` |
| `top_p` = `True` | **接受**，字段是 `True`（bool），等价于 `1.0` |
| `top_p` = `False` | `ValueError: top_p must be in (0, 1]`（`False` 就是 `0.0`） |
| `repetition_penalty` = `1e-9` | 接受（只要求 `> 0`，`1e-9` 会把历史 token 的 logit 压到接近 0） |
| `repetition_penalty` = `0.0` / `-1.0` | `ValueError: repetition_penalty must be > 0` |
| `repetition_penalty` = `True` | **接受**，字段是 `True` |
| `temperature` = `np.float64(0.5)` / `np.float32(0.5)` | 接受（没有 `isinstance(float)` 检查，`isfinite` 就够） |

| C. 整数口径：同一个文件里，`top_k`/`max_tokens`/`min_tokens`/`seed` 用 `isinstance(int)`，`stop_token_ids` 用 `numbers.Integral` | 结果 |
| --- | --- |
| `top_k=5`（int） | 接受 |
| `top_k=np.int64(5)` / `np.int32(5)` | **拒绝**：`top_k must be an integer, got 5`（消息里的 `5` 与合法的 int `5` 同字面，看不出类型） |
| `top_k=np.bool_(True)` | 拒绝：`top_k must be an integer, got True` |
| `top_k=True` / `max_tokens=True` / `min_tokens=True` | 拒绝：`... must be an integer, got True`（`_require_int` 显式排 bool） |
| `seed=np.int64(5)` | 拒绝：`seed must be a non-negative integer`（连值都不打印） |
| `stop_token_ids=[np.int64(7), np.int32(8)]` | **接受**，归一化成 `[7, 8]`（`numbers.Integral` + `int()`） |
| `stop_token_ids=np.int64(7)`（标量） | 拒绝：`got int64`（标量不是 list/tuple） |
| `stop_token_ids=np.array([1,2])` / `stop=np.array(["a","b"])` | 两个都拒绝：`got ndarray` |
| `stop_token_ids=[1.9]` / `[True]` / `["7"]` / `[None]` / `[inf]` | 拒绝，消息点名 `(float)`/`(bool)`/`(str)`/`(NoneType)` |

| D. `stop` 的过滤与名额（`_MAX_STOP_SEQUENCES=4`） | 结果 |
| --- | --- |
| `stop="END"` / `("a","b")` | 接受，统一成 list |
| `stop=""` / `["", ""]` / `[""]*5` | 接受，归一化成 `[]`（空串被 `if s` 滤掉，**不计名额**） |
| `stop=["", "a", "b", "c", "d"]`（5 个条目） | **接受**，剩 4 个 |
| `stop=" "` / `[" "]` | **接受**，`stop=[" "]`、`max_stop_len=1` |
| `stop=[" "]*4` | 接受（4 个空白串占满名额） |
| `stop=[" "]*5` | **拒绝**：`stop must contain at most 4 sequences, got 5` |
| `stop=["a","b","c","d","e"]` | 拒绝，同上 |
| `stop=["a","a"]` | 接受，`max_stop_len=1`（重复项不做去重） |
| `stop=[1]` / `[None]` / `[b"a"]` / `[["a"]]` | 拒绝：`stop entries must be strings, got int`（等） |
| `stop=3` / `{"a":1}` / `{"a"}` / 生成器 | 拒绝：`stop must be a string or a list of strings, got int`（等） |
| `max_stop_len`（`["ab","cdef","",""]`） | `4`，且 `stop` 已滤成 `["ab","cdef"]`；默认 `0` |

| E. 校验顺序（一条请求踩多个错时只报最先执行的那个） | 报出的错 |
| --- | --- |
| `temperature=nan, top_p=0.0` | `temperature must be finite`（finite 三项最先） |
| `min_tokens=True, max_tokens=0`（`min_tokens` 同时越界） | `min_tokens must be an integer`（**类型先于范围**） |
| `top_p=0.0, top_k=-2` | `top_p must be in (0, 1]`（范围先于 `top_k < -1`） |
| `seed=1.5, max_tokens=0` | `seed must be a non-negative integer` |
| `stop=["a","b","c","d",1]`（越界 + 类型错） | `stop entries must be strings, got int`（**类型先于名额**） |
| `stop_token_ids=[True]*129`（越界 + 类型错） | `stop_token_ids entries must be integers, got True (bool)` |
| `stop=["a","b","c","d","e"], stop_token_ids=[None]` | 报 `stop_token_ids`（`stop` 的名额检查排在最后） |

| F. `bool` 进到采样器之后（`temperature=True`） | 结果 |
| --- | --- |
| `SamplingParams(temperature=True).temperature` | `True`，`type` 是 `bool` |
| `.greedy` | `False`（`True <= 1e-5` 为假） |
| `model_runner.prepare_sample` 的 `torch.float32` 转换 | `[1.0]` |
| 采样器的 `temperatures <= 1e-5` 掩码 | `False` → 走 `logits / 1.0` 的随机采样路径 |
| `top_k=True` / `max_tokens=True` | 拒绝（与 `temperature=True` 相反） |

| G. `stop_token_ids` 与词表范围（`_MAX_STOP_TOKEN_IDS=128`） | 结果 |
| --- | --- |
| `[-5]` / `[10**12]` | **接受**（不做 `0 <= id < vocab_size` 检查） |
| `[7, 7]` | 接受（不去重） |
| `list(range(128))` / `list(range(129))` | 接受 / 拒绝 `must contain at most 128 ids, got 129` |
| `1.9` / `True` / `"7"` / `None` / `inf` | 拒绝（见 C 表） |
| `7`（标量）/ `{"a":1}` | 拒绝：`stop_token_ids must be a list of integers, got int` |

| H. `seed` 与 `check_seed_overflow` | 结果 |
| --- | --- |
| `seed=None` / `0` / `2**63-1` | 接受 |
| `seed=2**63` / `-1` | `ValueError: seed must be in [0, 9223372036854775807]` |
| `seed=5.0` / `True` / `"5"` / `np.int64(5)` | `ValueError: seed must be a non-negative integer` |
| `check_seed_overflow(None, 2)` / `(MAX, 1)` / `(MAX-1, 2)` | 通过（返回 `None`） |
| `check_seed_overflow(MAX, 2)` | `ValueError: seed + n - 1 must be <= 9223372036854775807` |
| `check_seed_overflow(MAX, 0)` / `(MAX, -3)` | **通过**（`n <= 1` 直接 return） |

| I. 其余字段 | 结果 |
| --- | --- |
| 默认值 | `temperature=1.0, max_tokens=64, min_tokens=0, top_k=-1, top_p=1.0, repetition_penalty=1.0, seed=None, ignore_eos=False, stop=[], stop_token_ids=[], skip_special_tokens=True` |
| `top_k=0` | 归一化成 `-1`（`top_k=-1` 原样保留，两者初始化后不可区分） |
| `min_tokens=64, max_tokens=64`（默认 max） | 接受；`min_tokens=65` → `min_tokens must be in [0, max_tokens]` |
| `max_tokens=2**63` / `2**62` | **接受**（没有上界） |
| `ignore_eos="false"` / `skip_special_tokens="no"` | **接受**，字段原样是 `str`（`ignore_eos=0`、`=None` 也接受） |
| `SamplingParams(bogus=1)` | `TypeError: ... unexpected keyword argument 'bogus'`（slots + dataclass 生成签名） |
| `setattr(p, "brand_new_field", 1)` | `AttributeError`（`@dataclass(slots=True)`，没有 `__dict__`） |

**第一条：greedy 的判据是 `<= 1e-5`，所以 `temperature=1e-5` 是贪心、`1.0000001e-5` 不是；而 `bool` 走的是另一条路。**
A 表第一、二行：`1e-5` 落在 `greedy=True` 一侧，`1e-4` 落在另一侧，边界是闭区间。这个阈值同时出现在
两处——`SamplingParams.greedy`（`sampling_params.py:214`）和采样器的张量比较
（`layers/sampler.py:144`）——本轮用 F 表确认两边一致：`temperature=True` 在 Python 侧
`greedy=False`，转成 `torch.float32` 是 `1.0`，采样器掩码也是 `False`。所以没有任何"两个判据打架"
的窗口；真正值得注意的是别处：`bool` 被当成 `float` 收下了，而 `repr` 会打印
`SamplingParams(temperature=True, ...)`，读起来像"打开温度"这个开关，实际含义是
**"T=1.0 的随机采样，不是贪心"**。用户如果以为 `temperature=True` 等于"用温度采样"没问题，
但如果以为它等于"关掉随机性"，结果正好相反——贪心那一侧是 `False`（`False == 0`）。

**第二条：float 字段收 `bool`、int 字段拒 `bool`，同一个构造函数里两套标准。**
F 表最后一行与 C 表对照：`temperature=True`、`top_p=True`、`repetition_penalty=True` 全部接受，
字段里存的就是 `True`；而 `top_k=True`、`max_tokens=True`、`min_tokens=True` 全部拒绝，
`seed=True` 也拒绝。机制是 `_require_finite` 只做 `math.isfinite`（`isfinite(True)` 为真），
`_require_int` 才显式排 bool（源码注释写明了"`bool` is an `int` subclass, so it is rejected
explicitly"）。这一条本身不会产生错误输出——`torch.float32` 把 `True` 变成 `1.0`，语义上就是
`temperature=1.0`、`top_p=1.0`、`repetition_penalty=1.0`——但两个后果是真的：字段类型不再可信
（`isinstance(p.temperature, float)` 为假），以及 `top_p=True` / `top_p=False` 一个收一个拒，
`False` 报的错是 `top_p must be in (0, 1]`，看不出"你传了个布尔值"。

**第三条：整数有三套写法、三种结果，其中 numpy 标量被拒时报的错自相矛盾。**
C 表把 `top_k` 的同一份输入按三种拼法排了一遍：`top_k=5` 接受；`top_k=np.int64(5)` 拒绝，
消息是 `top_k must be an integer, got 5`——**消息里那个 `5` 与合法输入的字面一模一样**，
用户拿着 400 的正文无法知道"这个 5 为什么不是整数"。`stop_token_ids` 则相反，
它走 `numbers.Integral`（源码注释解释了为什么：`int()` 会把 `1.9`/`True`/`"7"` 静默改写，
所以先验证再 `int()` 归一化），于是 `[np.int64(7)]` 被接受、被转成 `[7]`。也就是说
"numpy 整数能不能用"取决于你填哪个字段：`stop_token_ids` 可以，`top_k`/`max_tokens`/`min_tokens`/`seed`
不可以。第三个缺口是 `np.ndarray`：`stop=np.array(["a"])` 与 `stop_token_ids=np.array([1,2])`
都被拒（`got ndarray`），而这类数组在 numpy 风格的调用方里很常见——它至少报了类型名，比 C 表第二行强。
另外 `np.bool_(True)` 与 `True` 报错文本相同（都是 `got True`），也分不出类型。

**第四条：`stop` 的"空串过滤"只对真空串生效，空白串既保留又占名额。**
D 表：`stop=[""]*5` 归一化成 `[]`（免费通过），但 `stop=[" "]*5` 报
`stop must contain at most 4 sequences, got 5`。源码注释说 "Bounded *after* the filter above:
an all-blank list must still be free, otherwise a request that stops on nothing would pay a 400"，
这里 "all-blank" 实际只指空串；`" "` 是 truthy，`if s` 留住了它，于是它既是一个**活的 stop**
（`max_stop_len=1`，detokenizer 的 holdback 为 0，输出里第一个空格就终止），又计入 4 个名额。
同一张表还说明重复项不去重（`["a","a"]` 合法，`max_stop_len=1`），所以"4 个名额"买不到 4 个
不同的终止串，可以被同一个串占满。好的一面是类型错误排在名额之前（E 表第五、六行），
所以 `["a","b","c","d",1]` 报的是"条目必须是字符串"而不是"超过 4 个"——这条顺序是对的，
先报能一次改对的错。

**第五条：`stop_token_ids` 不做词表范围检查，越界 id 静默无效，兜底在 `prepare_bans` 而不是校验层。**
G 表：`[-5]` 与 `[10**12]` 都能构造成功。往下游看，`engine/model_runner.py:639` 的
`banned = {token_id for token_id in banned if 0 <= token_id < vocab_size}` 会把它们过滤掉，
注释写的是"A -1 eos sentinel or an out-of-range stop id would silently ban the wrong row entries
under negative indexing, so filter, never clamp"——所以负 id 不会靠 Python 的负索引误伤词表尾部
（那会真的 ban 掉别的 token）。`Scheduler._finish_reason`（`scheduler.py:181`）用
`token_id in params.stop_token_ids` 直接比较，没有过滤，但被比较的 token 永远在
`[0, vocab_size)` 里，所以也安全。净效果是"越界 id 不会造成错误行为，只会静默地永不起作用"：
用户写错一个 id，没有 400、没有日志、生成也不会停。这一层选择"不校验范围"是有理由的
（`SamplingParams` 不认识 tokenizer 的 vocab_size），但代价要记在文档里。

**第六条：`min_tokens` 的上界只跟 `max_tokens` 比，不跟实际长度上限比，于是存在"合法但不可满足"的组合。**
I 表：`max_tokens` 完全没有上界（`2**63` 收），`min_tokens` 只被约束在 `[0, max_tokens]` 里。
但调度器真正的长度上限是 `min(params.max_tokens, max_model_len - num_prompt_tokens)`
（`scheduler.py:176`），而 ban 窗口的判据是 `num_completion_tokens + 1 < min_tokens`
（`model_runner.py:632`）。所以 `min_tokens=10**6, max_tokens=10**6` 是合法参数，实际却会
在 prompt 之外的 `max_model_len - prompt` 步就因 `length` 结束，而整个生成过程都落在 ban 窗口内——
eos 与 stop id 被全程禁止，请求只能跑到长度上限。这不是崩溃（`length` 分支先判），
但"前 10^6 个 token 不许停"这条约束在 2048 上下文里永远无法满足，schema 层没有任何提示。
这一条是读代码得出的（`scheduler.py:176`、`model_runner.py:632`、`sampling_params.py:146`），
本轮没有起引擎验证生成的终止原因。

**第七条：`check_seed_overflow` 是单边的，`n <= 1` 直接放行；HTTP 侧的 `n` 约束兜住了负数，直接调用方没有。**
H 表最后两行：`(MAX_SEED, 0)` 与 `(MAX_SEED, -3)` 都通过，因为函数开头是
`if seed is None or n <= 1: return`。`n <= 0` 没有候选，不溢出是对的；但函数也没有拒绝 `n <= 0`
本身——它只负责"最后一个候选的 seed 不溢出 int64"，`n` 的合法性在别处。
`server/protocol.py:22` 里 `n: int = Field(default=1, ge=1, le=8)` 把负数挡在 HTTP 之外，
所以线上不可达；直接 `import` 调 `SamplingParams` 的 Python 调用方（以及测试）可以传 0 或负数
并静默通过。`seed` 的上界检查本身是闭区间（`2**63-1` 收，`2**63` 拒），`(MAX-1, 2)` 通过、
`(MAX, 2)` 拒绝，边界正确。

**第八条：两个 bool 标志位完全不过校验，字符串会原样存下来并按真值参与判断。**
I 表：`ignore_eos="false"` 与 `skip_special_tokens="no"` 都被接受，字段里存的就是
`"false"`/`"no"`（`ignore_eos=0`、`ignore_eos=None` 同样接受）。消费点全是真值判断：
`scheduler.py:183` 的 `if not params.ignore_eos and token_id == self.eos`、
`model_runner.py:635` 的 `if not params.ignore_eos`、`detokenizer.py:72` 的
`tokenizer.decode(..., skip_special_tokens=self.skip_special_tokens)`。于是
`ignore_eos="false"` 是 truthy——eos **不再**终止生成，语义与字面意思相反；这是 JSON 里
`"false"` 字符串的经典坑。HTTP 侧因为 pydantic 会把 `"false"` 强制成 `False`（`protocol.py:26-27`
声明为 `bool`）所以线上不受影响，但 `SamplingParams` 是公开的 Python 入口，
`test_*` 与 CLI 都是直接构造它。这台机器上 `server/cli.py:115` 的 `ignore_eos=args.ignore_eos`
来自 argparse，是真正的 bool，所以当前唯一能踩到的是"直接把 `SamplingParams` 当 API 用"的代码。

**第九条：`top_k=0` 被归一化成 `-1`，而 greedy 下 `top_p`/`top_k` 虽然被采样器覆盖仍要过严格校验。**
I 表第二行：`top_k=0` → `-1`，`top_k=-1` 原样保留，初始化之后两者不可区分（源码注释说明这是
vLLM 兼容：`0` 与 `-1` 都表示"关闭"）。另一处是校验与使用不一致：`model_runner.py:577-578`
对 greedy 行显式下发 `top_k=-1`、`top_p=1.0`（`p.top_k if not p.greedy else -1`），
也就是说贪心时这两个字段根本不会被采样器读；但 `SamplingParams` 仍然拒绝
`temperature=0.0, top_p=0.0` 与 `temperature=0.0, top_k=2**31`。类 docstring 写的是
"`temperature == 0` means greedy decoding (`top_k`/`top_p` are ignored)"，
"ignored" 只发生在采样器里，schema 层是"ignored but still validated"——对"我已经设了
`temperature=0`，`top_p` 随便填个 0 表示不管"的调用方，这个 400 是意外的。反过来也说明
限制是保守的：`top_k` 的上界（`<= 2**31-1`，因为每行 top-k 掩码是 int32）在贪心行上永远用不到。

caveats:

- 只构造了 `SamplingParams` 并读 property，没有起引擎/调度器，所以"某个参数在生成时到底怎么被消费"
  只在第八条、第九条、第六条里按代码行号引用，没有实测端到端行为；
- 第六条（`min_tokens` 不可满足）与第五条（越界 stop id 静默无效）是读代码得出的结论，
  没有构造真实请求验证"eos 被全程 ban、最后以 length 结束"与"越界 id 从不匹配"；
- numpy 的版本决定了 `repr(np.int64(5))` 是 `5` 还是 `np.int64(5)`；本机是 numpy 1.x 风格，
  所以在 2.x 上 C 表第二行的报错文本会变成 `got np.int64(5)`，结论"看不出类型"会减弱，
  但"拒绝 numpy 标量"这一行为不变；
- 没有测 `AsyncEngine`/`LLM` 层对 `SamplingParams` 的二次加工（例如 `n > 1` 时候选参数的
  `replace`），`check_seed_overflow` 的真实调用点只看了 `api_server.py:174`；
- 没有验证 `top_k`/`top_p` 的"关闭"语义在非 greedy 行上与采样器 `_apply_top_k`/nucleus 的
  具体交互（§未覆盖：`layers/sampler.py` 的 top-k/top-p 分支已在更早的章节里按 kernel 行为记过，
  本轮不重复）；
- release-safety 文档记录，未跑门禁、未改代码。
### 7.271 `Sequence` 的三层契约实测：构造只挡 `Integral`、块几何是构造时快照、pickle 只搬"调度器可见状态"，而 `block()` 唯一的边界保护是裸 `assert`

§7.270 走的是 `SamplingParams`（用户输入到引擎的关口），本轮再往下一层：`Sequence` 是真正携带
"prompt + 已生成 token + 块表"的对象，`add_request` 里构造一次，之后被调度器改长度、被
`ModelRunner` 读块前缀、被杀掉时按块归还。本轮只做四件事——构造、读 property、pickle 往返、
`copy.copy`——不开引擎、不跑模型、不碰 KV 池。
证据在 `/data/home/lucasbai/dsh_output/125731/sequence/{sequence_probe.py,sequence_probe2.py,sequence_probe.json,sequence_probe2.json}`；
本轮无 perf 变量、不跑门禁、不改代码。

| A. 构造的输入矩阵（`Sequence.__init__`） | 构造结果 | 之后 `append_token(9)` |
| --- | --- | --- |
| `[1,2,3]` | 接受，`token_ids` 是 `list` | 正常，`num_tokens 3→4` |
| `(1,2,3)`（tuple） | **接受**，`token_ids` 仍是 `tuple` | `AttributeError: 'tuple' object has no attribute 'append'` |
| `b"\x01\x02\x03"`（bytes） | **接受**，`token_ids` 是 `bytes` | `AttributeError: 'bytes' object has no attribute 'append'` |
| `range(1,4)` | **接受**，`token_ids` 是 `range` | `AttributeError: 'range' object has no attribute 'append'` |
| 生成器 `(i for i in (1,2,3))` | **拒绝**：`TypeError: cannot pickle 'generator' object`（来自 `copy()`） | – |
| `np.array([1,2,3])` | **拒绝**：`ValueError: The truth value of an array with more than one element is ambiguous`（来自 `if not token_ids`） | – |
| `{1: "a"}` | **拒绝**：`KeyError: -1`（过了真值与循环，倒在 `token_ids[-1]`） | – |
| `[]` | **拒绝**：`ValueError: prompt must contain at least one token` | – |
| `[1.0, 2.0]` / `[np.float64(5.0)]` | 拒绝：`prompt token id 1.0 (float) is not an integer` / `... (float64) ...` | – |
| `["1","2"]` / `[None]` / `[nan]` | 拒绝，消息点名 `(str)` / `(NoneType)` / `(float)` | – |
| `[True, False]`（bool） | **接受**，`token_ids` 是 `[True, False]`，`last_token` 是 `False` | 正常，`num_tokens 2→3` |
| `[np.int64(5), np.int32(6)]` | **接受**，条目原样保留（`repr` 打印 `[5, 6]`） | 正常 |
| `[-5, 7]` / `[10**12]` | **接受**（无词表范围检查） | 正常 |

| B. 块几何：`num_blocks = ceil(n / block_size)`，恰好在整块边界上不多开一块 | 结果 |
| --- | --- |
| `bs=4`，n=1/3/4/5/8/9 | `1/1/1/2/2/3` 块；n=4 与 n=8 的 `last_block_num_tokens` 是 `4`，n=5、n=9 是 `1` |
| `bs=32`，n=31/32/33/64/65 | `1/1/2/2/3` 块；n=32 的块 0 长 32、`last_block_num_tokens=32` |
| `bs=256`，n=255/256/257/512/513 | `1/1/2/2/3` 块（与 bs=32 同构，只有边界值在挪） |
| `block(0)` / `block(num_blocks-1)` | 首块满长、尾块 `last_block_num_tokens` 长 |
| `block(-1)` / `block(num_blocks)` | `AssertionError`（**无消息**）；`python -O` 下两者都返回 `[]`，不抛 |
| `set_block_size(64)` 造 seq → `set_block_size(16)` 再造 | 老对象 `block_size=64`、`num_blocks=2`、`block(0)` 长 64；新对象 `16/7/16`（构造时快照生效） |

| C. `set_block_size` 不做任何校验，坏值要等到读 property 才炸 | 结果 |
| --- | --- |
| `set_block_size(0)` | 构造**成功**；随后 `num_blocks`/`last_block_num_tokens`/`block(0)` 全部 `ZeroDivisionError` |
| `set_block_size(-1)` | `num_blocks=-1`、`last_block_num_tokens=1`、`block(0)` → `AssertionError` |
| `set_block_size(32.0)` | `num_blocks=1.0`（**float**）、`last_block_num_tokens=3.0`、`block(0)` → `TypeError: slice indices must be integers` |
| `set_block_size("32")` / `set_block_size(None)` | `TypeError: unsupported operand type(s) for +: 'int' and 'str'` / `... 'NoneType'` |

| D. `token_ids` 是活列表、`num_tokens` 是独立计数器，两者可以脱钩 | 结果 |
| --- | --- |
| `seq.token_ids += [77, 78]`（3 token 的 seq） | `num_tokens=3`、`len(token_ids)=5`、`len(seq)=3`、`num_completion_tokens=0`、`completion_token_ids=[77,78]` |
| 之后再 `append_token(4)` | `num_tokens=4`、`len(token_ids)=6`（`block(0)` 会切出 6 个） |
| `seq[3] = 42`（赋值） | `AttributeError: 'Sequence' object has no attribute '__setitem__'`（只有 `__getitem__`） |
| `block(0)` 返回的列表 `.append(99)` | 无副作用（切片是副本）；`seq[0:3]` 也是副本 |
| `prompt_token_ids.append(99)` | 无副作用（`num_prompt_tokens` 仍是 3） |

| E. pickle 与浅拷贝都只保留"被传输的那部分状态" | 结果 |
| --- | --- |
| prefill 态（`[21,22,23]` + 1 个生成 token）往返 | `is_prefill=True`、`token_ids=[21,22,23,24]`、`block0` 同长、`num_completion_tokens=1` |
| decode 态（`[11,12,13,14]` + `15`，`is_prefill=False`）往返 | `num_tokens=5`、`num_prompt_tokens=4`、`num_cached_tokens=3`、`block_table` 原样，但 `token_ids=[]`、`last_token=15` |
| 同上，读派生量 | `prompt_token_ids=[]`、`completion_token_ids=[]`、`num_blocks=1`、`block(0)=[]`、`block(last)=[]` |
| 同上，再 `append_token(16)` | `token_ids=[16]`（新 token 变成下标 0）、`num_tokens=6`、`completion_token_ids` 仍 `[]` |
| `copy.copy(seq)` / `deepcopy(seq)` | 走同一对 `__getstate__`/`__setstate__`：副本缺 `seq_id`、`status`、`sampling_params`、`finish_reason`，`sh.is_finished` → `AttributeError: no attribute 'status'`；浅拷贝共享 `token_ids`，深拷贝不共享 |
| 老 6 元组 payload（decode 形状）`__setstate__` | `is_prefill=False`、`token_ids=[]`、`last_token=42`、`block_size` 取当前类值 |
| 老 6 元组 payload（prefill 形状） | `is_prefill=True`、`token_ids` 原样、`block_size` 取当前类值（`128`） |

| F. 其余计数器与默认值 | 结果 |
| --- | --- |
| 初始 `status` / `num_cached_tokens` / `num_scheduled_tokens` / `finish_reason` / `block_table` | `WAITING` / `0` / `0` / `None` / `[]` |
| `seq_id` 连造三个 | `10, 11, 12`（类级 `count()`，单调、不回收） |
| 不传 `sampling_params` | 每个对象拿到**各自的** `SamplingParams()`（改 `a.max_tokens=7` 后 `b.max_tokens=64`） |
| `Sequence([1,2,3]).block_size` | `256`（类默认值，构造时复制到实例） |

**第一条：容器的类型从未被检查，`copy()` 原样保留了参数的容器类型，于是错误被推迟到第一个 decode step。**
A 表前三行：`tuple`、`bytes`、`range` 全部构造成功。机制在 `sequence.py:50`
`self.token_ids: list[int] = copy(token_ids)`——`copy()` 只做浅拷贝，不改变类型；随后的
`num_tokens = len(self.token_ids)`、`last_token = token_ids[-1]` 对三者都成立，所以构造函数
一声不响地通过。伤害发生在 `append_token`（`sequence.py:107-110`）：`self.token_ids.append(...)`
在 tuple/bytes/range 上不存在，`AttributeError` 从**预填充之后的第一步 decode** 抛出来，
此时调度器已经给这个 seq 分了块、`num_cached_tokens` 也已经推进过。同表后两行是另外两种
"容器不对"的形态：生成器倒在 `copy()`（`TypeError: cannot pickle 'generator' object`，报错完全
不提"prompt"），`np.ndarray` 倒在 `if not token_ids`（多元素数组的真值不明确）。
`dict` 更隐蔽：它真值为真、循环遍历键（`1` 是 `Integral` 所以通过校验），最后倒在
`token_ids[-1]` → `KeyError: -1`。也就是说 `__init__` 的校验只管"每个元素是不是整数"，
不管"这个可迭代物能不能追加"——而后者是它后面十几次调用的前提。

**第二条：`bool` 和 numpy 整数都能当 token id，负数和 `10**12` 也能过，词表区间是在上一层挡的。**
A 表后三行：`[True, False]` 构造成功且 `append_token` 正常（`True` 就是 `1`、`False` 就是 `0`，
`F.embedding` 会把它们当成合法的第 1/第 0 行）；`[np.int64(5), np.int32(6)]` 成功且条目**原样**
保留为 numpy 标量（`repr` 打印 `[5, 6]`，与 int 同字面）；`[-5]`、`[10**12]` 也成功。
`__init__` 用 `numbers.Integral`（`sequence.py:42`）而不是 `isinstance(x, int)`，所以 bool 与
numpy 整数按设计被接受；`0 <= id < vocab_size` 这条区间**不在这里**，它在
`engine/llm_engine.py:93-104`：`low, high = min(prompt), max(prompt)`，`low < 0 or high >= vocab_size`
就抛 `prompt token id ... is outside the model vocabulary`。分层本身是对的（`Sequence` 不认识
tokenizer），但它意味着**绕过 `add_request` 直接 `Sequence(...)` 的调用方（测试、未来的 worker
反序列化、脚本）拿到的对象可以带着 `-5` 或 `10**12` 一直走到 embedding**——注释里提到的正是这条
路径的历史：range guard 不在时，一个坏 id 会在 `prepare_prefill` 里抛，而回滚只包住
`add_request` 循环，于是这个 seq 被永久搁浅、还每次 `generate()` 泄漏一个块。

**第三条：块几何是纯 `ceil`、整块边界不多开，而且 `block_size` 的"构造时快照"确实生效。**
B 表把 `bs=4/32/256` 三档在同一组相对位置（`bs-1`、`bs`、`bs+1`、`2bs`、`2bs+1`）上排开，
形状完全一致：`n == k*bs` 时正好 `k` 块且尾块满长，`n == k*bs+1` 时才多开一块。
`num_blocks = (num_tokens + block_size - 1) // block_size`（`sequence.py:96`）没有
`max(1, ...)`，因为 `num_tokens >= 1` 由构造保证。最后一行是上一次修复的回归验证：
`set_block_size(64)` 造的对象在类值被改成 `16` 之后仍然按 64 切（`num_blocks=2`、首块长 64），
新对象按 16 切——这说明 `self.block_size = Sequence.block_size`（`sequence.py:61`）的实例捕获
没有被绕过。这一条是"当前行为正确"的记录，不是缺陷。

**第四条：`block()` 唯一的边界保护是裸 `assert`，`-O` 下越界会返回空列表而不抛。**
B 表倒数第二行：`block(-1)` 与 `block(num_blocks)` 在正常解释器里抛 `AssertionError`，
**消息是空的**（`assert 0 <= i < self.num_blocks`，`sequence.py:104`，没有断言消息）。
probe2 用子进程跑了同一段代码加 `-O`：两个越界调用都返回 `[]`，程序继续。
危害不是"越界读内存"（Python 切片自己会截断），而是**空列表是一个合法的哈希输入**：
`block(i)` 的返回值正是前缀缓存 `compute_hash` 的输入，`[]` 与任何"空块"同哈希，
于是一条被错误索引的请求会命中一个本不属于它的前缀、复用错误的 KV。当前 `run_gate`/`pytest`
都跑非优化解释器，所以这是**潜在**缺陷而非线上缺陷；但它是最便宜能修的一处
（换成显式 `raise IndexError` 即可），本轮按"只记录不改代码"处理。

**第五条：`set_block_size` 零校验，最坏的两个值（`0` 和 `-1`）都能让构造成功、让之后每次读块属性崩。**
C 表：`set_block_size(0)` 之后 `Sequence([1,2,3])` **构造成功**（构造函数只碰 `Sequence.block_size`
并赋给实例，不做除法），但任何 `num_blocks`/`last_block_num_tokens`/`block(i)` 都是
`ZeroDivisionError`；`-1` 更糟，`num_blocks` 返回 `-1`（一个"负数块数"），
`last_block_num_tokens` 返回 `1`，`block(0)` 才被 assert 拦住。
`32.0` 让 `num_blocks` 返回 `1.0`（float），`block(0)` 才报 `slice indices must be integers`；
`"32"`/`None` 在 `+` 上就 `TypeError`。这个 setter 是 public classmethod
（`sequence.py:70`），调用点是 `model_runner.py:74` 与 `llm_engine.py:38`，两处传的都是
`config.kvcache_block_size`（经 `config` 校验过），所以线上不可达；但"块大小"是这套引擎里
最像常量的参数，一个 `set_block_size(0)` 的笔误在构造阶段完全静默，直到第一个请求进来才炸，
而且炸点（`num_blocks`）与写入点（`set_block_size`）相隔很远。

**第六条：`token_ids` 是活列表、`num_tokens` 是独立计数器，二者可以脱钩；没有任何 setter 帮它们对齐。**
D 表第一行：3 个 token 的 seq 上直接 `token_ids += [77, 78]` 之后，`num_tokens` 还是 `3`、
`len(token_ids)` 是 `5`、`len(seq)` 是 `3`（`__len__` 返回 `num_tokens`，`sequence.py:73-74`），
`num_completion_tokens` 还是 `0`，但 `completion_token_ids`（按 `num_prompt_tokens` 切片）已经
吐出 `[77,78]`——同一个对象上的两个"完成 token 数"给出不同答案。`__getitem__` 存在但
**没有 `__setitem__`**（D 表第三行 `AttributeError`），所以唯一能改内容的路径就是 `token_ids` 本身，
而它绕过了计数器。反过来，`block(i)`/`prompt_token_ids`/`[0:3]` 都是切片副本（D 表第四、五行），
改副本不影响对象——这让"读到的块"和"实际的块"不会静默分叉，是好的那一半。
现实里的写者只有 `append_token`（同时加两个计数器）与调度器的 `postprocess`，所以本条是
"接口没有护栏"，不是"现在就有 bug"；它的价值在于说明为什么测试里手搓 `seq.token_ids` 之后
必须同步 `num_tokens`。

**第七条：pickle 只搬"调度器可见状态"，decode 形状的 payload 反序列化后 `block()` 与
`prompt_token_ids` 全是空的，而 `copy.copy` 会静默产出一个缺 `status`/`seq_id` 的对象。**
E 表第二、三行：decode 态往返后 `num_tokens=5`、`num_prompt_tokens=4`、`num_cached_tokens=3`、
`block_table` 都在，但 `token_ids=[]`（`__getstate__` 在 decode 态只传 `last_token`，
`sequence.py:115`），于是 `prompt_token_ids`、`completion_token_ids`、`block(0)`、`block(last)`
**全部是 `[]`**，而 `num_blocks` 仍然报 `1`、"看起来正常"。第四行更清楚：
`append_token(16)` 之后新 token 落在下标 0，`completion_token_ids` 仍是 `[]`（切片起点 4 > 长度 1）。
文档里写明这套表示是给 TP worker 的（`sequence.py:112-113` 的注释），而 worker 侧
`model_runner.py` 的 `run()` 只在**驱动进程**里读 `seq.sampling_params`（`:575`、`:608`、`:631`），
shm 上走的是 `pickle.dumps([method_name, *args])`（`:179`），args 是张量不是 `Sequence`——
所以今天没有 `Sequence` 真的过这道 pickle，缺陷是潜伏的：任何未来"把 seq 发给 worker"的改动
都会拿到一个 `sampling_params` 缺失（`prepare_sample` 立刻 `AttributeError`）、token 内容为空的
对象。`copy.copy`/`deepcopy` 走同一对函数（E 表第五行），所以进程内浅拷贝也会丢掉
`seq_id`/`status`/`sampling_params`/`finish_reason`（`is_finished` 直接崩）——这比 pickle 更危险，
因为 `copy` 通常被当作"无损复制"。好消息是老 6 元组 payload 仍能正确反序列化
（E 表最后两行，`is_prefill` 按 `last_state` 是否 list 推断），向后兼容没断。

**第八条：`seq_id` 来自类级计数器、`status` 从 `WAITING` 开始、`sampling_params` 逐对象新建，
三处默认值都没有共享可变状态。**
F 表：连造三个对象拿到 `10, 11, 12`（`count()` 单调、不复用，`abort` 之后 id 也不会回收，
所以"id 唯一"这条调度器依赖的假设成立）；不传 `sampling_params` 时每个对象拿到各自的实例
（改 `a.max_tokens=7` 不影响 `b`），这否掉了"默认参数共享"这个经典坑。唯一可议的是写法
`sampling_params or SamplingParams()`（`sequence.py:47` 与 `llm_engine.py:105`）：
它对**假值**参数会换成默认值。`SamplingParams` 是 `@dataclass(slots=True)`、没有 `__bool__`/`__len__`，
所以任何实例都是真值，今天不可达；但如果哪天有人传一个空 `dict` 或自定义的假值 params 包装，
它会被静默换成默认参数而不是报错。

caveats:

- 只构造了 `Sequence`、读 property、做 pickle/`copy`，**没有起引擎**，所以"第一个 decode step
  才炸"（第一条）与"坏 id 走到 embedding 才炸"（第二条）是按代码路径推断的，没有实测端到端；
- `block()` 在 `python -O` 下返回 `[]` 是用子进程跑 `python -O -c ...` 得到的直接证据，
  但"空列表导致前缀缓存错误命中"是推论（`compute_hash` 的输入取自 `block(i)`，本轮没有跑
  前缀缓存去验证碰撞）；
- 第一、二条的危害都以"绕过 `add_request`"为前提；`LLM`/`AsyncEngine`/HTTP 三条正常入口都会
  先过 `llm_engine.py:93-104` 的区间检查与 `len(prompt) >= max_model_len` 检查，所以线上
  不可达，记录的是 `Sequence` 自身的契约边界；
- `set_block_size` 的坏值矩阵（第五条）只覆盖了 `0`/`-1`/`32.0`/`"32"`/`None`，
  没有测更大的负数或 bool（`True` 等于块大小 1，按 F 表逻辑应当"可用但语义荒谬"）；
- decode 形状 pickle 的"token 内容为空"是否会影响 `plan_kv_mirror`（`model_runner.py:396-433`
  里用 `len(seq)`/`seq.seq_id`）没有实测，本轮只记录了属性层面的缺失；
- release-safety 文档记录，未跑门禁、未改代码；本轮无 perf 变量，`perf_index` 不适用。
### 7.272 模块级 `Context` 的生命周期实测：`set_context` 是换对象不是改对象、张量只存引用不拷贝、`reset_context()` 不在 `finally` 里、两个线程 400/800 次跨读

§7.271 走到了 `Sequence` 的序列化边界，本轮补上它旁边那颗"每步发布一次"的全局：
`mini_vllm/utils/context.py` 的 `_CONTEXT`。注意力层与 lm head 都不接收元数据参数
（`attention.py:387`、`embed_head.py:65` 各自 `get_context()`），所以一个 step 的批布局
（`cu_seqlens_q`/`slot_mapping`/`context_lens`/`block_tables`/mirror 索引）只能靠这颗全局传递。
本轮只做 `set_context`/`get_context`/`reset_context` 与多线程/异常路径的构造实验，不开引擎、
不跑模型、不碰 CUDA。
证据在 `/data/home/lucasbai/dsh_output/132216/context/context_probe.py` 与同目录的 `context_probe.json`；
本轮无 perf 变量、不跑门禁、不改代码。

| A. 生命周期：`reset_context()` 建默认值，`set_context()` 换一个新对象 | 结果 |
| --- | --- |
| reset 之后 | `is_prefill=False`、`max_seqlen_q/k=0`、六个张量字段全 `None`、`decode_memo=None` |
| `get_context() is get_context()` | `True`（同一对象，直到有人 set/reset） |
| `before = get_context(); set_context(...); after = get_context()` | `before is after` 为 **`False`**（换对象），`before` 仍是默认值 |
| 新对象 | `is_prefill=True`、`cu_seqlens_q=[0,2]`、`slot_mapping=[3,4]`、未传的字段仍 `None`（不会继承上一步） |
| 再 `set_context(False, slot_mapping=[1])` | 上一步的 `cu_seqlens_q`/`max_seqlen_*` 全部消失（重建，不残留） |

| B. 张量字段只存引用，不拷贝 | 结果 |
| --- | --- |
| `set_context(False, slot_mapping=slot)` 后 `slot.fill_(99)` | `get_context().slot_mapping` 变成 `[99, 99]` |
| 同上，`lens.add_(7)` | `context.context_lens` 变成 `[12]` |
| `get_context().slot_mapping is slot` | `True` |
| 下一次 `set_context` 之后 | 旧张量不再被引用（只在新对象里存在） |

| C. `set_context` 不校验任何字段 | 结果 |
| --- | --- |
| `set_context("yes")` | 接受，`is_prefill="yes"`（字符串，真值为真 → 走 prefill 分支） |
| `set_context(1, max_seqlen_q=-7, max_seqlen_k=10**6)` | 接受，负长度与百万长度原样保存 |
| `set_context(False, slot_mapping=torch.zeros(2, dtype=torch.float64))` | 接受，`float64` 原样保存 |
| `set_context(False, cu_seqlens_q="not a tensor")` | 接受，字段里就是字符串 `'not a tensor'` |
| `set_context(False, None, None, 0, 0, slot, block_tables_tensor)` | **不报错**：`block_tables` 被存进第 7 个位置参数 `context_lens`，真正的 `block_tables` 是 `None` |

| D. `decode_memo`：注释说"随 step 消亡"，实际只在 `set_context` 被调用时才消亡 | 结果 |
| --- | --- |
| 默认 `decode_memo` | `None` |
| `get_context().decode_memo = {"slots_nonneg": True}` 后再 `get_context()` | 仍是 `{"slots_nonneg": True}`（挂在模块级单例上，不自己消失） |
| `set_context(...)` 之后 | `decode_memo` 回到 `None` |
| 再写入 memo 后 `reset_context()` | `None` |
| `Context(decode_memo={"x": 1})`（直接构造） | 接受（dataclass 字段有默认值，位置/关键字都可以） |
| `setattr(Context(), "bogus", 1)` | `AttributeError`（`@dataclass(slots=True)`） |

| E. 进程内两个"引擎"与两个线程看到的是同一颗全局 | 结果 |
| --- | --- |
| A 发布 `slot_mapping=[10]`，取 `a_view`，B 发布 `[20]` | `a_view.slot_mapping=[10]`（快照保住），`get_context()` 是 `[20]`，`a_view is get_context()` 为 `False` |
| 两个线程各发自己的 `slot_mapping` 再 barrier、互读 400 轮 | 800 次读取里 **400 次读到对方的值**（`cross_reads=400`，如 `["B", 0]`） |
| 交错期间有没有锁/版本号 | 没有——`set_context` 只是一次赋值，`get_context` 只是读引用 |

| F. 异常路径 | 结果 |
| --- | --- |
| `set_context(...)` 之后 `raise RuntimeError`，不调 reset | 异常抛出后 `get_context()` 仍是这一步的 `slot_mapping=[7]`、`context_lens=[3]` |
| 手动 `reset_context()` | 回到全 `None` |

**第一条：`set_context` 是"换对象"而不是"改对象"，这一条同时解释了 reset 的实现与"forward 期间不会被中途发布打断"。**
A 表第二、三行：`set_context` 里是 `global _CONTEXT` 再赋一个新 `Context(...)`（`context.py:64-77`），
所以保存旧引用的读者看到的是**旧快照**；`reset_context()` 同样只是换回默认对象（`context.py:80-81`）。
`attention.py:387` 与 `embed_head.py:65` 都在 `forward` 开头取一次 `context = get_context()`，
于是一次 forward 内部的三处读取用的是同一个对象——即使另一个线程在 forward 中途发布新批，
这次 forward 也不会读到半新半旧的布局。这是这套设计**好**的一面：更新粒度为对象，
读者拿到的是不可变快照（字段虽然可变，但引擎侧没人原地改）。

**第二条：张量字段只存引用，调用方原地改 buffer 会直接穿透到 context。**
B 表：`slot.fill_(99)` 之后 context 里就是 `[99, 99]`，`is` 比较为真。今天安全是因为
`prepare_prefill`/`prepare_decode` 每步都用 `self._to_device(...)` 新建张量
（`model_runner.py:512-517`、`:543-548`），发布之后没有人再去写这些新张量。
唯一"发布之后还要写"的地方是 CUDA graph 路径：`capture_cudagraph` 把 `graph_vars` 的切片
发布进去（`model_runner.py:790-795`），而 `run_model` 在每次 replay 前会
`graph_vars["slot_mapping"].fill_(-1)` 再覆盖（`:686-687`）——也就是说 context 里那份
`slot_mapping` 与 `graph_vars` 是同一块内存，只是 replay 前会被重新填好，所以结果仍然正确。
这台机器 `enforce_eager=True`、没有 CUDA，这条路径不可达；记录它是为了说明"别名"不是纯粹
的理论问题：任何"发布后再写同一个缓冲区"的改动都会静默改变已发布的布局。

**第三条：`set_context` 十个参数零校验，`is_prefill` 可以是字符串、长度可以是负数。**
C 表前四行：`is_prefill="yes"` 存进去就是 `"yes"`，而消费点是真值判断
（`embed_head.py:65` 的 `if context.is_prefill`、`attention.py` 的分支），所以字符串会被当成
prefill；`max_seqlen_q=-7` 与 `max_seqlen_k=10**6` 原样保存，它们会被传进 varlen 注意力；
`slot_mapping` 传 `float64` 张量也接受，而索引运算要求整型；`cu_seqlens_q="not a tensor"`
也接受，第一次 `context.cu_seqlens_q[1:]` 才会 `TypeError`。这些错误的共同点是
**报错点离写入点很远**：写错的人看到的是注意力 kernel 里的 shape/dtype 报错，而栈里没有
`set_context` 这一帧。考虑到 `set_context` 只被 `model_runner` 的两处调用，风险是低的；
但它是 public 函数，测试与未来的后端会直接调。

**第四条：位置参数与关键字参数混用，第 7 位是 `context_lens` 而不是 `block_tables`，传错不报错。**
C 表最后一行：`set_context(False, None, None, 0, 0, slot, block_tables_tensor)` 把
`block_tables` 放到了第 7 个位置，结果被存进 `context_lens`（`[[0,1]]`，dtype 也对），
`block_tables` 还是 `None`——没有异常、没有日志。签名是
`(is_prefill, cu_seqlens_q, cu_seqlens_k, max_seqlen_q, max_seqlen_k, slot_mapping,
context_lens, block_tables, mirror_index, mirror_rows)`（`context.py:52-63`），
而调用处两种风格都有：prefill 是位置传参（`model_runner.py:518-528`，第 7 位显式传 `None`
表示"没有 context_lens"），decode 全用关键字（`:552-560`）。prefill 那行之所以还能读，
是因为它给第 7 位写了 `None`；一旦有人图省事删掉那个 `None` 并顺手把 `block_tables` 往前挪，
就会踩到本行。

**第五条：`reset_context()` 不在 `finally` 里，`run()` 抛异常时上一个 step 的布局留在全局。**
F 表：`set_context` 之后抛 `RuntimeError`，`get_context()` 仍然是那一步的 `slot_mapping=[7]`、
`context_lens=[3]`。`ModelRunner.run()` 里 `reset_context()` 是最后一条普通语句
（`model_runner.py:767`），没有 `try/finally`；`capture_cudagraph` 那条路径同样是顺序语句
（`:803`）。单请求失败不会杀进程（HTTP 层捕获后继续服务），所以下一次 `step()` 之前，
任何 `get_context()` 的读者看到的都是**失败那一步**的布局。实际影响被两层挡住：
（1）下一个 step 的 `prepare_prefill`/`prepare_decode` 会先发布新对象；
（2）那次 forward 之前没人读 context。真正的窗口是"异常被捕获后、下一个 step 的 prepare 之前"
有代码读 context（例如诊断/日志/另一个引擎的层调用），这时拿到的是脏数据；
以及 `_step_memo` 里的 memo 会跟着这个对象一起留着。

**第六条：`decode_memo` 的"step-scoped"只在 `set_context` 真的被调用时成立，模块级单例上的 memo 会一直留着。**
D 表第二行：`get_context().decode_memo = {...}` 之后下一次 `get_context()` 还是同一个对象、
还是那个 dict；`attention._step_memo`（`attention.py:237-250`）正是这么写的：
`memo = getattr(context, "decode_memo", None)`，为空就建一个并 `context.decode_memo = memo`。
于是"每步重建"只在每步都 `set_context` 时成立；单元测试里直接调注意力层（不起 `ModelRunner`）
时，memo 会挂在 import 时创建的 `_CONTEXT` 上，跨测试用例存活。注释写的是
"A fresh Context is built by every set_context() call, so the memo is step-scoped by construction
and cannot leak across steps"（`context.py:38-42`）——句子是对的，但"by construction"依赖
调用方每步都调用 `set_context`；`_step_memo` 自己也留了后路（拿不到 dict 的鸭子类型上下文
用一次性 dict），说明作者知道有不走 `set_context` 的读者。`set_context` 不接受 `decode_memo`
参数（签名里没有），所以正常路径上每步必为 `None`（D 表第三行），这一条是"直接调层"的边界。

**第七条：进程内只有一个 `Context`，两个引擎是最后一写者赢；引擎侧的"单线程"约束挡住了这一点，但注释没写。**
E 表第一行：A 发布 `[10]`、B 发布 `[20]` 之后，全局是 `[20]`，A 的旧引用还停在 `[10]`。
`LLMEngine` 的 docstring 写得很清楚："The engine is intentionally not thread safe: exactly one
thread may call step/add_request. The async server wrapper enforces that by owning a dedicated
engine thread."（`llm_engine.py:25-27`）。所以"两个引擎同进程"是契约外用法；
但 `context.py` 的模块 docstring 只说"the scheduler step publishes the batch layout here"，
没写"每进程只允许一个引擎"。§7.251 之后的 k7 提案（`context-singleton-cross-engine-k7`）
被反复驳回，驳回理由是"这是契约外用法、不是性能变量"；本轮补上了它的**实测形态**：
不是"配置串味"，而是"最后一次 `set_context` 生效"，且任何在两步之间 `get_context()` 的读者
拿到的是别人的布局（E 表第二行的 400/800 就是它的定量版本）。

**第八条：跨线程实测 400/800 次读到对方的值——没有同步，也没有版本号。**
E 表第二行：两个线程各自 `set_context`、barrier、互读 400 轮，800 次读取里正好 400 次读到
另一个线程的值（barrier 保证了发布已发生，所以这是"读到别人的"而不是"读到旧的"）。
这不是 bug（引擎契约是单线程），但它把"Context 是进程级可变全局"这件事从猜测变成数字：
只要有人在同一个进程里并发跑两个 `ModelRunner`（例如 `AsyncEngine` 的引擎线程 + 一个
直接调层的探针），布局就会互相覆盖，而且是**静默**的——`slot_mapping` 是合法的 int32 张量，
不会触发任何断言。

caveats:

- 只做 `set_context`/`get_context`/`reset_context` 与线程/异常实验，**没有起引擎、没有跑模型**，
  所以"脏 context 会让下一次 forward 读错布局"是按消费点（`attention.py:387`、`embed_head.py:65`）
  推断的，没有实测错误输出；
- E 表的 400/800 是 barrier 强制交错的结果，用来证明"没有同步"，**不代表真实并发下的频率**；
  真实频率取决于两个引擎的 step 是否重叠，本轮没有测；
- 第二条的 CUDA graph 别名（`graph_vars` 与 context 共享内存）只按代码推断，本机
  `enforce_eager=True` 且无 CUDA，两处路径（`model_runner.py:686-687`、`:790-795`）都不可达；
- 第五条"异常后 context 仍发布"是直接实验（F 表），但"上层捕获异常后继续服务"这条链路
  没有端到端验证（`AsyncEngine` 的异常处理未读）；
- 没有测 `_step_memo` 在真实 attention 里省下多少时间（那是性能问题，本轮不构建 perf 变量）；
- release-safety 文档记录，未跑门禁、未改代码；本轮无 perf 变量，`perf_index` 不适用。

### 7.273 `Config.__post_init__` 的校验矩阵实测：`model` 目录门先于一切、`tp` 与 `gpu_memory_utilization` 只比大小不查类型、`max_model_len=True` 静默变成 1、dtype 排在最末

§7.272 收尾了每步发布一次的 `Context`，本轮往上走一层，测引擎启动前唯一那道"配置闸门"：
`mini_vllm/config.py` 的 `Config.__post_init__`。它是 `LLM(...)`/`python -m mini_vllm.server`
唯一的入参校验点（`llm_engine.py:36-38` 用 `fields(Config)` 过滤 kwargs，未知键被静默丢弃，
已知键全部原样交给 dataclass），而 `config.py` 整个文件里只有 10 个显式 `raise`，
其中 8 个集中在 `__post_init__`、2 个在 `_resolve_dtype`，其余字段一个字都没查。本轮只构造 `Config`
（不落盘模型、不起引擎、不分配 KV cache、不碰 CUDA），把每个字段的接受/拒绝/静默改写三态跑成矩阵。
证据在 `/data/home/lucasbai/dsh_output/134535/config/config_probe.py`、
同目录的 `config_probe.json`，以及补测类型混淆的 `config_types.py` / `config_types.json`；
本轮无 perf 变量、不跑门禁、不改代码。

| A. 校验顺序：固定书写顺序，不是"最严重的先报" | 结果 |
| --- | --- |
| `model='/nope'` + `kvcache_block_size=0` | `ValueError: model must be a local directory, got: '/nope'`（model 门赢） |
| `kvcache_block_size=0` + `tensor_parallel_size=9` | `ValueError: kvcache_block_size must be positive` |
| `tensor_parallel_size=9` + `gpu_memory_utilization=0` | `ValueError: tensor_parallel_size must be in [1, 8]` |
| `gpu_memory_utilization=0` + `max_model_len=0` | `... gpu_memory_utilization must be in (0, 1], got 0` |
| `max_model_len=0` + `max_num_seqs=0` | `... max_model_len must be positive, got 0` |
| `max_num_seqs=0` + `num_kvcache_blocks=-2` | `... max_num_seqs must be positive, got 0` |
| `num_kvcache_blocks=-2` + `dtype='int8'` | `... num_kvcache_blocks must be -1 or >= 0, got -2` |
| `num_kvcache_blocks=1` + `dtype='int8'` | `... cannot hold a single sequence ... (needs at least 160 blocks)` |
| `dtype='int8'` + `max_num_batched_tokens=-100` | `ValueError: unsupported dtype: 'int8'`（batched 已被静默改成 256） |
| `model='.'` | 过了目录门，死在 `AutoConfig`：`ValueError: Unrecognized model in .. Should have a model_type key ...` |

| B. 数值守卫：接受什么、拒绝什么 | 结果 |
| --- | --- |
| `kvcache_block_size=0 / -1` | `ValueError: kvcache_block_size must be positive`；`1` 通过 |
| `tensor_parallel_size=0 / 9` | `ValueError: tensor_parallel_size must be in [1, 8]`；`8` 通过 |
| `tensor_parallel_size=1.0` / `True` | **都通过**（`1 <= tp <= 8` 只比大小，存进去就是 `1.0`/`True`） |
| `gpu_memory_utilization=0 / -0.1 / nan / 1.5` | 4 个都 `ValueError: ... must be in (0, 1], got ...`（NaN 被故意挡在这条比较上） |
| `gpu_memory_utilization=1.0` / `True` | **都通过**，后者在 repr 里是 `true` |
| `gpu_memory_utilization='0.5'` | `TypeError: '<' not supported between instances of 'int' and 'str'`（不是 `ValueError`） |
| `max_num_seqs=0 / -1` | `ValueError: max_num_seqs must be positive, got ...` |
| `num_kvcache_blocks=-2` | `ValueError: num_kvcache_blocks must be -1 or >= 0, got -2` |
| `num_kvcache_blocks=-1 / 0 / 160` | 都通过（`160` 是 `min_blocks` 的下界，正好等于下界） |
| `num_kvcache_blocks=159 / 1` | 都 `ValueError: ... (needs at least 160 blocks): raise num_kvcache_blocks to >= 160 or lower max_model_len` |
| `num_kvcache_blocks=160` + `kvcache_block_size=32` | `ValueError: ... (needs at least 1280 blocks)`（下界随块大小重算） |

| C. 静默改写：不报错、不留痕的三处 | 结果 |
| --- | --- |
| `max_num_batched_tokens=0 / 8 / 255 / -100` | 全部变成 `256`（= `kvcache_block_size`，`if < block_size` 就直接赋值，负数也走这条） |
| `max_num_batched_tokens=256` | 保持 `256`（等于下界） |
| `max_num_batched_tokens=8.5` | 变成 `256` 且**类型从 float 变 int** |
| `max_num_batched_tokens='abc'` / `None` | `TypeError: '<' not supported between instances of 'str'/'NoneType' and 'int'` |
| `kvcache_block_size=32` + `max_num_batched_tokens=8` | `max_num_batched_tokens` 跟着变成 `32`（下界是块大小，不是常数） |
| `max_model_len=None` | `40960`（`int(max_position_embeddings)`） |
| `max_model_len=100000` | **静默钳到 `40960`**，无警告 |
| `max_model_len=4096 / '4096'` | 都是 `4096`（字符串被 `int()` 收下） |
| `max_model_len=4096.9` | `4096`（截断，不四舍五入） |
| `max_model_len=True` | **`1`**：`min(int(True), 40960) == 1`，然后 `1 >= 1` 通过 |
| `max_model_len=0 / -5` | `ValueError: max_model_len must be positive, got ...` |
| `max_model_len='abc'` | `ValueError: invalid literal for int() with base 10: 'abc'` |

| D. dtype 有两条通道，两条的宽容度不一样 | 结果 |
| --- | --- |
| `'auto'` | `torch.bfloat16`（来自 checkpoint 的 `config.json`） |
| `'half' / 'float16' / 'bfloat16' / 'float' / 'float32'` | `float16 / float16 / bfloat16 / float32 / float32` |
| `'FLOAT16'`（大写） | `ValueError: unsupported dtype: 'FLOAT16'`（查表大小写敏感） |
| `'float64' / 'int8' / 'float8_e4m3fn'` | 都 `ValueError: unsupported dtype: '<原样>'` |
| `torch.float64` | **通过**（`_RUNTIME_DTYPES` 里有 float64） |
| `torch.int8` / `torch.uint8` | `ValueError: unsupported dtype from dtype: torch.int8 (mini-vllm can only run torch.float16, torch.bfloat16, torch.float32, torch.float64; torch.set_default_dtype refuses integer and float8 types, ...)` |
| `None / 1 / ''` | 都 `ValueError: unsupported dtype: None/1/''` |
| checkpoint 声明 `"dtype": "int8"` | `ValueError: unsupported dtype from checkpoint '<dir>': torch.int8 (...)`（source 精确到目录） |
| checkpoint 声明 `"float16"` / `"bfloat16"` | `torch.float16` / `torch.bfloat16` |
| checkpoint 无 dtype 元数据 | `torch.float32`（兜底） |
| checkpoint 声明 `"not-a-dtype"` | `AttributeError: module 'torch' has no attribute 'not-a-dtype'`（不是 `ValueError`） |
| checkpoint 声明 `"float8_e4m3fn"` | `ValueError: unsupported dtype from checkpoint ...: torch.float8_e4m3fn (...)` |

| E. 一个字符都不查的字段 | 结果 |
| --- | --- |
| `eos=-5` / `eos=10**12` / `eos='eos'` / `eos=None` | 全部通过（词表范围、类型都不看） |
| `seed=-1` / `seed=2**70` / `seed='seed'` | 全部通过（`seed_everything` 才用，负值/字符串在 `random.seed` 处才炸） |
| `enable_prefix_caching=0` / `'no'` | 全部通过（真值语义，`'no'` 为真 → 缓存其实是开的） |
| `enforce_eager=1` | 通过 |
| `device='cuda'`（本机无 GPU） | **通过**，`config.device == 'cuda'`（`resolve_device` 对显式值原样透传） |
| `device=''` / `device='AUTO'` | 都落到 `cpu`（空值/大小写 auto 都走自动探测） |
| `served_model_name=''` | 通过，服务名就是空串 |
| `served_model_name='x'` / `123` | 通过（int 也收，`/v1/models` 里会是数字） |

| F. `token_id_upper_bound`：用 tokenizer 收窄，收不窄就退回表宽 | 结果 |
| --- | --- |
| `(151936)` 不传 tokenizer | `151936` |
| `(151936, Qwen3-0.6B tokenizer)` | `151669`（`len(tokenizer)`，Qwen3 的 267 个"可嵌入但叫不出名字"的 id 被挡掉） |
| `(151936, 零长 tokenizer)` | `151936`（`0 < named` 不成立） |
| `(151936, 不可 len 的 tokenizer)` | `151936`（`len()` 抛 `TypeError` 被吞成 0） |
| `(151936, len=100 的 tokenizer)` | `100`（比表窄就以窄的为准） |

**第一条：校验顺序是源码书写顺序，报错的是"第一个不合格的字段"，不是"最致命的字段"。**
A 表每一行都是两个字段同时非法，被报的总是写在前面的那个。顺序是：
`model` 目录 → `kvcache_block_size` → `tensor_parallel_size` → `gpu_memory_utilization`
→ 静默改写 `max_num_batched_tokens` → `resolve_device` → `AutoConfig`
→ `max_model_len` 钳制 → `max_model_len` 正值 → `max_num_seqs` → `num_kvcache_blocks`
→ `min_blocks` 下界 → `_resolve_dtype()` → `served_model_name` 兜底（`config.py:54-114`）。
两个后果值得记：（1）`model='.'` 通过了目录门，却在 `AutoConfig.from_pretrained`
以 `Unrecognized model in ..` 失败（A 表最后一行），报错文本里的路径带上了两个点，
用户看不出是哪个参数；（2）`dtype` 排在最末，所以"配错 dtype + 配错内存"永远先报内存，
而 dtype 才是那个会一路走到 `torch.set_default_dtype` 才炸的字段——这正是 §7.270 里
"报错点离写入点远"的同一种形状，只是这次离得更远（跨进程/跨子进程）。

**第二条：`tensor_parallel_size` 只用 `1 <= tp <= 8` 比较，因此 `1.0` 与 `True` 都合法，且与模型层数无关。**
B 表第三行：`tp=1.0`、`tp=True` 都通过，值原样保存（`world_size` 就是 `1.0`）。
这条 check 只写了一次比较、没有 `isinstance(int)`，与 §7.270 里 `SamplingParams`
的 float 字段收 `bool` 是同一类问题；区别是这里**下游真的会用它做整除**：
`model_runner.py:77` 的 `self.world_size = config.tensor_parallel_size`，随后
`num_key_value_heads // self.world_size`、`hidden_size // world_size` 一类分片计算，
float 会得到 float、bool 会得到 int。同时这条 check 也不知道模型几何：Qwen3-0.6B 是 28 层，
`tp=3/5/6/7/8` 都不整除，`tp=8` 照样通过（B 表第二行），要到 `ModelRunner` 里逐层分片时
才以别的形状报错。取值范围 `[1, 8]` 本身也是硬编码的机器假设（本机 16 物理核）。

**第三条：`gpu_memory_utilization` 的类型没查，`True` 会被当成 1.0 收下，字符串则抛 `TypeError`。**
B 表第四、五行：`nan`/`0`/`-0.1`/`1.5` 都被同一条比较挡下（NaN 的比较为假，属于**有意**的
副作用，`config.py:59-68` 的注释也这么写）；但 `True` 通过并存成 `true`，`'0.5'` 抛出的是
`TypeError` 而不是 `ValueError`——调用方若 `except ValueError` 就会漏掉这个分支。
在 CPU 上这个值只影响 `min(0.5, util)` 的上限（`model_runner.py:251`），所以 `True`
（=1.0）与默认 0.9 在这里完全等价，错配不会显形；只有在 CUDA 上它才会变成"承诺了不存在的显存"。

**第四条：`max_num_batched_tokens` 被静默抬到 `kvcache_block_size`，负数也不例外，且 float 会被顺带转成 int。**
C 表第一、三行：`0/8/255/-100` 全部变成 `256`，`8.5` 变成 `256`（`if self.max_num_batched_tokens
< self.kvcache_block_size: self.max_num_batched_tokens = self.kvcache_block_size`，
`config.py:69-72`）。这条改写的历史理由写在注释里（"一个 prefill chunk 至少要能填满一个块"），
它同时起到"负数兜底"的作用——`-100` 不会报错，而是变成 256。但 `'abc'`/`None` 抛出的是
裸 `TypeError`（比较运算符），所以"非整数"这一类输入的错误信息取决于 Python 运算符，
不取决于这个字段。另外这条改写发生在 `resolve_device` **之前**，也就是说
`max_num_batched_tokens` 的下界与设备无关（CPU 上同样抬到块大小）。

**第五条：`max_model_len` 有两处静默改写——向上钳到 `max_position_embeddings`、向下 `int()` 截断——`True` 会在两处之间变成 1。**
C 表第八到十二行：`100000` 被静默钳到 `40960`（`min(int(self.max_model_len), int(max_positions))`，
`config.py:81-85`），没有 warning、没有日志；`'4096'` 被 `int()` 收下；`4096.9` 截断成 `4096`；
`True` 变成 `min(1, 40960) == 1`，然后 `if self.max_model_len < 1` 恰好不成立，**通过**。
也就是说 `Config(model=..., max_model_len=True)` 是一个"1 token 上下文窗口"的合法配置：
它不会在任何一处报错，但调度器会认为每条序列最多 1 个 token，`min_blocks` 会是 1，
KV 池按 1 块算，服务起来之后每个请求都在第一步就 EOS/被截断。这是本轮最"安静"的一行：
一个布尔字面量穿过两道检查，变成最极端的合法值。钳制本身也值得记一笔——
用户要 `max_model_len=100000`（超过模型位置编码）时，得到的不是拒绝而是 `40960`，
从 API 上无法区分"你要的"和"你得到的"。

**第六条：`num_kvcache_blocks=0` 是"按 `max_model_len` 精确开池"还是"自动定容"，两处注释与实现不一致，而 `min_blocks` 守卫正是靠这条注释豁免 0。**
B 表第八、九行：`-1`、`0`、`160` 都通过，`159`/`1` 被拒；守卫是
`if 0 < self.num_kvcache_blocks < min_blocks`（`config.py:104`），注释说
"``0`` means 'size the pool from available memory'"与"`0` means 'size the pool exactly from
max_model_len'"（`config.py:91-93`）两种说法在同一段里都出现过。实现一侧只有一处判据：
`model_runner.py:232` 是 `if config.num_kvcache_blocks <= 0:`，`0` 与 `-1` 走**同一条**
自动定容分支，而该分支在 CPU 上算的是
`worst_case = ceil(max_model_len/block_size) * max_num_seqs` 再 `min(worst_case, budget//block_bytes)`
（`model_runner.py:245-251`）——即"整批满长度"，不是"单条满长度"。
于是 `0` 的真实语义是"自动"，与注释里的"精确"不是一回事；而 `min_blocks` 豁免 0 的理由
引用的正是那条不一致的注释。按本机默认（`max_num_seqs=512`、块 256），`worst_case` 是
`160*512=81920` 块，再被 RAM 预算截断——与 `160` 相差三个数量级。这条不改代码，
但它说明"配置字段的注释"在这个文件里已经是第二真相源，而它与 `model_runner` 的判据不同步。

**第七条：dtype 的两条通道宽容度不同——字符串表 5 个别名且大小写敏感，`torch.dtype` 通道放行 `float64`，checkpoint 里的非法名字抛 `AttributeError`。**
D 表：字符串只认 `float16/half/bfloat16/float/float32`（大写 `FLOAT16` 被拒，`float64` 作为
**字符串**被拒）；`torch.float64` 作为 **dtype 对象**却通过，因为 `_RUNTIME_DTYPES` 里有它
（`config.py:23`），而 `float64` 不在 `_STR_DTYPE_TO_TORCH` 里（`config.py:13-19`）。
两条通道的语义因此不对称：`dtype='float64'` 报 `unsupported dtype`，`dtype=torch.float64`
却在 CPU 上真的会跑双精度（`torch.set_default_dtype` 接受它），与门禁契约
（`benchmarks/bench_gate.py:222-230` 的 cpu/float32）不同——`perf_index` 只对"同一 dtype
的两棵树"有意义，所以这是一条"配置合法但门禁不可比"的口子。
第三条通道（checkpoint 声明）在类型上更松：`getattr(torch, "not-a-dtype")` 直接抛
`AttributeError`（D 表倒数第二行），不是 `ValueError`，也不带"哪个模型/哪个字段"的上下文；
而 checkpoint 无元数据时兜底 `float32`，与 Qwen3 实际 `bfloat16` 不同（本机走的是
`"dtype": "bfloat16"` 这条，所以 D 表第一行是 bfloat16）。

**第八条：`eos`、`seed`、`enable_prefix_caching`、`enforce_eager`、`device`、`served_model_name` 一个字符都没查，其中 `eos` 还会在引擎里被 tokenizer 覆盖。**
E 表：`eos=-5/10**12/'eos'/None` 全通过，`seed=-1/2**70/'seed'` 全通过，
`enable_prefix_caching='no'` 通过且为真（字符串真值 → 前缀缓存照开），
`device='cuda'` 在无 GPU 的本机也通过（`resolve_device` 对显式值**原样透传**，
`platform.py:12-13`），`served_model_name=''` 与 `123` 都通过。
`eos` 的特别之处在于它根本不是运行期真相：`llm_engine.py:44` 有一行
`config.eos = self.tokenizer.eos_token_id`，在 `Config` 构造之后把用户传的值无条件覆盖掉；
所以 `eos=-5` 唯一的影响是"如果 tokenizer 没有 eos，则 -5 会活下来"。
`seed` 则相反，它是真用的（`seed_everything(config.seed)` → `random.seed` / `np.random.seed` /
`torch.manual_seed`，`llm_engine.py:41`、`:260-270`），而 `-1` 在 `random.seed` 里是合法值
（与 §7.270 里 `SamplingParams.check_seed_overflow` 的单边检查是同一类问题）。
`device='cuda'` 这条最像"配置合法、运行必炸"：`is_cuda('cuda')` 为真，于是
`attention_backend` 会去找 flash-attn、`allocate_kv_cache` 会走 `torch.cuda.mem_get_info()`，
报错点是 CUDA 初始化而不是这一行。

**第九条：`token_id_upper_bound` 的收窄是"能收窄就收窄、收不窄就退回表宽"，所以它挡的是 267 个"叫不出名字"的 id，挡不住 tokenizer 比表窄得多的模型。**
F 表：Qwen3-0.6B 上 `151936 → 151669`（正是"能嵌入、`decode` 出来是空串"的那 267 个 id）；
零长 tokenizer 与不可 `len()` 的 tokenizer 都退回 `151936`；`len=100` 的 tokenizer 把上界
收到 `100`。这条函数的文档字符串把动机讲得很清楚（静默数据丢失），实现也照做了；
唯一没有的是"tokenizer 比表宽"的分支——`0 < named < limit` 之外一律用表宽，
所以一个 `len=200000` 的 tokenizer 会把上界留在 `151936`，而它其实能命名更多 id。
这不是本轮的 bug，只是它与 `add_request` 的 `low < 0 or high >= vocab_size`
（`llm_engine.py:93-104`）是两套不同的边界，前者管"叫得出名字"，后者管"嵌得进去"。

caveats:

- 只构造 `Config`，**没有起引擎、没有分配 KV cache、没有跑模型**；所以第六条里
  "`0` 会走自动定容"是按 `model_runner.py:232` 的判据读出来的，没有实测
  `num_kvcache_blocks` 的最终值（那需要 4.7 GB 级别的 KV 池）；
- B 表的 `tp=1.0`/`True`、C 表的 `max_model_len=True` 都是**构造期**接受，
  没有验证"下游会不会炸"；第五条里"每个请求第一步就截断"是按 `min_blocks`/
  调度器语义推的，没有端到端跑；
- E 表的 `eos` 被 tokenizer 覆盖是代码阅读（`llm_engine.py:44`），没有实测
  "tokenizer 无 eos 时 -5 活下来"这条分支；
- `device='cuda'` 只证明 `Config` 接受，没有在本机触发 CUDA 路径（无 GPU）；
- 没有测 `AutoConfig.from_pretrained` 的网络/离线分支（本机模型是本地目录）；
- release-safety 文档记录，未跑门禁、未改代码；本轮无 perf 变量，`perf_index` 不适用。

### 7.274 `mini-vllm` 命令行的实测：argparse 就是全部校验层、12/16 个引擎字段暴露且默认值与 `Config` 逐字重复、`--log-level` 只挂在 `serve` 上、坏采样参数要等权重加载完才报

§7.273 测的是 `Config.__post_init__` 这道闸门，本轮测它上游唯一的人工入口：
`mini_vllm/server/cli.py`（139 行，`python -m mini_vllm serve|generate`）。
CLI 是"用户第一次接触引擎"的地方，也是唯一一个**不经过 HTTP schema**、直接把字符串
变成 `Config`/`SamplingParams` 字段的路径，所以它的宽容度决定了错误在什么阶段出现。
本轮只构造 parser、解析 argv、检查 `_engine_kwargs` 的映射，并把 `main()` 的
`_serve`/`_generate` 打桩后调用（不加载模型、不起 uvicorn、不分配 KV cache、不碰 CUDA）。
证据在 `/data/home/lucasbai/dsh_output/142151/cli/cli_probe.py` 与同目录的 `cli_probe.json`；
本轮无 perf 变量、不跑门禁、不改代码。

| A. 子命令结构与退出码 | 结果 |
| --- | --- |
| 无参数 | `exit=2`：`the following arguments are required: command`（子命令是 required） |
| `-h` / `--version` | 都是 `exit=0`（`mini-vllm 0.1.0`） |
| `frobnicate` | `exit=2`：`invalid choice: 'frobnicate' (choose from 'serve', 'generate')` |
| `serve` 缺 `--model` | `exit=2`：`the following arguments are required: --model` |
| `generate` 缺 `--prompt` | `exit=2`：`the following arguments are required: --prompt` |
| `generate --prompt a --prompt b` | 通过，`--prompt` 是 `action="append"`（一个 flag 一个 prompt） |
| 未知 flag `--bogus 1` | `exit=2`：`unrecognized arguments: --bogus 1` |
| `--enforce-eager=false` | `exit=2`：`ignored explicit argument 'false'`（`store_true` 不接受赋值） |
| `--max-mod 256` | **通过**，`max_model_len=256`（`allow_abbrev` 默认开，前缀唯一即命中） |
| `--max-tokens 8 --max-tokens 9` | 通过，后者生效（argparse 的 last-wins） |

| B. argparse 的 `type=int`/`float` 就是 Python 的 `int()`/`float()` | 结果 |
| --- | --- |
| `--max-model-len 4096.9` | `exit=2`：`invalid int value: '4096.9'` |
| `--max-model-len 0x1000` | `exit=2`：`invalid int value: '0x1000'` |
| `--max-model-len 1_000` | **通过**，`1000`（下划线分隔符被 `int()` 接受） |
| `--max-model-len -5` | 通过，`-5`（负数不是"非法"，只是下界检查在 `Config` 里） |
| `--max-num-seqs -1` / `--max-num-seqs 1.5` | 前者通过（`-1`），后者 `exit=2`（`invalid int value: '1.5'`） |
| `--num-kvcache-blocks -7` | 通过，`-7` |
| `--kvcache-block-size 0` | 通过，`0` |
| `--gpu-memory-utilization nan` | 通过，值就是 `float('nan')` |
| `--gpu-memory-utilization inf` | 通过，值就是 `float('inf')` |
| `--gpu-memory-utilization 1.5` | 通过，`1.5` |
| `--dtype float64` / `--dtype int8` | 都通过（字符串原样进 `Config`） |
| `--seed -1` | 通过 |
| `--device ''` / `--device cuda`（本机无 GPU） | 都通过（`''` 在 `resolve_device` 里落到 `cpu`，`cuda` 原样保留） |

| C. `_engine_kwargs` 的映射：12 个字段、默认值与 `Config` 逐字相同 | 结果 |
| --- | --- |
| 键集合 | `device, dtype, enable_prefix_caching, enforce_eager, gpu_memory_utilization, kvcache_block_size, max_model_len, max_num_batched_tokens, max_num_seqs, num_kvcache_blocks, seed, tensor_parallel_size`（12 个） |
| `serve` 与 `generate` 的默认值 | 完全相同：`max_model_len=None`、`max_num_seqs=512`、`max_num_batched_tokens=16384`、`gpu_memory_utilization=0.9`、`tp=1`、`enforce_eager=False`、`device='auto'`、`dtype='auto'`、`kvcache_block_size=256`、`num_kvcache_blocks=-1`、`enable_prefix_caching=True`、`seed=0` |
| 与 `Config` 默认值对比 | 12 个全部相等（`Config` 的 `max_model_len=None`、`max_num_seqs=512`、`max_num_batched_tokens=16384`、`gpu_memory_utilization=0.9`、`tp=1`、`eager=False`、`device='auto'`、`dtype='auto'`、`block=256`、`blocks=-1`、`prefix=True`、`seed=0`） |
| 没有暴露的 `Config` 字段 | `eos`、`served_model_name`、`hf_config`、`model`（`model` 是位置参数，`hf_config` 由 `AutoConfig` 填） |
| `--no-prefix-caching` 不加 / 加上 | `enable_prefix_caching=True` / `False`（`not args.no_prefix_caching`） |
| `--enforce-eager` 不加 / 加上 | `False` / `True` |

| D. `generate` 的采样参数：argparse 收下，`SamplingParams` 才拒 | 结果 |
| --- | --- |
| 默认（`--temperature 0.6 --top-p 1.0 --top-k -1 --max-tokens 128`） | `SamplingParams` 接受，`greedy=False` |
| `--max-tokens 0` / `-1` | `ValueError: max_tokens must be >= 1` |
| `--temperature -0.5` | `ValueError: temperature must be >= 0` |
| `--temperature nan` | `ValueError: temperature must be finite, got nan` |
| `--top-k 0` | **接受并归一化成 `-1`**（"0 = 关闭"，§7.270 的老行为） |
| `--top-k -5` | `ValueError: top_k must be -1/0 (disabled) or a positive integer` |
| `--top-p 0` / `--top-p 1.5` | 都是 `ValueError: top_p must be in (0, 1]` |
| `--repetition-penalty 0` | `ValueError: repetition_penalty must be > 0` |
| `--ignore-eos` | 接受，落到 `ignore_eos=True` |

| E. `serve` 专属参数：网络与默认值一个都不查 | 结果 |
| --- | --- |
| `--port 0` / `--port -1` / `--port 70000` | 三个都通过（`--port 8000.5` 才是 `exit=2` 的 `invalid int value`） |
| `--host ''` | 通过（空串照收） |
| `--served-model-name ''` | 通过解析；但 `_serve` 的 `args.served_model_name or engine.config.served_model_name`（`cli.py:91`）会把空串当假值，回退成目录名，所以空名不是真的生效 |
| `--api-key ''` | 通过解析，但 `create_app` 会 `ValueError: api_key must be a non-empty string`（这条链上唯一严格的一环） |
| `--default-max-tokens 0` / `-5` | 都通过解析；`SamplingParams(max_tokens=0)` → `ValueError: max_tokens must be >= 1` |
| `--default-max-tokens 1` | `SamplingParams` 接受 |
| `--log-level bogus` | 通过解析（字符串，无 choices） |

| F. `main()` 的日志与分发 | 结果 |
| --- | --- |
| `generate`（无 log 参数） | `rc=0`，分发到 `_generate`，root level = `INFO(20)` |
| `serve` 默认 | `rc=0`，分发到 `_serve`，`INFO(20)` |
| `serve --log-level debug` | `DEBUG(10)`（`getattr(logging, "DEBUG")`） |
| `serve --log-level WARNING` | `WARNING(30)`（`.upper()` 生效） |
| `serve --log-level verbose`（拼错） | **不报错**，静默落到 `INFO(20)` |
| `generate --log-level debug` | `exit=2`：`unrecognized arguments: --log-level debug` |
| `generate --port 9000` | `exit=2`：`unrecognized arguments: --port 9000` |

**第一条：CLI 没有自己的校验层——它的全部"校验"就是 argparse 的 `type=int`/`float`，其余一律放行。**
B 表：`--max-num-seqs -1`、`--max-model-len -5`、`--num-kvcache-blocks -7`、`--kvcache-block-size 0`
全部解析成功；`--gpu-memory-utilization nan/inf` 不但通过，拿到的还是真正的 `float('nan')`/`float('inf')`
（`nan` 会让 §7.273 那条 `not 0 < util <= 1` 为真而拒绝，但拒绝发生在 `Config` 里，
不是在这里）；`--dtype int8/float64` 原样往下传。这套分工本身是合理的（CLI 薄、`Config` 厚），
代价是**报错的名字是后者的**：`--num-kvcache-blocks -7` 得到的是
`num_kvcache_blocks must be -1 or >= 0, got -7`，用户得知道这是 `Config` 的消息。
`int()` 的两个边角值得记：`1_000` 被接受（Python 3.6+ 的下划线字面量），`0x1000`/`4096.9` 被拒——
即"越像代码的输入越容易通过"，与直觉相反。

**第二条：`allow_abbrev` 默认开着，`--max-mod 256` 静默命中 `--max-model-len`。**
A 表倒数第二行：`--max-mod` 唯一前缀匹配 `--max-model-len`，于是 `max_model_len=256`。
这不是本项目引入的（argparse 的默认行为），但 `build_parser()` 没有传 `allow_abbrev=False`，
而 CLI 的 flag 有一堆同前缀的兄弟（`--max-model-len`/`--max-num-seqs`/`--max-num-batched-tokens`、
`--max-tokens`），所以"打了一半就回车"的后果是**改错一个字段**而不是报错。
`--max-tokens 8 --max-tokens 9` 的 last-wins（A 表最后一行）是同一类"静默覆盖"。

**第三条：12/16 个 `Config` 字段有 CLI 入口，且默认值在两个文件里逐字重复——今天一致，没有任何测试把它们钉在一起。**
C 表：`_engine_kwargs` 返回 12 个键，与 `Config` 的默认值全部相等；没有入口的是
`eos`、`served_model_name`、`hf_config`、`model`（`model` 是 `--model` 位置参数，
`hf_config` 由 `AutoConfig` 覆盖）。`eos` 缺席的代价接近零（§7.273 已记：`llm_engine.py:44`
会用 `tokenizer.eos_token_id` 覆盖它），`served_model_name` 在 `serve` 上是**另一条路径**：
`--served-model-name` 直接进 `create_app(served_model_name=...)`（`cli.py:91-98`），
不进 `Config`，所以 `serve` 时"服务名"有两个来源（CLI 优先，`Config` 的目录名兜底），
而 `generate` 完全没有这个名字。真正的风险是那 12 个默认值：`argparse` 的 `default=` 与
`Config` 的字段默认值是两份独立的字面量，本轮实测相等，但 §7.273 已经证明 `Config`
会在 `__post_init__` 里改写其中两个（`max_num_batched_tokens` 与 `max_model_len`），
所以"CLI 默认 = Config 默认"只在特定块大小下成立（`--kvcache-block-size 32768` 时
CLI 的 `16384` 会被静默抬到 `32768`）。

**第四条：`--no-prefix-caching` 是双重否定，只有"关"的开关没有"开"的开关；`store_true` 让 `=false` 直接报错。**
C 表第五行 + A 表：默认 `enable_prefix_caching=True`，唯一的开关是 `--no-prefix-caching`
（`not args.no_prefix_caching`），所以"显式打开"只能靠"不写这个 flag"；
`--no-prefix-caching=false` 得到 `ignored explicit argument 'false'`（`store_true` 不接受值）。
`--enforce-eager` 是同一形状但没有否定形式，所以这两个布尔字段的 CLI 表面不对称：
一个只能关、一个只能开。

**第五条：`--log-level` 只挂在 `serve` 上，而 `logging.basicConfig` 是全局的——`generate` 永远停在 INFO，拼错的级别静默无效。**
F 表：`generate --log-level debug` 是 `exit=2`（这个 flag 在 `generate` 子解析器里不存在），
`generate` 的 root level 恒为 `INFO`；`serve --log-level verbose` 不报错，`getattr(logging,
"VERBOSE".upper(), logging.INFO)` 取到默认值 `INFO`，于是"拼错日志级别"的效果是"没有效果"。
`main()` 里那句 `getattr(args, "log_level", "info")`（`cli.py:130`）的 `getattr` 兜底正是为
`generate` 这种"没有该属性"的子命令写的——它不是防御性编程，是结构不对称的补丁。
用户若想在离线批量生成时看到 DEBUG 日志，CLI 没有提供任何入口（只能改代码或设 `logging` 根配置）。

**第六条：坏采样参数要等模型加载完才报——`_generate` 里 `LLM(...)` 排在 `SamplingParams(...)` 之前。**
D 表：`--max-tokens 0`、`--temperature -0.5`、`--top-p 0`、`--repetition-penalty 0`、`--top-k -5`
都通过了 argparse，然后在 `SamplingParams` 抛 `ValueError`。而 `cli.py:109-116` 的顺序是
`llm = LLM(args.model, **_engine_kwargs(args))` 再 `params = SamplingParams(...)`：
也就是说这些错误要等 `Config` 构造、tokenizer 加载、**0.6B 权重加载 + KV cache 分配**
全部完成之后才出现，进程以未捕获的 traceback 退出（exit 1）。`Config` 侧的错（如
`--kvcache-block-size 0`、`--dtype int8`）反而更便宜——`llm_engine.py:36-38` 第一件事就是
构造 `Config`，在加载权重之前。同一份 CLI 上"哪个参数先报错"因此相差一个数量级的时间，
而这一点在 `--help` 里完全看不出来。`--top-k 0` 是唯一的例外：`SamplingParams` 把它
归一化成 `-1`（D 表第五行，与 §7.270 的记录一致），所以"0 表示关闭"是合法的。

**第七条：`serve` 的网络参数零校验，`--default-max-tokens 0` 是"启动成功、逐请求失败"。**
E 表：`--port 0/-1/70000` 都通过（只有小数被 `int` 拒），真正的错误留给 uvicorn 的 bind；
`--host ''` 照收（按 socket 惯例等价于绑全部接口，而默认本来就是 `0.0.0.0`，所以这条更多是
"没有校验"而不是"新增暴露"）；`--default-max-tokens 0/-5` 通过解析，而
`_build_sampling_params` 写的是 `max_tokens=raw_max_tokens or default_max_tokens`
（`api_server.py:177`），于是**每一个省略 `max_tokens` 的请求**都会在 `SamplingParams` 处
`max_tokens must be >= 1`——服务能起来、健康检查能过，只有真实请求失败。
同一个文件里的 `--api-key ''` 反而被 `create_app` 挡下（`api_server.py:243-251`），
是这条链上唯一一处"启动即拒"的参数。

**第八条：139 行 CLI 在 `tests/` 里零引用，本轮每一条都是第一次被记录。**
`tests/` 下与 CLI 相关的只有 `test_check_evidence_doc_cli_flags.py`，它测的是
`check_evidence` 的 A198 检查（文档里引用的 flag 必须被某个 parser 接受），
**不 import `mini_vllm.server.cli`、不执行 `build_parser`/`_engine_kwargs`/`main`**；
`grep -rn "build_parser\|_engine_kwargs" tests` 无命中。所以 `--no-prefix-caching` 的反向映射、
`--log-level` 的子命令不对称、12 个默认值的重复定义，全部没有回归保护：改 `Config`
默认值或改 `argparse` 默认值时，没有任何测试会失败。

caveats:

- 只构造 parser、解析 argv，并把 `_serve`/`_generate` 打桩后调用 `main()`；
  **没有加载模型、没有起 uvicorn、没有分配 KV cache、没有跑 `generate`**，
  所以第六条"要等权重加载完"是按 `cli.py:109-116` 的语句顺序推断的，没有实测加载耗时；
- E 表 `--port -1/70000` 只证明 argparse 接受，uvicorn 具体报什么错没有实测；
- `--host ''` "等价绑全部接口"是按 socket 惯例的说法，未起服务验证；
- `--default-max-tokens 0` 的"逐请求失败"是按 `api_server.py:177` 的 `or` 短路 + 
  `SamplingParams` 的构造点推断的，没有端到端发请求；
- 第三条的"默认值重复"是 `cli.py` 与 `config.py` 两处字面量的对比，没有测"未来改一处"的场景；
- release-safety 文档记录，未跑门禁、未改代码；本轮无 perf 变量，`perf_index` 不适用。

### 7.275 `BlockManager`：块分配、引用计数与前缀哈希索引的实际契约

上一轮把 `mini-vllm` 的 CLI 参数面记完（§7.274），这一轮下沉一层，只看 paged KV 的
块账本：`mini_vllm/engine/block_manager.py`（221 行）。它不碰模型、不碰 CUDA，全部行为
都能用 `BlockManager(num_blocks, block_size)` 加几个 `Sequence` 直接问出来，因此
`/data/home/lucasbai/dsh_output/144718/block/block_probe.py` 写了 23 个用例，把
`block_table`/`ref_count`/`free_block_ids`/`hash_to_block_id`/`num_cached_tokens` 当作
观测量（block_size 取 4 与 1，num_blocks 取 0/1/2/4/8/16，结果落在同目录
`block_probe.json`）。不涉及调度器并发、抢占与 GPU block-table 消费，那些留在 caveats。

#### A. 探测用例与几何基线

| # | 用例 | 构造 | 观测点 |
|---|------|------|--------|
| 1 | `lifecycle` | 10 token / bs4 / 8 块 | 表长 3、free 8→5、usage 0→0.375、回收回 0 |
| 2 | `exact_multiple` | 8 token / bs4 | 恰好 2 块、usage 0.5、满块仍可 append |
| 3 | `empty_manager` | `num_blocks=0/-1` | 空池上的 `kv_cache_usage` |
| 4 | `prefix_share` | 两条 8 token 同前缀 | 共享块、`ref_count`、`num_cached_tokens` |
| 5 | `single_block_never_shared` | 4 token（=1 块） | 末块不共享 |
| 6 | `readopt_cached_free` | 释放后再申请同前缀 | "cached but evicted" 分支 |
| 7 | `cached_but_free_refusal` | 2 块池 + 常驻已释放前缀 | 假性拒绝 |
| 8 | `hash_owner_handoff` | 两块同 hash、owner 释放 | 索引改指活 twin |
| 9 | `hash_retract_on_recycle` | 无 twin、块被回收 | 索引删除 |
| 10 | `no_prefix_caching` | `enable_prefix_caching=False` | 哈希面完全关闭 |
| 11 | `hash_blocks_partial` | 10 token 满 prefill | 末块不登记 |
| 12 | `hash_blocks_incremental` | 12 token 分 3 个 4-token chunk | 登记 1→2→3 条 |
| 13 | `append_geometry` | 4 token 起逐步 +1 | `_needs_new_block` 的边界 |
| 14 | `append_block_size_one` | bs1 逐步 +1 | 每 token 一块 |
| 15 | `append_zero_length` | `num_tokens=0` | 不申请块 |
| 16 | `hash_edges` | 空/布尔/浮点/负数/2^70/换序 | `compute_hash` 定义域 |
| 17 | `misuse` | 重复 allocate / 重复 deallocate | 断言与静默 |
| 18 | `deallocate_shared_twice` | 共享块两次回收 | 引用计数下行 |
| 19 | `allocate_with_bad_cached_count` | `num_cached_blocks=99/-1` | 越界与负计数 |
| 20 | `may_append_unallocated` | 未 allocate 直接 append | 表长与 `num_blocks` 脱节 |
| 21 | `hash_blocks_overrun` | `num_scheduled_tokens=40` | 越表登记 |
| 22 | `stale_index_token_mismatch` | 索引指向同 hash 异内容块 | `token_ids` 兜底比较 |
| 23 | `append_when_full` | 1 块池写满后 append | `may_append` 的前置条件 |

#### B. 生命周期：表、引用与 free 队列都按"块 id"记账

| 操作 | `block_table` | `ref_count` | `num_free_blocks` | `kv_cache_usage` |
|------|---------------|-------------|-------------------|------------------|
| 10 token 初始 | `[]` | — | 8 | 0.0 |
| `allocate(seq, 0)` | `[0,1,2]` | `[1,1,1]` | 5 | 0.375 |
| `deallocate(seq)` | `[]` | — | 8 | 0.0 |
| 8 token（整 2 块） | `[0,1]` | `[1,1]` | 6/8 | 0.5 |
| 重复 `allocate` | 不变 | — | — | — |

重复 `allocate` 撞在 `assert not seq.block_table`（`block_manager.py:164`），抛的是
**裸 `AssertionError`（消息为空）**；重复 `deallocate` 则是**静默无操作**——因为
`deallocate` 先 `for block_id in reversed(seq.block_table)` 再 `seq.block_table.clear()`
（`block_manager.py:183-189`），第二次进循环时表已空。所以"重复释放"不会把
`ref_count` 减成负数，但也没有任何幂等性检查：如果调用方自己清过表再释放，
块就永久泄漏在 `used_block_ids` 里（B 表最后一行没有走到，因为断言先失败）。

#### C. 前缀共享：末块永不共享，常驻但已释放的块要再收一次费

| 场景 | `can_allocate` | 申请后表 | 共享 | `num_cached_tokens` | free |
|------|----------------|----------|------|---------------------|------|
| 8 token 同前缀，已有 2 块常驻且在用 | 1 | `[0,2]` | 块 0 | 4 | 6→5 |
| 4 token（1 块）同前缀 | 0 | `[新]` | 无 | 0 | — |
| 释放后再来同 8 token | 1 | `[0,2]` | 块 0（从 free 队列摘回） | 4 | 8→6 |
| 2 块池，前缀常驻但 owner 已释放、只剩 1 free | **-1** | — | 名义共享 | — | 1 |
| `enable_prefix_caching=False` | 0 | — | 无（哈希面 0 条） | 0 | — |

三条几何都是硬编码在 `can_allocate` 的 `for i in range(seq.num_blocks - 1)`
（`block_manager.py:150`）：**最后一块永远不参与前缀匹配**，所以长度 ≤ `block_size`
的 prompt 永远零复用（C 表第二行，`hash_to_block_id` 里其实有 1 条登记），任何
prompt 的末块每次都要新分配。C 表第三行更具体：两条 8 token 序列里第二块内容完全
相同、且都以"常驻已释放"的形式躺在 free 队列里，`can_allocate` 只给 1（只认块 0），
`allocate` 于是新拿块 2、把块 1 留在原地——**同一份 KV 常驻却仍多收一块**。
C 表第四行是这条规则的代价面：2 块池里两条块都常驻（hash 条目 2 条、
`blocks[0].token_ids` 仍是 `[1,2,3,4]`），只因 `used_block_ids` 为空、
`num_new_blocks` 没被折扣（`block_manager.py:157-158` 只在
`block_id in self.used_block_ids` 时减一），`can_allocate` 返回 -1——一个
"KV 明明够"的假性拒绝。`_handoff_hash`（`block_manager.py:77-98`）只在
"owner 要进 free 队列但还有活 twin"时把条目改指过去，救不了"owner 已释放、
没有活 twin"的常驻块；后者的 KV 要等块被真正回收才会被 `_retract_hash` 删掉。

#### D. 哈希：`int64` 视图、前缀链、交接与回收

| 输入 | 结果 |
|------|------|
| `compute_hash([])` | `17241709254077376921` |
| `compute_hash([], 0)` | `3803688792395291579` |
| `compute_hash([1])` | `11468921228449061269` |
| `compute_hash([1], 0)` | `6134716232587585787` |
| `compute_hash([2], compute_hash([1]))` | `789722305716434177`（链式 ≠ 平铺） |
| `compute_hash([True])` vs `[1]` | **相同** |
| `compute_hash([1.5])` vs `[1]` | **相同**（`np.asarray(..., int64)` 截断） |
| `compute_hash([-1])` | `9642548396912002761`，通过 |
| `compute_hash([2**70])` | `OverflowError: Python int too large to convert to C long` |
| `[1,2]` vs `[2,1]` | `5411092459628516524` / `4706925099738444331`，不同 |
| owner 释放（有活 twin） | `{h:0}` → `{h:1}`，被释放块保留 `hash`/`token_ids`，free 3 |
| owner 回收（无 twin） | 条目保留到回收；回收顺序 `2,3,0`，回收 0 后 `{}`，块重置为 `(-1, [])` |
| 索引指向同 hash 异内容块 | `can_allocate` 0（靠 `token_ids !=` 兜底，`block_manager.py:154`） |

`compute_hash` 的签名是 `list[int]`，但没有任何类型校验：`bool` 与 `float` 被
`np.asarray(..., dtype=np.int64)` 静默转成整数（`True`→1、`1.5`→1），于是
`compute_hash([True]) == compute_hash([1])`、`compute_hash([1.5]) == compute_hash([1])`；
`2**70` 才抛 `OverflowError`。`Sequence` 侧对 token 有 `numbers.Integral` 检查（§7.271），
所以正常路径进不来，但这是"公开 classmethod 的定义域比 `Sequence` 宽"的一个口子。
前缀参数 `-1` 是一个正常命名空间（空列表 `-1` 与 `0` 的哈希不同），所以 `-1`
不能当"空前缀"的哨兵之外的任何含义使用。

#### E. 误用面：越界靠 `KeyError`/`IndexError`，负计数静默腐化

| 滥用 | 结果 | 位置 |
|------|------|------|
| `allocate(seq, 99)` | `KeyError: 8356527653647720045` | `block_manager.py:169` |
| `allocate(seq, -1)` | **通过**：1 块序列得到 2 条表项、`num_cached_tokens=-4`、多占 1 块 | `:178` `range(-1, num_blocks)` |
| `may_append` 于满池 | `IndexError: pop from an empty deque` | `:115` |
| `may_append` 于未分配的长序列 | 只补 1 块（表 1 vs `num_blocks=3`） | `:198` |
| `hash_blocks` 超表登记 | `IndexError: list index out of range` | `:217` |
| `num_blocks=0` 或 `-1` | `ZeroDivisionError`（`1 - 0/0`） | `:75` |
| `deallocate` 两次 | 静默无操作（表已清空） | `:183` |
| 共享块两次释放 | `refs [2,1]→[1,1]`，free 6，全释放后 8、哈希条目留 2 条 | `:182-189` |

`can_allocate` 的返回值是"可共享块数 **或** -1"，这两种语义共用同一个 `int`；
调度器在 `scheduler.py:84-86` 显式 `if num_cached_blocks == -1: break` 才安全。
探针里"直接 `allocate(seq, can_allocate(seq))`"的便利写法就会把 -1 当计数传进去：
`range(-1, num_blocks)` 多分配一块、`num_cached_tokens` 变负、
`len(block_table) > seq.num_blocks`，之后 `_needs_new_block` 永远为假、
`hash_blocks` 的 `start = -4 // 4 = -1` 会踩到 `seq.block(-1)` 的断言。
这不是现有代码的 bug（引擎侧检查了哨兵），但它说明"哨兵值 = 合法返回值"的
接口在下一个调用方手里一定会出问题。

#### F. 与既有测试的对应

| 行为 | 既有覆盖 |
|------|----------|
| 分配互异块 / 回收 / 池满拒绝 | `tests/test_block_manager.py::test_allocate_hands_out_distinct_blocks` 等 |
| 前缀复用 / 不同 token 不命中 / 关闭缓存 | `test_prefix_cache_reuses_full_blocks`、`test_prefix_cache_miss_on_different_tokens`、`test_prefix_caching_disabled_never_reuses` |
| 共享块释放不回收 KV | `test_deallocate_shared_block_decrements_without_freeing` |
| 共享前缀仍不够时的拒绝 | `test_can_allocate_refuses_when_a_shared_prefix_still_does_not_fit` |
| bs1 每 token 一块 | `test_block_size_one_allocates_one_block_per_decode_token`（参数化两种缓存开关） |
| hash 稳定 / 前缀敏感 | `test_compute_hash_is_stable_and_prefix_sensitive` |
| 释放路径的哈希交接 | `tests/test_prefix_cache_free_path_handoff.py`（3 条）、`test_prefix_index_ownership.py`（回收/重指派 2 条）、`test_prefix_cache_surviving_owner.py`（3 条） |
| **负数 `num_cached_blocks` 腐化、`num_blocks=0/-1` 除零、`may_append` 越界、`hash_blocks` 超表、`compute_hash` 的 bool/float 截断、末块常驻块不再利用** | **无** |

`tests/` 里与块管理相关的用例集中在 `test_block_manager.py`（14 条）与三份"前缀索引
归属"专项（8 条），覆盖的是**正向契约**；上表最后一行列的六项在探针里都能稳定复现，
但没有任何测试把它们钉住——它们要么需要构造非法调用，要么需要观察"本可以复用却
没有复用"的浪费，都不是正常调度路径会走到的状态。

**第一条：`can_allocate` 的 -1 与"可共享块数"共用一个 `int`，除零、负计数、越界三者都是裸异常。**
`allocate(seq, -1)` 通过 `range(-1, seq.num_blocks)`（`block_manager.py:178`）为
一个 1 块序列追加了 **2** 条表项，并把 `num_cached_tokens` 写成 `-4`；这一次
分配还从 free 队列多拿走一块。`allocate(seq, 99)` 则是 `KeyError`（`:169`），
因为 `hash_to_block_id[h]` 直接下标。`num_blocks=0` 时 `kv_cache_usage` 是
`1 - 0/0` → `ZeroDivisionError`（`:75`），`num_blocks=-1` 与 `0` 同样构造成功
（`deque(range(-1))` 为空、`blocks` 为空）。`Config` 层对 `num_kvcache_blocks`
有 `0 < blocks < min_blocks` 的守卫但放过 `0`/`-1`（§7.273 第六条），
`BlockManager` 拿到的都是已经解析过的正整数，所以这条在线上不显形；但它是
"分配器的入参契约只写在调用方"的又一处证据。

**第二条：末块永不共享是硬编码的保守规则，代价是"常驻同内容块被跳过、再付一块"。**
`for i in range(seq.num_blocks - 1)`（`:150`）让长度 ≤ block_size 的 prompt
零复用，也让每次 prefill 的末块必然新分配。探针的 `readopt_cached_free` 把代价
量化了：8 token 两条序列、两块都已常驻且已释放，`can_allocate` 只认块 0
（`cached=1`），`allocate` 新取块 2，块 1 原样留在 free 队列——`free 8→6`，
本可以是 `8→7`。规则本身有理由（末块可能半满），但它没有区分"末块恰好满"
（`len % block_size == 0`，此时内容确定可共享），所以最坏情况下每条同前缀请求
多付一个块。这是 release-safety 记录里"已知浪费"，不是缺陷。

**第三条：`can_allocate` 对"常驻但已释放"的前缀收费，2 块池里会给出假性拒绝。**
`num_new_blocks` 只在 `block_id in self.used_block_ids` 时减一（`:157-158`），
而 `can_allocate` 的匹配循环对 free 里的块照样 `num_cached_blocks += 1`；
于是"前缀 KV 都在、free 只剩 1 块、请求要 2 块"时返回 -1（`cached_but_free_refusal`），
尽管那两块 KV 都还在。`_handoff_hash` 的注释（`:77-98`）把这个现象写成了
"an entry pointing at a free block charges a fresh block … and can refuse a
request that would otherwise fit"，并在**有活 twin** 时把条目改指过去；
没有活 twin 时它按设计不动（`:88-90`：释放块的 KV 是有意保留的），
所以这条拒绝依然可能发生。它的触发条件是"池恰好卡在边界"，正常调度下会被
`preempt` 兜底（`scheduler.py:111-116`），但拒绝本身不是"池真的不够"。

**第四条：`may_append` 不查 `can_append`，也不查表长，满池抛 `IndexError`、未分配时只补一块。**
`may_append`（`:203-205`）只问 `_needs_new_block`，然后 `_allocate_block()`
直接 `popleft()`；满池时 free 队列空，抛的是 `IndexError: pop from an empty deque`
（`:115`），不是拒绝。`scheduler.py:111` 用 `while not can_append(seq)` 兜住，
所以线上是"先查后写"；但 `may_append` 自己的契约里没有这条前置条件。
同一个函数在"未 `allocate` 的长序列"上只补 **1** 块：10 token、需 3 块的序列
`may_append` 后表长 1，随后 `hash_blocks` 在 `:217` 越界（`IndexError`）。
两次失败都来自"表长是唯一真相"，而表长只在 `allocate`/`may_append` 里被写。

**第五条：`hash_blocks` 完全信任 `num_cached_tokens + num_scheduled_tokens`，超表即 `IndexError`，欠表则静默 no-op。**
`start = num_cached_tokens // block_size`、`end = (num_cached_tokens + num_scheduled_tokens) // block_size`
（`:211-212`）；`num_scheduled_tokens=40` 而表只有 3 条时，`end=10`，循环在
`seq.block_table[i]` 处抛 `IndexError`（`:217`）。反过来 `start == end` 时直接
`return`（`:213`），"登记 0 个块"与"已经登记过"不可区分。10 token 的满 prefill
登记 2 块、末块 `hash=-1`/`token_ids=[]`（`hash_blocks_partial`），与第二条的
末块规则一致；`hash_blocks_incremental` 显示分块 prefill 每 4 token 加 1 条，
`num_cached_tokens` 是唯一的进度游标。

**第六条：`compute_hash` 的定义域比 `Sequence` 宽——`bool`/`float` 被 int64 视图静默截断，`2**70` 抛 `OverflowError`。**
`np.asarray(token_ids, dtype=np.int64)`（`:63`）把 `True` 与 `1.5` 都变成 `1`，
于是 `[True]`、`[1.5]`、`[1]` 三者同 hash；`[2**70]` 抛
`OverflowError: Python int too large to convert to C long`。
`Sequence` 的 `numbers.Integral` 检查（§7.271）挡住了正常路径，
但 `compute_hash` 是 `@classmethod` 的公开 API，`tests/` 只测了
`[1,2,3,4]`/`[1,2,3,5]`/带 prefix 三种合法输入
（`test_compute_hash_is_stable_and_prefix_sensitive`）。空列表与
`prefix=0` 是两个不同命名空间（`17241709254077376921` vs `3803688792395291579`），
所以 `-1` 只适合当"无前缀"哨兵。

**第七条：哈希索引的交接/回收语义是对的，但 `_handoff_hash` 是 O(num_blocks) 全表扫描且只比 hash 不比 token。**
`hash_owner_handoff` 验证了条目从块 0 改指到活 twin 块 1、被释放块保留
`hash`/`token_ids`；`hash_retract_on_recycle` 验证了无 twin 时条目保留到回收，
回收顺序 `2,3,0` 的最后一步把条目删空、块重置为 `(-1, [])`。
`_handoff_hash`（`:94-97`）的匹配条件是 `other.hash == block.hash and other.ref_count > 0`，
不看 `token_ids`；如果 xxhash64 碰撞到另一条前缀，条目会指向内容不同的块。
`can_allocate` 侧有 `self.blocks[block_id].token_ids != token_ids` 的兜底
（`:154`，`stale_index_token_mismatch` 里把 `token_ids` 改掉后 `can_allocate`
退化成 0），所以碰撞在 `can_allocate` 处会被拒；但 `_handoff_hash` 与
`allocate` 的 `hash_to_block_id[h]` 直接下标都没有这层比较。
全表扫描的代价在块数大时是每个释放块 O(num_blocks)（`_deallocate_block` 每条
释放都调一次），这是 CPU 上可接受的取舍，不是缺陷，但值得记在"块数放大后的
热点"清单里。

**第八条：`ref_count` 的下行只在 `deallocate` 里发生，共享块两次释放是安全的；但 `deallocate` 无幂等检查，靠"清表"掩盖第二次调用。**
`deallocate_shared_twice`：共享块 `refs [2,1]`，释放 owner 后 `[1,1]`、free 6、
块仍在 `used_block_ids`；两条都释放后 free 8、`used` 空、哈希条目留 2 条
（KV 仍可复用）。`misuse` 里连续两次 `deallocate` 第二次是纯 no-op，
`refs` 全 0、free 4——因为 `seq.block_table.clear()`（`:189`）让第二次循环
空转。这既是"重复释放安全"的原因，也是"调用方自己清表后再释放会漏块"的原因：
`deallocate` 没有 `assert seq.block_table` 之类的守卫，也没有"这块是否还在
`used_block_ids`"的校验。

**第九条：块账本的观测量只有四个，`kv_cache_usage` 把共享块只算一次，这是共享收益的唯一可见面。**
`prefix_share`：8 token 两条序列共享块 0，`used` 从 `{0,1}` 变 `{0,1,2}`
（三条表项、三块物理 KV 中的两块被两条序列指向），`usage 0.25→0.375`，
`free 6→5`——共享省下的是 **1 块**，`usage` 按物理块算，不按逻辑表项算。
`num_total_blocks`/`num_free_blocks`/`kv_cache_usage`/`hash_to_block_id` 之外
没有"多少块被共享"的计数器，所以"前缀缓存命中率"只能从 `hash_to_block_id`
条目数与 `num_cached_tokens` 间接推。这也是 release-safety 记录里
"CPU 上无独立观测面"的延续。

caveats:
- 全部结论来自直接构造 `BlockManager`/`Sequence`，没有经过 `Scheduler` 的
  waiting/running 队列、抢占（`scheduler.py:111-116`）与真实 prefill chunk；
  "假性拒绝"与"末块多付"在端到端里的实际频率未测；
- `hash_blocks` 的越界用例是手工改 `num_scheduled_tokens` 造出来的，正常
  调度器不会给出超表的值（`scheduler.py:96` 用 `min(...)` 夹过）；
- `num_blocks=0/-1` 的除零在 `Config` 层已被 `min_blocks` 守卫拦住
  （§7.273 第六条放过 0/-1，但 `model_runner.py:232` 会先按 RAM 预算解析成
  正整数），本轮的 0/-1 是直接调 `BlockManager` 的构造；
- `tests/test_block_manager_double_alloc_guard.py` 只有 `__pycache__` 里的
  `.pyc`、没有源文件，本轮没有把它当既有覆盖引用；
- release-safety 文档记录，未跑门禁、未改推理代码（只附带修了一处发布工具缺陷，
  见下）；本轮无 perf 变量，`perf_index` 不适用。

#### 附带修复：`mask_volatile` 先替换分支名会吃掉上一个提交的 subject

上面那张 caveat 原本写的是"未改代码"，改的原因是这一轮的全量套件第一次跑出
6 个红：`tests/test_prelease_check.py` 里 6 个 provenance 用例全部报
`stale: benchmarks/results/dashboard/index.html`，而 `prelease_publish.py --check`
在干净树上也报同一条 stale。

定位：把新渲染的 `index.html` 与仓里那份做逐字符 diff，差异只有 KPI 卡片
"当前 <branch>" 的 note 一处。渲染器把 subject 截到 46 字符
（`make_dashboard.py:1008` 的 `[:46]`），所以那一格写的是
`release: cycle 144718 prerelease snapshot (§7.` —— 而 `dashboard.json` 里记的是
完整 subject。`mask_volatile`（`prelease_publish.py:169-200`）按 provenance
逐条替换："当前提交"那条先把 `prerelease` 全局替成 `<BRANCH>`，等轮到
"仓里记的那条"时，它的截断 subject 里已经不含 `prerelease` 了，
`subject[:46]` 匹配不上，于是这一格被判定成内容差异。

这不是这一轮引入的：只要"上一个提交的 subject 里含分支名"就必现——而每个发布
提交的 subject 都是 `release: cycle <id> prerelease snapshot (§7.NNN ...)`，
所以从本轮起每一轮都会红。之前一直是绿的，是因为更早的发布提交 subject 写作
`publish cycle 142151 (§7.274 ...)`，不含分支名，恰好绕过了这个顺序问题。

修法：`mask_volatile` 改成三段式——先把**所有** provenance 的 subject 形态
（原文、截断、HTML 转义两种）替换掉，再统一替 sha，最后统一替分支名。
subject 是最长的形态，先替它才不会被更短的分支名切断。回归用例
`tests/test_prelease_check.py::test_mask_volatile_blanks_a_committed_subject_naming_the_branch`
用 `144718`/`151356` 两个真实 subject 复现：当前那条的 branch 与上一条 subject
里的 `prerelease` 同名，旧实现下断言失败、新实现下 `masked.count("<SUBJECT>") == 1`。

影响面只有发布/自检工具（`scripts/prelease_publish.py` 的 `mask_volatile`）：
它不参与推理路径，不改任何 `mini_vllm/` 模块，也不改变 `--check` 判"真 stale"
的能力——真正的内容差异仍然会被抓出来（`test_a_drifted_dashboard_is_reported_stale`
等 5 个用例一起复跑通过）。全量套件修复后是 4491 passed（比上轮多 1 个新用例）。

### 7.276 请求 schema 与采样参数构建：pydantic 的约束面、`or` 短路与 `ChatMessage.text()` 的类型缝

§7.274 记的是命令行这层"没有校验层"，这一轮看 HTTP 这层"校验层到底拦住了什么"：
`mini_vllm/server/protocol.py`（102 行，4 个请求模型 + `ChatMessage` + `Usage`）、
`server/api_server.py:167-188` 的 `_build_sampling_params` 翻译，以及
`engine/outputs.py`（45 行，4 个输出 dataclass）。全部是纯 Python：不加载模型、
不起 uvicorn，探针 `/data/home/lucasbai/dsh_output/151356/protocol/protocol_probe.py`
直接构造 pydantic 模型、调 `_build_sampling_params`、检查 dataclass 默认值
（结果在同目录 `protocol_probe.json`，90 余个观测点）。不覆盖路由层的 400/500
包封与 SSE 分帧，那些留在 caveats。

#### A. `CompletionRequest` 的字段约束：两侧各查一半，中间是 `or` 短路

| 字段 | 声明 | 实测通过 | 实测拒绝 |
|------|------|----------|----------|
| `prompt` | `str \| list[str] \| list[int] \| list[list[int]]`，必填 | `"hi"`、`[]`、`[[1,2],[3]]` | 缺省 `missing`；`None` 四条分支全报 `string_type/list_type` |
| `model` | `str \| None` | `None`、`"m"` | `123` → `string_type` |
| `max_tokens` | `int \| None, ge=1` | `1`、`"5"`→5、`True`→**1** | `0`/`-1` → `greater_than_equal`；`1.5` → `int_from_float` |
| `temperature` | `float, ge=0.0` | `0.0`、**`inf`** | `-1.0`、`nan` → `greater_than_equal` |
| `top_p` | `float, gt=0, le=1` | `1.0` | `0.0`、`1.5`、`nan`（`nan` 撞 `le` 分支） |
| `top_k` | `int = -1`，**无约束** | `-5`、`0`、`2**40` | `1.5` → `int_from_float` |
| `min_tokens` | `int, ge=0`，无上界 | `0`、`999` | `-1` |
| `repetition_penalty` | `float, gt=0` | `1.0` | `0.0`、`-2.0`、`nan` |
| `seed` | `int \| None, 0..2**63-1` | `0`、`2**63-1`、`True`→**1** | `-1`、`2**63`、`1.5` |
| `n` | `int, 1..8` | `1`、`8`、`True`→**1** | `0`、`9`、`1.5` |
| `stream` | `bool = False` | `True`、`1`、`"false"`、`"no"`→**False** | — |
| `stop` | `str \| list[str] \| None` | `"x"`、`["a","b"]`、`[]`、5000 字符 | `123`、`[1,2]`、`["a",2]` |
| `stop_token_ids` | `list[int] \| None` | `[]`、`[-5]`、`["5"]`→[5]、`[True]`→[1]、`[2**40]` | `[1.5]`、`5` |
| `stream_options` | `dict \| None` | `{}`、`{"include_usage": true}` | — |

pydantic v2 的 lax 模式把这些"整数"字段的 `bool`/数字字符串都收下：`max_tokens=True`
变成 1、`seed=True` 变成 1、`n=True` 变成 1、`stop_token_ids=["5"]` 变成 `[5]`；
`stream="no"` 变成 `False`。所以"字段类型是 int"并不等于"JSON 里必须是数字"。
`top_k` 是唯一**没有**任何 schema 约束的采样字段（`-5`、`2**40` 都过），
`min_tokens` 只有下界、没有"不得超过 `max_tokens`"的上界——两条都由
`SamplingParams` 在更下游拒（见 D 表）。`temperature` 的 `inf` 也是 schema 放行、
下游才拒。

#### B. `ChatMessage.text()`：逐 part 拼接，类型缝在 `or ""`

| `content` | `text()` | 说明 |
|-----------|----------|------|
| `"hello"` | `"hello"` | 字符串直通 |
| `None` | `""` | 空内容 |
| `[]` | `""` | 空 part 列表 |
| `[{"type":"text","text":"a"},{"text":"b"}]` | `"ab"` | `type` 缺省也算 text |
| `[{"type":"image_url","image_url":{...}}]` | `""` | 非 text 且无 `text` 字段：丢弃 |
| `[{"type":"image_url","text":"seen"}]` | **`"seen"`** | 第二个 `elif isinstance(part.get("text"), str)` 把**任意 type** 的 `text` 也拼进来 |
| `[{"type":"text","text":123}]` | **`TypeError: sequence item 0: expected str instance, int found`** | `part.get("text","") or ""` 不校验类型，`"".join` 在最后一步才炸 |
| `[{"text":123}]` | 同上 `TypeError` | `type` 缺省同样走第一分支 |
| `["raw"]` / `{"type":"text","text":"x"}` | `ValidationError` | `content` 的 part 必须是 dict |

`text()` 的契约是"把 OpenAI 的 content 拍平成文本"，但两条分支的谓词不同：
第一条 `part.get("type") in (None, "text")`，第二条只要求 `isinstance(part.get("text"), str)`。
于是 `{"type":"image_url","text":"seen"}` 这种"图片 URL + 标注文字"的 part
会被当成提示词拼进去（B 表第六行），而 `{"type":"text","text":123}` 不是
被跳过、也不是 ValidationError，而是在 `"".join` 处抛 `TypeError`——
一个 500 而不是 400。`ChatMessage` 本身对 `role` 只查 `str`（`role=1` 被拒），
`content` 的 part 形状完全没有 schema 校验（`list[dict[str, Any]]`）。

#### C. `ChatCompletionRequest`：`effective_max_tokens` 的 `or` 短路与 `messages` 的空表

| 场景 | 结果 |
|------|------|
| `max_tokens=9, max_completion_tokens=5` | `effective_max_tokens == 5`（completion 优先） |
| 只给 `max_tokens=9` | `9` |
| 只给 `max_completion_tokens=5` | `5` |
| 都不给 | `None` → `_build_sampling_params` 用 `raw or default_max_tokens` 兜底 |
| `max_completion_tokens=0` | `ValidationError`（`ge=1`） |
| `max_completion_tokens=True` | `effective_max_tokens == 1` |
| `messages=[]` | 通过；`messages` 缺失/`"hi"` 被拒 |
| `chat_template_kwargs="x"` | `dict_type`；`None`/`{}`/`{"enable_thinking":false}` 通过 |

`effective_max_tokens` 是 `self.max_completion_tokens or self.max_tokens`，
因为两边都有 `ge=1`，`0` 在 schema 层就被拒，`or` 的假值分支实际只有 `None`。
`messages=[]` 能过 schema，随后 `_render_chat_prompt` 会拼出 `"assistant: "`
（`api_server.py:161-163`）——也就是空对话会变成一个只有 assistant 前缀的提示，
不是 400。这和 `prompt=[]` 同类：schema 允许空容器，拒绝点被推给下游。

#### D. schema → `SamplingParams`：`or` 兜底、`top_k=0` 归一化、三处"schema 放行、这里才拒"

| 请求 | 构建结果 |
|------|----------|
| 全默认 | `max_tokens=128`（`None or default`）、`top_k=-1`、`stop=[]`、`stop_token_ids=[]` |
| `max_tokens=1` | `1`（`1 or 128` 走真值分支，不被兜底吞掉） |
| `top_k=0` | 归一化成 `-1`（`SamplingParams` 的语义：0 与 -1 都表示关闭） |
| `top_k=-5` | `ValueError: top_k must be -1/0 (disabled) or a positive integer` |
| `stop="END"` | `["END"]`（字符串被包成单元素列表） |
| `stop=["a","b"]` | `["a","b"]` |
| `stop` 5 条 | `ValueError: stop must contain at most 4 sequences, got 5` |
| `stop_token_ids` 129 条 | `ValueError: stop_token_ids must contain at most 128 ids, got 129` |
| `stop_token_ids` 128 条 | 通过 |
| `min_tokens=999, max_tokens=5` | `ValueError: min_tokens must be in [0, max_tokens]` |
| `temperature=inf` | `ValueError: temperature must be finite, got inf` |
| `temperature=nan` | schema 层已拒（`ge=0`） |
| `seed=2**63-1, n=8` | `ValueError: seed + n - 1 must be <= 9223372036854775807` |
| `seed=2**63-8, n=8` | 通过（`seed+n-1` 恰好等于上界） |
| `seed=2**63-1, n=1` | 通过（`check_seed_overflow` 在 `n<=1` 时直接返回） |

`_build_sampling_params`（`api_server.py:167-188`）的职责比"翻译"多一点：它是
**第二道校验**。temperature 上界、top_k 下限、stop 条数、min_tokens 与 max_tokens
的关系、`seed+n-1` 的 int64 上界，全都只在这里查，schema 里没有。这也解释了
D 表第一行 `max_tokens=None` 时 `raw or default_max_tokens` 的兜底：schema 的
`max_tokens` 是可选的，而 `SamplingParams.max_tokens` 必须有值。

#### E. `TokenizeRequest` / `DetokenizeRequest` / `Usage`：同一份"宽进"约定下的三个例外

| 模型 | 观测 |
|------|------|
| `TokenizeRequest.prompt=[1,2]` | `ValidationError`（`list[str]`，**不接受** token id） |
| `TokenizeRequest.prompt=[["a"],["b"]]` | `ValidationError`（不做嵌套） |
| `TokenizeRequest.add_special_tokens` | `1`→True、`0`→False、`"false"`→False、`"no"`→False |
| `DetokenizeRequest.tokens=["5"]` | `[5]` |
| `DetokenizeRequest.tokens=[True]` | `[1]` |
| `DetokenizeRequest.tokens=[-1]` | 通过（无词表范围检查） |
| `DetokenizeRequest.tokens=[1.5]` | `int_from_float` |
| `Usage(prompt_tokens=-1, completion_tokens=-2, total_tokens=-3)` | 通过（三个字段无约束） |
| `Usage(..., weird="x")` | **静默丢弃**：`model_dump()` 只有 3 个字段，`getattr(..., "weird")` 是 `MISSING` |

`Usage` 是这份文件里唯一**没有** `model_config = _LENIENT` 的模型（`protocol.py:99-102`），
于是它的未知字段走 pydantic 默认的 `extra="ignore"`：不报错、也不保留，
而 `CompletionRequest`/`ChatCompletionRequest`/`ChatMessage` 的未知字段会留在
`model_extra` 里（A 表末行：`presence_penalty`/`logit_bias`/`logprobs` 原样保留）。
"允许未知字段"的约定在同一个文件里出现了两种实现：四处 `_LENIENT` + 一处默认忽略。

#### F. `outputs.py` 的 dataclass：默认值、共享可变对象与 `slots` 的缺席

| 观测 | 结果 |
|------|------|
| `CompletionOutput()` | `index=0, text="", token_ids=[], finish_reason=None, delta=""` |
| 两个实例的 `token_ids` | **不共享**（`field(default_factory=list)`，`is` 为 False） |
| `UsageInfo()` | 三个 0 |
| `CompletionOutput().unexpected = 1` | 允许（dataclass 无 `slots`，可挂任意属性） |
| `StepOutput(None, 1, False)` | `TypeError: missing 1 required positional argument: 'finish_reason'` |
| `RequestOutput("id","p",[1],[...])` | `TypeError: missing 'finished'` |
| `RequestOutput(..., usage=None)` | `usage` 保持 `None` |

`CompletionOutput.token_ids` 用的是 `field(default_factory=list)`，所以默认值
不会在实例间串（F 表第二行）；`UsageInfo` 三个字段仍是位置参数、无默认以外的约束
（负值可通过，见 E 表）。`RequestOutput` 的 5 个必填字段没有默认值，
`usage` 是唯一的可选字段；`StepOutput.finish_reason` 的注释写了
`"stop" | "length" | "abort"` 三个值，但类型是 `str | None`，没有枚举校验——
`finish_reason="weird"` 会被原样带进 API 响应（探针里只检查了构造，没有发请求）。

**第一条：schema 只查"形状与一半范围"，另一半在 `_build_sampling_params`，两层的错误类型不同。**
A 表与 D 表对照：`temperature=inf`、`top_k=-5`、`min_tokens=999`、`stop` 5 条、
`stop_token_ids` 129 条、`seed+n-1` 溢出，六种情况都是 **schema 通过、构建期
`ValueError`**。schema 层的拒绝是 pydantic 的 `ValidationError`（路由层映射成 400），
构建期是裸 `ValueError`（`api_server.py` 在请求路径里捕获，映射成 400；
`tests/test_api_server.py:578-597` 正是在测这两条的"shaped 400"）。
所以"请求参数校验"实际上是两套规则、两种异常、两个位置；改其中一层不会同步另一层。

**第二条：`temperature` 的上界缺失是 schema 里唯一一个"类型对但值域漏"的浮点字段。**
`Field(default=1.0, ge=0.0)`（`protocol.py:27`）没有上界，也没有 `allow_inf_nan=False`，
所以 `inf` 通过；`nan` 只是被 `ge=0` 的假值比较"顺手"挡下（NaN 与任何数比较都为假）。
`SamplingParams` 的 `_require_finite` 才显式拒 `inf`。这意味着 `temperature=1e308`
能过 schema、在构建期通过（有限）、最终进采样器——它在数学上是"近乎 one-hot 的
均匀分布"的极端，但没有上界检查。

**第三条：`top_k` 是唯一零约束的采样字段，`0` 与 `-1` 在构建期被合并。**
A 表：`top_k=-5`/`0`/`2**40` 都过 schema；D 表：`-5` 在构建期被拒，
`0` 被归一化成 `-1`。`SamplingParams` 的注释把 `top_k==0` 定义成"关闭"，
但 schema 的默认值是 `-1`，于是同一语义有两个字面量；`top_k=2**40` 既不是
`-1`/`0` 也不是"合理的 k"，`SamplingParams` 只检查"正数"，不检查上界，
它会作为张量形状参数一路带到采样器（本机词表 151936，`top_k=2**40` 在
`torch.topk` 处可能被截断或抛错，未在本轮验证）。

**第四条：`ChatMessage.text()` 把"任意 type 里带 `text` 字符串"都拼进提示词，非字符串 `text` 抛 `TypeError`。**
B 表第六、七行：`{"type":"image_url","text":"seen"}` 返回 `"seen"`，
而 `{"type":"text","text":123}` 在 `"".join` 处抛 `TypeError`
（`protocol.py:57-59` 的 `part.get("text","") or ""` 不做类型检查）。
第二条分支 `elif isinstance(part.get("text"), str)` 本意大概是"未知 type 但有文本"，
它同时也覆盖了 `image_url` 这类本应被忽略的 part；如果客户端把图片描述放在
`text` 字段（部分 OpenAI 兼容客户端会这么做），它会被当成用户消息。

**第五条：`prompt=[]`、`messages=[]`、`stop=[]` 都被 schema 收下，空容器的拒绝点在下游或不存在。**
A 表 `prompt=[]` 通过、C 表 `messages=[]` 通过；`stop=[]` 也通过并变成
`SamplingParams(stop=[])`。`prompt=[]` 最终会在 `Sequence.__init__` 的
`prompt must contain at least one token`（§7.271）处失败，`messages=[]` 则
拼出 `"assistant: "` 正常走完（C 节）。`tests/test_api_server_empty_prompt.py`
已经专门钉住了空 prompt 的 400 形状（T1–T5），所以这一条是"已经处理过的边界"，
值得记的是它**不在 schema 层**：同一份 `prompt` 字段对 `""`、`[]`、`[[]]` 的
反应分别是 400（路由层的显式检查）、下游异常、下游异常。

**第六条：`Usage` 是唯一静默丢弃未知字段的模型，"lenient"约定在这个文件里有两种实现。**
E 表末两行：`Usage(weird="x")` 的 `model_dump()` 只有三个字段、属性不存在；
而 `CompletionRequest(presence_penalty=0.5)` 会保留 `model_extra`。
`Usage` 没有 `model_config = _LENIENT`（`protocol.py:99-102`），走 pydantic
默认的 `extra="ignore"`。对响应模型来说"忽略"是正确的（客户端不该给 Usage 加字段），
但它与同文件四处 `extra="allow"` 的注释（"OpenAI clients send plenty of parameters
we do not implement"）形成两种行为：请求模型保留未知字段、响应模型丢弃。

**第七条：`DetokenizeRequest` 的 token 只查 `int`，不查词表范围；`TokenizeRequest` 反而不收 token id。**
E 表：`tokens=["5"]`→`[5]`、`[True]`→`[1]`、`[-1]` 通过、`[1.5]` 被拒；
`TokenizeRequest(prompt=[1,2])` 被拒（只收 `str | list[str]`）。两个"token 面"
的模型方向相反：detokenize 宽进（负数、越界、布尔都进 tokenizer），
tokenize 窄进（只收文本）。`detokenize` 路由把 `tokens` 直接交给
`tokenizer.decode`，负索引在 HF tokenizer 里可能被解释成特殊 token 或抛错，
本轮没有发请求验证。

**第八条：`outputs.py` 的四个 dataclass 没有 `slots`、没有枚举、没有负值检查，契约全靠调用方。**
F 表：`CompletionOutput` 可挂任意属性、`StepOutput.finish_reason` 接受任意字符串、
`UsageInfo` 接受负数、`RequestOutput` 的五个必填字段只能位置/关键字传。
`token_ids` 用了 `default_factory`（默认值不串实例），这是四个 dataclass 里
唯一一处防御性写法；其余三个（`UsageInfo`、`StepOutput`、`RequestOutput`）
连"字段值域"都没有声明——`_emit`/`_process` 填什么就是什么。

caveats:
- 全部结论来自直接构造 pydantic 模型与 dataclass，没有起 uvicorn、没有发 HTTP 请求，
  所以"schema 拒绝 → 400 包封"的映射是按 `api_server.py` 的异常处理读出来的，
  只有 `tests/test_api_server.py:578-597` 覆盖的两条有端到端证据；
- `top_k=2**40` 与 `detokenize tokens=[-1]` 的**下游**行为（`torch.topk` /
  `tokenizer.decode`）没有验证，只验证了它们能过 schema；
- `temperature=1e308` 的采样行为未测；
- `ChatMessage.text()` 的 `TypeError` 是否真的变成 500 取决于路由层的
  `except Exception` 形状（`api_server.py` 有 typed error envelope），本轮只到
  函数边界；
- release-safety 文档记录，未跑门禁、未改推理代码（只附带修了一处发布工具缺陷，
  见下）；本轮无 perf 变量，`perf_index` 不适用。

#### 附带修复：`mask_volatile` 先替换分支名会吃掉上一个提交的 subject

上面那张 caveat 原本写的是"未改代码"，改的原因是这一轮的全量套件第一次跑出
6 个红：`tests/test_prelease_check.py` 里 6 个 provenance 用例全部报
`stale: benchmarks/results/dashboard/index.html`，而 `prelease_publish.py --check`
在干净树上也报同一条 stale。

定位：把新渲染的 `index.html` 与仓里那份做逐字符 diff，差异只有 KPI 卡片
"当前 <branch>" 的 note 一处。渲染器把 subject 截到 46 字符
（`make_dashboard.py:1008` 的 `[:46]`），所以那一格写的是
`release: cycle 144718 prerelease snapshot (§7.` —— 而 `dashboard.json` 里记的是
完整 subject。`mask_volatile`（`prelease_publish.py:169-200`）按 provenance
逐条替换："当前提交"那条先把 `prerelease` 全局替成 `<BRANCH>`，等轮到
"仓里记的那条"时，它的截断 subject 里已经不含 `prerelease` 了，
`subject[:46]` 匹配不上，于是这一格被判定成内容差异。

这不是这一轮引入的：只要"上一个提交的 subject 里含分支名"就必现——而每个发布
提交的 subject 都是 `release: cycle <id> prerelease snapshot (§7.NNN ...)`，
所以从本轮起每一轮都会红。之前一直是绿的，是因为更早的发布提交 subject 写作
`publish cycle 142151 (§7.274 ...)`，不含分支名，恰好绕过了这个顺序问题。

修法：`mask_volatile` 改成三段式——先把**所有** provenance 的 subject 形态
（原文、截断、HTML 转义两种）替换掉，再统一替 sha，最后统一替分支名。
subject 是最长的形态，先替它才不会被更短的分支名切断。回归用例
`tests/test_prelease_check.py::test_mask_volatile_blanks_a_committed_subject_naming_the_branch`
用 `144718`/`151356` 两个真实 subject 复现：当前那条的 branch 与上一条 subject
里的 `prerelease` 同名，旧实现下断言失败、新实现下 `masked.count("<SUBJECT>") == 1`。

影响面只有发布/自检工具（`scripts/prelease_publish.py` 的 `mask_volatile`）：
它不参与推理路径，不改任何 `mini_vllm/` 模块，也不改变 `--check` 判"真 stale"
的能力——真正的内容差异仍然会被抓出来（`test_a_drifted_dashboard_is_reported_stale`
等 5 个用例一起复跑通过）。全量套件修复后是 4491 passed（比上轮多 1 个新用例）。

### 7.277 平台层：环境变量的三种读法、线程数公式的平台假设、一条不可达的 CUDA 分支

§7.273 读 `Config`、§7.274 读命令行，这一轮读它们下面的 `mini_vllm/platform.py`
（267 行）：设备解析、注意力后端选择、prefill 线程数、`torch.compile` 开关、
内存探测。全是纯 Python，探针
`/data/home/lucasbai/dsh_output/160921/platform/platform_probe.py` 通过改
`os.environ`、替换 `os.cpu_count`、替换 `torch.cuda.is_available`/`torch.compile`
来观察，不加载模型、不起服务、不写仓（结果在同目录 `platform_probe.json`，
90 个观测点）。cgroup 那一半（`cgroup_memory_headroom_bytes` 的祖先遍历）
已有 `tests/test_platform_cgroup.py` 覆盖，这里只碰它的调用方。

#### A. `resolve_device`：`auto` 只认字面量，env 值原样穿过

| 输入 | 结果 | 说明 |
|------|------|------|
| `"cpu"` / `"cuda"` / `"cuda:1"` | 原样 | 显式值直通 |
| `"CUDA"` | `"CUDA"` | 只比 `lower()`，返回值不归一 |
| `"AUTO"` / `"Auto"` | `cpu` | 大小写不敏感地进 env/探测分支 |
| `"auto "` / `" auto"` | `"auto "` / `" auto"` | **不 strip**：带空格就不算 auto，原样返回给下游 |
| `""` / `None` | `cpu` | 假值当 auto 处理 |
| env `MINI_VLLM_DEVICE="cuda"` + 显式 `"auto"` | `cuda` | env 覆盖探测 |
| env `"CUDA"` | `"CUDA"` | 不做 lower，下游 `is_cuda("CUDA")` 是 `False` |
| env `" cuda"` | `" cuda"` | 空格保留，`torch.device(" cuda")` 直接是非法值 |
| env `""` | `cpu` | 空串等于未设置（四个变量里只有它这么宽容） |
| 显式 `"cpu"` + env `"cuda"` | `cpu` | 显式值优先 |
| 补丁 `torch.cuda.is_available=True`，无 env | `cuda` | 探测分支正常 |

#### B. `is_cuda`：前缀匹配、大小写敏感、`None` 恒假

| 入参 | 结果 |
|------|------|
| `"cuda"` / `"cuda:1"` / `"cuda:2"` / `torch.device("cuda")` | `True` |
| `"cudafoo"` | **`True`**（只查 `startswith("cuda")`） |
| `"CUDA"` | `False` |
| `"cpu"` / `None` | `False`（`str(None)` 是 `"None"`） |

#### C. `attention_backend`：`lower()` 只用于匹配，报错信息丢原值，空串直接炸

| 环境 | 设备 | 结果 |
|------|------|------|
| 未设置 | cpu / None | `naive` |
| `"FLASH"` / `"Flash"` | cpu / cuda | `flash`（返回值也是小写） |
| `"naive"` | cuda | `naive`（env 覆盖探测） |
| 未设置 | `"cuda"` + flash_attn 可导入 | `flash` |
| 未设置 | `"cuda"` 无 flash_attn | `naive` |
| `" flash"` | cpu | `ValueError: unknown MINI_VLLM_ATTN=' flash'` |
| `"Triton"` | cpu | `ValueError: unknown MINI_VLLM_ATTN='triton'`（原值大小写丢了） |
| `"triton"` | cpu | 同上 |
| `""` | cpu | **`ValueError: unknown MINI_VLLM_ATTN=''`**：空串既不等于 auto 也不等于两个合法值 |

#### D. `prefill_threads`：`configured` 只当哨兵，公式假设 logical = 2 × physical

本机 `os.cpu_count()=32`：wide `24`、narrow `16`。

| `configured` | wide | narrow |
|--------------|------|--------|
| 未传 | 24 | 16 |
| `1` | 24 | 16 |
| `8` | 24 | 16 |
| `0` / `-5` | 1 | 1 |

| 补丁 `os.cpu_count()` | wide | narrow |
|-----------------------|------|--------|
| `1` / `2` / `3` | 1 | 1 |
| `8` | 4 | 4 |
| `15` | 7 | 7 |
| `16` | **12** | 8 |
| `17` | 12 | 8 |
| `32` | 24 | 16 |
| `48` / `64` | 24 | 16 |
| `None`（回落 8） | 4 | 4 |

| env `MINI_VLLM_PREFILL_THREADS` | wide | narrow |
|---------------------------------|------|--------|
| `"0"` / `"-5"` | 1 | 16 |
| `" 12 "` | 12 | 16 |
| `"24"` | 24 | 16 |
| `"99"` | **99** | 16 |
| `""` | 24（回落默认） | 16 |
| `"abc"` / `"1e3"` | `ValueError: MINI_VLLM_PREFILL_THREADS='abc' is not an integer` | 16 |

#### E. `compile_enabled` / `maybe_compile`：白名单不 strip，编译失败静默回退

| 输入 | `compile_enabled()` |
|------|---------------------|
| 无 env，cpu 机 | `False` |
| 无 env，补丁 cuda 可用 | `True` |
| `"1"` / `"true"` / `"TRUE"` / `"yes"` / `"on"` | `True` |
| `" On"`（前导空格） | **`False`** |
| `"0"` / `"false"` / `""` / `"2"` / `"enable"` | `False` |

`maybe_compile`：关编译时返回**同一个函数对象**（装饰器两种写法都是 identity）；
开编译时按 `dynamic` 转给 `torch.compile`（探针里 `dynamic=False/True` 都收到对应值）；
`torch.compile` 抛异常时**静默返回原函数**，调用方拿不到任何信号。

#### F. 环境变量普查与不可达的 CUDA 分支

| 变量 | 读取位置 | 解析 | 空串 | 非法值 |
|------|----------|------|------|--------|
| `MINI_VLLM_DEVICE` | `platform.py:16` | `get`，不 strip | 当作未设置 | 任意字符串都收（`" cuda"`、`"CUDA"`） |
| `MINI_VLLM_ATTN` | `platform.py:52` | `get(..., "auto").lower()` | **报错** | `ValueError`（信息里是 lower 后的值） |
| `MINI_VLLM_PREFILL_THREADS` | `platform.py:104` | `int()` + `max(1, ·)` | 当未设置 | `ValueError`；**无上限**（99 就是 99） |
| `MINI_VLLM_COMPILE` | `platform.py:117` | `lower() in (...)` 白名单 | 当 `False`（覆盖 cuda 默认） | 静默 `False` |
| `MINI_VLLM_CGROUP_ROOT` | `platform.py:157` | 路径，`get(..., 默认)` | 空串=根目录 | 不存在则读不到、按无限制处理 |
| `MINI_VLLM_KV_MIRROR_MB` | `model_runner.py:301` | 裸 `int()` | 当未设置 | `ValueError`（栈直接冒到启动） |
| `MINI_VLLM_KV_MIRROR_MAXLEN` | `model_runner.py:304` | 裸 `int()` + `or 默认` | `int("")` → **`ValueError`**（不是 `or`） | `ValueError`；`"0"` 被 `or` 当默认 |

**第一条：`auto` 是一个"字面量协议"，不是"任意空白包裹的关键字"。**
`resolve_device("auto ")` 原样返回 `"auto "`（A 表），`MINI_VLLM_DEVICE="CUDA"`
原样返回 `"CUDA"`；下游 `is_cuda("CUDA")` 是 `False`（B 表），
于是"设了 CUDA 环境变量"在进程里表现为"当成 CPU 跑"，且没有任何一处打印警告。
只有 `""`/`None` 会被当假值重新走探测。

**第二条：`is_cuda` 是前缀匹配，`"cudafoo"` 也算 CUDA。**
`str(device).startswith("cuda")` 对 `"cuda:7"` 这种带序号的形式是对的，
但 `"cudafoo"`、`"cuda_typo"` 同样为真（B 表）；反过来 `"CUDA"` 为假。
一个函数同时是"大小写敏感"和"前缀宽松"，两种错法方向相反。

**第三条：`attention_backend` 的空串是第三种状态，而且报错信息会改写用户输入。**
`MINI_VLLM_ATTN=""` 既不是 auto 也不是合法值，直接 `ValueError`（C 表）——
同一个 `platform.py` 里 `MINI_VLLM_DEVICE=""` 被当成未设置。
`lower()` 之后才拼错误信息，`"Triton"` 的报错写的是 `'triton'`，用户按报错去搜
环境变量会搜到一个自己没设过的值。

**第四条：`prefill_threads(configured)` 的正数参数完全无效，只有 `<=0` 有意义。**
`configured=8` 和未传参的结果一模一样（D 表的第一张），只有 `0`/`-5` 被当成
"给我 1 个线程"；也就是说这个参数不是"配置的线程数"，而是一个
"用户显式要过线程吗"的哨兵。真正的 decode 线程数在 `ModelRunner` 里设置，
这个函数只负责 prefill 的宽度。

**第五条：线程公式把 `logical` 直接除以 2 当物理核数，SMT 只在 `physical>=8` 时才用。**
`logical=16 → physical=8 → wide=12`，`logical=17 → 仍 12`（`physical=8`），
`logical=32 → 24` 撞上限，`logical=8 → 4`（不加 SMT）。所以"16 核机器"与
"8 核 16 线程"在这套算法里是同一种机器，而 nproc 报 16 的容器里
`physical=8` 会把 wide 定成 12、narrow 定成 8——都低于容器真实可用的 16 个逻辑核。

**第六条：`MINI_VLLM_PREFILL_THREADS` 覆盖的是"宽"路径，且不受 24 上限约束。**
`"99"` 就是 99 线程（D 表第二张），`" 12 "` 被 `int()` 吃掉空格，`"0"`/`"-5"`
被 `max(1, ·)` 夹到 1；`wide=False` 时整条 env 路径都不读（narrow 恒为
`min(16, physical)`）。对比 `MINI_VLLM_COMPILE` 的 `" On"` 因为不 strip 而落回
`False`（E 表）：同一个文件里，一个变量容忍空白、另一个不容忍。

**第七条：`available_memory_bytes` 的 CUDA 分支不可达。**
函数体是 `if is_cuda(): free, _ = torch.cuda.mem_get_info(); ...`
（`platform.py:255`），而 `is_cuda()` 的默认参数是 `None`，`str(None)` 是
`"None"`，所以这个 `if` 恒假（B 表）——只有 `model_runner.py` 那些
`is_cuda(self.device)` 传了设备的调用点才可能为真。探针里把
`torch.cuda.mem_get_info` 换成哨兵函数后返回值仍是 `MemAvailable`
（`44863500288` 字节），说明它走的是 CPU 的 `min(MemAvailable, cgroup headroom)`。
同样的 `min` 逻辑在 F 表的三组补丁下都正确：headroom 为 `None` 时返回
`MemAvailable`，`400 < 1000` 取 400，`4000 > 1000` 取 1000。

caveats:
- 结论来自直接调函数 + 替换 `os.environ`/`os.cpu_count`/`torch.cuda.is_available`/
  `torch.compile`，没有在真 CUDA 机器上跑；`flash_attn_available` 与
  `triton_available` 的模块级缓存（`_FLASH_ATTN`/`_TRITON`）本轮直接替换函数，
  没有验证"先失败后成功"的缓存语义；
- 线程数是"函数算出多少"，不是"OpenMP 实际起了多少"；`set_num_threads` 之后的
  实际并行度需要 `torch.get_num_threads()` 才能确认，本轮没有跨进程测量；
- `MINI_VLLM_KV_MIRROR_MB`/`MAXLEN` 的非法值行为是从 `model_runner.py:301-304`
  的裸 `int()` 读出来的，没有构造 `ModelRunner` 去触发（要加载模型）；
- cgroup 祖先遍历、`memory.high` 的语义不在本轮范围内
  （`tests/test_platform_cgroup.py` 已覆盖）；
- release-safety 文档记录，未跑门禁、未改代码；本轮无 perf 变量，
  `perf_index` 不适用。

### 7.278 三个小数值层：RoPE 的越界与广播、RMSNorm 的 eps 与 dtype、embedding/LM head 的 id 与行数契约

§7.277 读的是模型下面的 `platform.py`，这一轮回到模型最底层，读三个"叶子"文件：
`mini_vllm/layers/rotary_embedding.py`（47 行）、`layers/layernorm.py`（56 行）、
`layers/embed_head.py`（77 行），合计 180 行。三个文件都是纯张量算术，探针
`/data/home/lucasbai/dsh_output/163224/layers/layers_probe.py` 用 head_size=8、
vocab=10、hidden=4 的玩具张量直接调函数，不加载 Qwen 权重、不起服务、不写仓，
75 个观测点（其中 15 个是"预期报错"路径），结果在同目录 `layers_probe.json`。
`tests/test_prefill_threads.py` 已覆盖 `wide_prefill_applies` 与线程变宽，
`tests/test_platform_cgroup.py` 覆盖 cgroup 遍历，都不在本轮范围内。

#### A. `RotaryEmbedding.__init__`：cos/sin 表的形状、dtype 与持久化

| 构造 | 观测 |
|------|------|
| `RotaryEmbedding(8, 8, 16, 10000.0)` | `cos_sin_cache` 形状 `(16, 1, 8)`，dtype `float32` |
| 同上，`state_dict()` | **空**（`persistent=False`，表不进 checkpoint） |
| 同上，`requires_grad` | `False` |
| `RotaryEmbedding(8, 4, 16, 10000.0)` | `AssertionError: partial rotary embeddings are not supported` |
| `RotaryEmbedding(2, 2, 8, 10000.0)` | 形状 `(8, 1, 2)`，即 head_size 减半、行数由 `max_position_embeddings` 决定 |
| 表的第 0 行 | 前一半 cos 全 `1.0`、后一半 sin 全 `0.0` |
| 表的第 15 行前四个 cos | `[-0.75969, 0.07074, 0.98877, 0.99989]`（频率按维度两两减半） |

#### B. `forward`：形状保持、位置索引的三种越界行为、dtype 往返

输入 `q,k` 为 4 token × 2 head × 8，位置 0..3：

| 观测 | 结果 |
|------|------|
| 输出形状 | `(4, 2, 8)` / `(4, 2, 8)`，dtype 与输入一致 |
| 与公式 `y1=x1·cos-x2·sin, y2=x2·cos+x1·sin` | 一致 |
| 位置 0 | q/k **逐位不变**（bit-identical） |
| 每个 head 的 L2 范数 | 保持（旋转是正交变换） |
| 输入 bf16 / fp16 / fp64 | 输出 bf16 / fp16 / fp64，cache 恒 fp32 |
| bf16 相对 fp32 的误差 | `0.003895`（`2^-8` 量级，即只舍入一次，不是两次 bf16 相乘） |
| 位置 15（`max_position-1`） | 正常 |
| 位置 16 | `IndexError: index 16 is out of bounds for dimension 0 with size 16` |
| 位置 **-1** | **不报错**，结果与位置 15 逐位相同 |
| 位置 -100 | `IndexError: index -100 is out of bounds ...` |
| head_size=7（奇数） | `RuntimeError: The size of tensor a (3) must match the size of tensor b (4)` |
| 2D 位置 `(2,2)` + 2 token | **静默广播**成 `(2, 2, 2, 8)`，不报错 |
| 非连续 token 轴（`big[::2]`） | 可运行，输出连续，且与 `.contiguous()` 副本结果一致 |
| int64 输入 | 输出仍是 int64，值被**截断**（见第一条） |
| 位置传 python list | 可运行（走 `__getitem__` 的高级索引） |
| `apply_rotary_emb` 单独调用 `(3,8)` | `(3, 8)` |
| cos 只有 2 行 vs 3 token | `RuntimeError: The size of tensor a (3) must match the size of tensor b (2)` |
| cos 只有 1 行 vs 3 token | 广播成功，`(3, 8)` |

#### C. `get_rope` 的 `lru_cache(maxsize=8)`

| 调用 | 观测 |
|------|------|
| 同参数两次 | 返回**同一个对象**（`a is b` 为真） |
| `base=10000`（int）与 `base=10000.0`（float） | 命中同一个 cache 项（Python 里 `10000 == 10000.0` 且 `hash` 相同） |
| `base=10000.0` vs `base=5000.0` | 两个不同对象；位置 1 的前四个 cos/sin 分别是 `[0.5403, 0.995, 0.99995, 1.0]` 与 `[0.5403, 0.99294, 0.9999, 1.0]` |
| 连续 9 组不同参数（maxsize=8） | `currsize=8`，`misses=9`；再取第 1 组时**重新构造**（`misses=10`），最早的项被淘汰 |

#### D. `RMSNorm`：eps 没有下界，输出 dtype 由 `weight` 决定

玩具 `hidden=4`，输入行 `[1,2,3,4]` 与 `[0.5,-0.5,0,2]`：

| 观测 | 结果 |
|------|------|
| 与 `x/sqrt(mean(x²)+eps)` 比较 | 一致 |
| 单位 weight，行 `[1,2,3,4]` | `[0.365148, 0.730297, 1.095445, 1.460593]` |
| 尺度不变性（`x` vs `100x`） | 一致 |
| 零向量，eps=1e-6 | 全 `0.0` |
| 零向量，**eps=0** | **全 `NaN`**（`0 × inf`） |
| eps=-1e-3，输入全 1 | `1.0005`（`rsqrt(1-1e-3)`），**不报错** |
| eps=-2.0，输入全 1 | 全 `NaN`（方差+eps 为负） |
| bf16 输入 + fp32 weight | 输出 **fp32** |
| bf16 输入 + bf16 weight | 输出 bf16 |
| `add_rms_forward` fp32 | residual 恰为 `x + residual`（新张量，非原地） |
| `add_rms_forward` bf16 | residual 回到 bf16，且等于 `(x.float()+r.float()).to(bf16)` |
| fp32 `x` + bf16 residual | residual 变 **fp32**（dtype 跟 `x` 走） |
| `forward(x, None)` vs `rms_forward(x)` | 逐位相同 |
| 1D 输入 / 空 batch `(0,4)` | `(4,)` / `(0,4)` |
| int64 输入 | 输出 fp32；bool 输入也输出 fp32 |
| hidden 8 打进 4 宽的 norm | `RuntimeError`（尺寸不匹配，但信息里不出现 "hidden_size"） |
| 默认 eps | `1e-06` |

`add_rms_forward` 的 bf16 分支是先提升到 fp32 相加、再单独把和舍回 bf16 作为新的
residual，norm 用的是**未舍入的和**；所以 residual 与 out 的 dtype 可以不同
（D 表第 11、12 行），残差流和归一化输出不是同一个精度。

#### E. `VocabParallelEmbedding` / `weight_loader`：行数查得死，列数不查

| 观测 | 结果 |
|------|------|
| tp_size=1 构造 vocab=10、dim=4 | 每分区 10 行，`vocab_range=[0,10]`，weight `(10,4)` |
| `weight.weight_loader` 属性 | 已挂上（供加载框架按参数名回调） |
| 初始 weight | `torch.empty`，不是全 0 也不是 NaN（是未初始化垃圾） |
| ids `[0,9]` | 取到第 0 行与第 9 行 |
| 重复 id `[3,3]` | 两行相同（`[12..15, 12..15]`） |
| id=10（等于 vocab） | `IndexError: index out of range in self` |
| id=-1 | 同样 `IndexError`，**不绕回最后一行** |
| float id | `RuntimeError: Expected tensor for argument #1 'indices' to have ... Long, Int` |
| 2D id `(2,2)` | 输出 `(2,2,4)`，多出一维 |
| 空 id 张量 | `(0, 4)` |
| `weight_loader` 恰好 10 行 | 首末行复制正确 |
| 11 行 / 9 行 | `ValueError: embedding table mismatch: the checkpoint has 11 rows but the model declares num_embeddings=10; ...` |
| 1D 40 元素张量 | 同一个 `ValueError`，但信息里写的是 **"40 rows"** |
| 10 行 8 列 | `RuntimeError: The size of tensor a (4) must match the size of tensor b (8)`（列数不查，落到 `copy_`） |
| bf16 源拷进 fp32 参数 | 静默按 fp32 存（`copy_` 做 dtype 转换，不报错） |

#### F. `ParallelLMHead`：prefill 只认 `cu_seqlens_q[1:]-1`，不校验它覆盖多少行

玩具 vocab=10、hidden=4，`x` 有 3 行：

| 观测 | 结果 |
|------|------|
| `bias=True` | `AssertionError: LM head bias is not supported` |
| decode（`is_prefill=False`） | `(3, 10)`，每行等于 `x @ Wᵀ` |
| prefill，`cu_seqlens_q=[0,2,3]` | `(2, 10)`，保留第 1、2 行 |
| prefill，`cu_seqlens_q=[0,3]`（单序列 3 token） | `(1, 10)`，只留第 2 行 |
| prefill，`cu_seqlens_q=[0,2]` 而 `x` 有 3 行 | `(1, 10)`，**第 2 行被静默丢掉** |
| `is_prefill=True` 但 `cu_seqlens_q=None` | `TypeError: 'NoneType' object is not subscriptable` |
| 未设 context | `(3, 10)`，等价于 decode 路径 |
| `isinstance(head, VocabParallelEmbedding)` | `True`（LM head 复用 embedding 的权重切分与 `weight_loader`） |

**第一条：RoPE 的 dtype 契约是"提升到 fp32 算、再降回输入 dtype"，代价是整型输入会被静默截断。**
`apply_rotary_emb` 在 `x.dtype is not float32` 时先 `.float()`，算完再 `.to(x.dtype)`
（`rotary_embedding.py:19-24`）。bf16 输入的相对误差是 `0.003895`，正好落在
`2^-8` 的一次舍入上，说明 cache 的 fp32 精度被完整用上了；但同一个分支对
int64 输入也照做：位置 1 的 fp32 结果是 `[-0.90, 2.69, 2.97, 3.00, 4.15, 3.28, 3.03, 3.00]`，
转回 int64 变成 `[0, 2, 2, 2, 4, 3, 3, 3]`——**负值向零取整，不是报错**。
RoPE 本来只该收浮点张量，但这里没有 dtype 断言，错用会在下游以"数值偏了"的形式出现。

**第二条：位置索引有三种行为，`-1` 是合法的"最后一个位置"。**
`self.cos_sin_cache[positions]`（`rotary_embedding.py:40`）直接用张量做下标：
`max_position` 与更远的负值抛 `IndexError`，而 `-1` 静默绕回第 15 行（B 表），
结果与位置 `max_position-1` 逐位相同。Qwen3-0.6B 的 `max_position_embeddings=40960`，
所以位置 `-1` 等价于"第 40959 个位置"的旋转角——一个错误的 `positions` 计算
如果只错成 `-1`，不会报错，只会让整段注意力悄悄错位到表尾。

**第三条：奇数 `head_size` 会在 `chunk` 处崩，构造函数只断言了 `rotary_dim == head_size`。**
`torch.chunk(7, 2)` 切成 4 和 3，`y1 = x1 * cos - x2 * sin` 两边的最后一维对不上，
报的是 `The size of tensor a (3) must match the size of tensor b (4)`（B 表）——
信息里既没有 "head_size" 也没有 "must be even"。`__init__` 里只查了
`rotary_dim == head_size`（`rotary_embedding.py:31`），偶数性没人管；
Qwen3 的 head_dim 是 128，这条对现网模型是潜在而非现实风险。

**第四条：位置张量的形状不做校验，2D 位置会静默广播成 4D 输出。**
`positions` 是 `(2,2)`、query 是 2 token 时，cache 索引得到 `(2,2,1,8)`，
per-token 轴被广播，输出变成 `(2,2,2,8)`（B 表）——不报错，只是形状错。
反过来 `apply_rotary_emb` 自身允许 cos 只有 1 行（`(1,4)` 配 3 token 广播成 `(3,8)`），
所以"正确的调用形状"没有唯一约束：少一行能跑、多一维能跑，只有"行数既不是 1 也不匹配"
才报错。上游 `prepare_prefill`/`run_model` 传的是 `(num_tokens,)`，目前靠约定而不是校验。

**第五条：cos/sin 表 `persistent=False`，`get_rope` 用 8 项 LRU 在全进程共享实例。**
表不进 `state_dict`（A 表），所以加载 checkpoint 时既不会覆盖它、也不会检查
checkpoint 里有没有对应的 rope 参数——表的正确性完全由 `head_size`/`base`/`max_position`
三个构造参数决定。`get_rope` 的 key 是这四个参数的元组，`base=10000` 与 `base=10000.0`
命中同一项（C 表），第 9 组参数会淘汰最早的（`misses` 从 9 到 10）；
因为返回的是**同一个 module 对象**，任何对返回值的原地修改（比如
`cos_sin_cache` 的 dtype 转换）会传播到所有持有者。

**第六条：`eps` 没有下界，`eps=0` 的零向量直接产出 NaN。**
`_norm` 是 `x * rsqrt(x.pow(2).mean(-1) + eps)`（`layernorm.py:12-14`）：
eps=0 且整行全零时是 `0 × inf = NaN`（D 表），eps=-1e-3 时 `rsqrt(0.999)` 给出 `1.0005`
且**完全不报错**，eps=-2.0 才因为 `rsqrt(负数)` 变 NaN。默认 `1e-6` 只是"不等于 0"，
构造函数没有 `eps > 0` 的断言，配置里写负值会一路跑到前向才以 NaN 的形式暴露。

**第七条：`RMSNorm` 的输出 dtype 由 `weight` 决定，而不是输入。**
`rms_forward` 把 `x` 提升到 fp32 归一化再降回 `x.dtype`，然后 `out * self.weight`
（`layernorm.py:33`）——这一步的 dtype 由 `weight` 定：bf16 输入 + fp32 weight 得到
**fp32 输出**（D 表）。Qwen3 权重是 bf16，所以现网是 bf16 出 bf16；
但只要某个 checkpoint 的 norm 权重是 fp32（HF 常见），这一层就会把整条残差流
悄悄升到 fp32，显存与带宽随之翻倍，且没有任何日志。

**第八条：`add_rms_forward` 的 residual 是"提升后相加再舍回"，与 out 的精度不同步。**
bf16 分支里 `total = x.float() + residual.float()`，`residual = total.to(bf16)`，
而归一化用的是**未舍入的 `total`**（`layernorm.py:42-47`）：residual 回到 bf16、
out 却按 `weight` 的 dtype 出（D 表第 11、12 行验证了 `residual_matches_promoted_sum=True`）。
fp32 `x` 配 bf16 residual 时 residual 变 fp32——dtype 跟 `x` 走，跟 `residual` 无关。
也就是说残差流和归一化输出可以长期停在不同精度上，这个"混精度残差"是设计选择，
但代码里没有一行注释说明它是有意的。

**第九条：embedding 的 id 校验完全交给 `F.embedding`，负 id 不绕回。**
`F.embedding` 对 `id == num_embeddings` 与 `id == -1` 都给
`IndexError: index out of range in self`（E 表），float id 给 `RuntimeError`，
而 2D id 会静默多出一维 `(2,2,4)`。`VocabParallelEmbedding.forward` 在
`tp_size > 1` 时才做 mask 与 `all_reduce`（`embed_head.py:49-55`），
tp=1 时是裸 `F.embedding`——越界检查、负值语义、维度语义三者都由 PyTorch 决定，
模型侧一行防御都没有。

**第十条：`weight_loader` 把行数查成硬约束，却把列数和 dtype 留给 `copy_`。**
`expected_rows = shard_size * tp_size`，不等就抛带完整解释的 `ValueError`
（`embed_head.py:35-44`，E 表第 12-13 行）。但 1D 张量会被算成 "40 rows"（信息误导），
10 行 8 列则落到 `copy_` 的尺寸错误（信息里没有 vocab/embedding_dim），
bf16 源拷进 fp32 参数是**静默转换**。行数这条防的是 §7.276 之前修过的
"截断更长词表"事故，列数与精度仍然没有同级别的检查。

**第十一条：LM head 的 prefill 选行只看 `cu_seqlens_q[1:]-1`，不校验它是否覆盖全部行。**
`last_indices = context.cu_seqlens_q[1:] - 1`（`embed_head.py:68`）：
`[0,2,3]` 从 3 行里取第 1、2 行是对的，但 `[0,2]` 配 3 行时**第 2 行被静默丢掉**
（F 表），`is_prefill=True` 而 `cu_seqlens_q=None` 直接
`TypeError: 'NoneType' object is not subscriptable`。`Context` 的两个字段
（`is_prefill` 与 `cu_seqlens_q`）没有一致性约束，`set_context` 也不校验
`cu_seqlens_q[-1] == num_tokens`；正确性依赖 `prepare_prefill` 一直传对。

caveats:
- 全部结论来自直接调函数 + 玩具张量（head_size=8、vocab=10、hidden=4），
  没有加载 Qwen3-0.6B 权重，也没有跑真实前向；`0.003895` 这个 bf16 相对误差
  是一次随机抽样的结果，换种子会在 `2^-8` 附近浮动；
- `tp_size > 1` 的分支（mask、`all_reduce`、`dist.gather`）没有触发：
  那需要 `torch.distributed` 初始化，本轮只有 tp=1；
- 没有真 CUDA 设备，`maybe_compile` 打开后的 `torch.compile` 行为不在本轮范围
  （§7.277 的 E 表覆盖了开关本身）；
- 越界/负位置/NaN 这些是"函数在玩具输入下的行为"，不是"现网会触发"；
  §7.278 只记录契约边界，没有构造端到端复现；
- release-safety 文档记录，未跑门禁、未改代码；本轮无 perf 变量，
  `perf_index` 不适用。

### 7.279 `layers/linear.py` 的解码面板：`_panel_plan` 的四个前置条件、plan 缓存的三处隐患、tp 状态的构造期快照

§7.278 读的是三个纯算术叶子文件，这一轮往上一层，读 `mini_vllm/layers/linear.py`
（237 行）与 `mini_vllm/utils/parallel.py`（25 行）：前者是"所有 Linear 共用一条
`_linear` + 一个 `_panel_plan` 决策"的分发中心，也是 `linear.py:1-109` 那 80 行注释里
全部 perf 数字的落点；后者是 tp rank/size 的唯一来源。探针
`/data/home/lucasbai/dsh_output/165817/linear/linear_probe.py` 用 in=4、out=16 的玩具
权重直接调 `_panel_plan` / `_linear` / 四个 `weight_loader`，再构造一个 tp=2 的层观察
构造期快照，不加载 Qwen 权重、不起服务、不写仓，47 个观测点（其中 4 个是预期报错路径），
结果在同目录 `linear_probe.json`。已有测试覆盖的面先划清：
`tests/test_linear_panel_dispatch_pin.py:73-120` 按字面值钉住三个常量与四条分支
（rows 9 回落、大权重 4 面板、batch-1 不走串行 GEMV），
`tests/test_linear_layout.py:93-144` 钉住真实 0.6B 形状上 rows∈{1,8} 的逐位相等、
rows 5/6/7 的容差上界，`tests/test_linear_single_row_fallthrough.py:73-99` 钉住
padded 分支与 rows=0 短路。本轮不重复这些，只补它们没钉的：**plan 缓存的键与生命周期、
面板路径的数值边界在小形状上会破、tp 快照与 shard 偏移的契约**。

#### A. `_panel_plan`：四个前置条件与两种面板数

`_panel_plan(weight, bias)`（`linear.py:32-47`）只有两个出口，`None` 或
`(n_panels, 视图, out_features)`，视图是 `weight.view(n, out/n, in).transpose(1, 2)`：

| 输入（fp32 玩具权重，in=4） | 返回 |
|------------------------------|------|
| `(16,4)` 连续，无 bias | 8 panel，`out_features=16`，视图 `(8,4,2)`，stride `[8,1,4]` |
| `(8,4)` | 8 panel，视图 `(8,4,1)`，stride `[4,1,4]`（每 panel 1 行） |
| `(24,4)` | 8 panel，视图 `(8,4,3)`，stride `[12,1,4]` |
| `(10,4)`（行数 % 8 ≠ 0） | `None` |
| `(16,4)` + bias `(16,)` | `None` |
| `(16,4)` + `bias=None` 显式 | 同第一行（`None` 与"未给"不可区分） |
| 1D `(16,)` | `None` |
| 3D `(2,8,4)` | `None` |
| 非连续 `(4,16).t()`（即 `(16,4)` 转置视图） | `None` |
| `(4,16).t().contiguous()`（回到连续 `(16,4)`） | 同第一行 |
| `(64000,1000)`，numel = 64,000,000 **恰等于**阈值 | **4** panel，视图 `(4,1000,16000)`，stride `[16000000,1,1000]` |
| `(63992,1000)`，numel = 63,992,000（差 8,000 个元素） | 8 panel，视图 `(8,1000,7999)` |
| `(65534,1000)` 超阈值但行数 % 8 ≠ 0 | `None` |
| 三个常量 | `_BMM_PANELS=8`、`_BMM_PANELS_LARGE=4`、`_LARGE_WEIGHT_ELEMS=64_000_000` |

阈值是 `>=` 且判的是 **numel**（`linear.py:41-45`），注释（`:26-28`）明确写了"用行数
做阈值的话 151,936 行不可达，第一次尝试就是这样变成静默 no-op 的"——A 表第 11/12 行
就是这条注释的实测：差 8,000 个元素（0.0125%）就从 4 面板翻到 8 面板，没有任何日志。

#### B. plan 缓存：键只有两个分量，无淘汰，且持有权重强引用

`_linear` 的缓存只有三行（`linear.py:88-95`），键是 `(weight.data_ptr(), bias is None)`：

| 观测 | 结果 |
|------|------|
| `cache=None` 连续 3 次 | 每次重算（`plan_calls=3`），无缓存 |
| `cache={}` 连续 3 次 | 只算 1 次（`plan_calls=1`），`cache_len=1` |
| 键的形状 | 2 元组：`key[0]` 是 `weight.data_ptr()`，`key[1]` 是 `bias is None`（本例 `True`） |
| 重绑 weight（两个不同 storage） | `cache_len=2`，两条各持一个 data_ptr，**没有淘汰** |
| 同 data_ptr、换 shape | 复用旧 plan → `RuntimeError: Expected size for first two dimensions of batch2 tensor to be: [8, 8] but got: [8, 4].` |
| 同一 weight 先带 bias 再不带 | `cache_len=2`，两条的 plan 分别是 `None` 与真 plan，`key[1]` 分别是 `False`/`True` |
| 重绑后旧 storage | 仍被 `entry[0]` 持有（`old_ptr` 在 `held_ptrs` 里，旧 storage 未释放） |

#### C. dispatch 与数值：面板路径"逐位相等"是形状的运气，不是保证

`_linear` 的入口判断只有两行（`linear.py:81`）：`x.dim() == 2 and 0 < x.size(0) <= 8`。
weight `(16,4)`、行数 1..10：

| rows | 路径 | 与 `F.linear` 逐位相等 | max abs diff |
|------|------|--------------------------|--------------|
| `1` | 面板 bmm | **是** | `0.0` |
| `2` / `3` / `4` / `5` / `6` / `7` | 面板 bmm | 否 | `2.38e-07` |
| `8` | 面板 bmm | 否 | `4.77e-07` |
| `9` / `10` | `F.linear`（超出 `<=8`） | 是 | `0.0` |

其余 dispatch 观测：

| 观测 | 结果 |
|------|------|
| `rows=0` | `F.linear`，输出 `(0,16)` |
| 3D `(2,3,4)`（prefill 形状） | `F.linear`，逐位相等 |
| weight `(10,4)`（行数 % 8 ≠ 0）+ rows=1 | **padded 路径**：与单行 `F.linear` 不等（`1.19e-07`），与两行 `F.linear` 的第 0 行**逐位相等** |
| 同上，rows=3 | 走 direct，逐位相等 |
| weight `(16,4)` + bias，rows=3 | direct（bias 关掉面板分支），逐位相等 |
| 非连续 weight，rows=3 | direct，逐位相等 |
| 非连续 `x`（`base[::2]`，stride 2），rows=3 | **仍走面板 bmm**，与 contiguous 副本的 `F.linear` 差 `2.38e-07` |
| 面板输出 vs 手写 8 段 `bmm` 再拼 | 逐位相等（`linear.py:99-101` 的列序注释正确） |
| bf16 weight，rows=2 | 仍走面板，与 `F.linear` 差 `0.0`（bf16 太粗，舍入被吃掉） |
| `in_features=1`，rows=1 | 可运行，`(1,16)` |
| `out[:rows]`（rows ≤ 8） | no-op（输出本来就是 8 行） |

C 表第一段和第 2 段是同一个机制的两面：`_linear` 的返回值**不是** `F.linear` 的
逐位复本，而 `tests/test_linear_layout.py:104` 之所以能钉"rows 1/8 逐位相等"，
是因为在 `[4096,1024]`、`[151936,1024]` 这些形状上 N 足够大、两条路径落进同一个
累加序；把 N 缩到 2（本轮的玩具面板）就立刻露出 `2.38e-07`/`4.77e-07`。
换句话说，"面板不改 logits"这条 v010/v011 的论据是**形状特定的实测结论**，
不是路径的不变量——这一点在 §7.251 那一轮的分支保护里没有写。

#### D. tp 状态：模块全局 + 构造期快照，没有"重建"入口

| 观测 | 结果 |
|------|------|
| 默认（`parallel.py:10-11`） | `(0, 1)` |
| `init_parallel_state(1, 2)` | `(1, 2)`；传 `"1", "2"` 被 `int()` 强转；恢复 `(0,1)` 后读回 `(0,1)` |
| tp=2 时构造层，再 reset 到 tp=1 | `get_tp_size()` 已是 1，但 `layer.tp_size` 仍是 **2**，weight 按 2 切（`(8,4)`） |
| `divide(16,4)` | `4` |
| `divide(10,3)` | `AssertionError: 10 not divisible by 3` |
| QKV 的 head 数 | 在 `super().__init__` **之前**用 `get_tp_size()` 算（`linear.py:194-199`） |

`LinearBase.__init__` 把 rank/size 存进 `self.tp_rank`/`self.tp_size`（`linear.py:124-125`），
此后 `weight_loader`（`:156-161`、`:174-180`、`:202-216`、`:223-231`）与 `forward`
（`:149`、`:164`、`:234`）全程用这两个快照，TP 状态在进程内是"只读一次"的。
唯一设置点是 `model_runner.py:88`，在构建模型之前调用——顺序反了不报错，
层会永久按 tp=1 切分。

#### E. 四个 `weight_loader` 的 shard 偏移（tp=1 下实测）

| 层 | 载入后的布局 |
|----|--------------|
| `ColumnParallelLinear(4,16)` 载入 `(16,4)` | 整表：首行 `[0,1,2,3]`，末行 `[60,61,62,63]` |
| `RowParallelLinear(16,4)` 载入 | weight `(4,16)`，bias `(4,)` = `[0,1,2,3]` |
| `RowParallelLinear` 的 bias | 1D 参数直接 `copy_`（`:225-227`），各 rank 都是全量复本 |
| `MergedColumnParallelLinear([4,8])` | `output_size=12`；shard 0 落 0-3 行，shard 1 落 4-11 行 |
| 同上，`loaded_shard_id=2` | `IndexError: list index out of range`（没有范围断言） |
| `QKVParallelLinear(4,2,4,2)` | weight `(16,4)`；q 0-7、k 8-11、v 12-15 |
| 同上，省略 kv heads | `num_kv_heads=4`，weight `(24,4)` |
| 同上，`loaded_shard_id="qk"` | `AssertionError:`（**空信息**，`:204`） |
| MergedColumn 的两套切分 | 偏移用 `sum(output_sizes[:id]) // tp_size`（`:176`），数据用 `chunk(tp_size, tp_dim)[tp_rank]`（`:179`） |

#### F. `LinearBase` 的参数注册

| 观测 | 结果 |
|------|------|
| `bias=False` | `register_parameter("bias", None)`（`:132`），`named_parameters()` 里没有 bias |
| `bias=True` | bias `(16,)` |
| `weight.weight_loader` | 挂在**参数对象**上（`:127`），不在 module 上 |
| `LinearBase(...).forward(x)` | `NotImplementedError`（基类可实例化） |
| `_linear_cache` | 每个 module 一个 `{}`（`:123`），三处 forward 都传它（`:149`/`:164`/`:234`） |

**第一条：`_panel_plan` 的四个前置条件里，只有"行数 % 8"是取整条件，其余三个是类型/布局条件。**
`bias is not None`、`dim != 2`、`not is_contiguous()`、`size(0) % 8 != 0`（`linear.py:34-39`）。
A 表里 `(8,4)`→每 panel 1 行、`(24,4)`→每 panel 3 行，说明"8 面板"是把**输出维**
尽可能均分，不是把 batch 分块；`rows` 与 `n_panels` 是两个无关的量（`bmm` 的第一维是
`x.expand(n_panels, -1, -1)` 复制出来的），这也是 `linear.py:60-65` 说"每个 panel 是
独立 GEMM"的意思。

**第二条：面板视图是零拷贝，`transpose(1,2)` 让 stride 变成 `[8,1,4]`，`bmm` 接受它。**
A 表第 1 行的 stride 就是证据：`weight.view(8,2,4).transpose(1,2)` 没有任何 copy，
`out_features` 也原样返回。C 表"面板输出 vs 手写 8 段 bmm"逐位相等，验证
`linear.py:99-101` 的 `transpose(0,1).reshape(rows, out_features)` 列序拼接正确
（面板 c 持有列 `c*panels .. (c+1)*panels-1`）。

**第三条：阈值判的是 numel 且是 `>=`，边界上差 8,000 个元素就换面板数。**
A 表第 11/12 行：`(64000,1000)` 恰好 64,000,000 走 4 面板，`(63992,1000)` 走 8 面板，
两者都还能整除 8，所以只有 numel 这一个判据在动。注释（`:22-27`）记录了 4 面板的
收益（8 面板 78 MB 只有 ~34 GB/s，4 面板 155 MB 到 ~52 GB/s），但阈值两侧都没有
日志、没有断点——一个略小于阈值的 head 会静默退回 8 面板，这在 §7.224 的 perf 曲线里
只会表现为"这一步慢了一点"。

**第四条：`bias is None` 写在键里是死分量，同一 weight 的两种调用留下两条 entry。**
因为 `_panel_plan` 在 `bias is not None` 时**恒**返回 `None`（`:35`），键的第二个分量
只可能是 `True`（能产生真 plan 的那条）——B 表"先带 bias 再不带"留下
`cache_len=2`、`plans=[True, False]`、`keys=[False, True]` 正是这个冗余的证据。
`False` 那条 entry 永远只会被"带 bias 的调用"命中，缓存里存的是 `(weight, None)`，
即一个纯占位；功能上无害，但它让"缓存大小 = 见过的 weight 数"这个直觉在
`RowParallelLinear`（rank 0 带 bias、其他 rank 不带）上不成立。

**第五条：键不含 shape 与 dtype，同 data_ptr 换 shape 会复用旧 plan 并崩在 bmm 里。**
B 表第 5 行：同一个 storage 先以 `(16,4)` 建 plan，再以 `(8,4)` 的形状喂进去，
拿到的还是 8 面板 `(8,4,2)` 的视图，`bmm` 直接
`RuntimeError: Expected size for first two dimensions of batch2 tensor to be: [8, 8] but got: [8, 4]`。
这不是理论风险：`weight_loader` 全部用 `param.data.copy_`（`:146`、`:161`、`:180`、
`:216`、`:226`/`:231`）就是为了保住 data_ptr，而 `embed_head.py` 的 tied LM head 会在
加载后**重绑**权重（注释 `:85-87` 自己写了这一点），那时 data_ptr 变、plan 重算，
缓存里却多一条旧 entry。

**第六条：缓存无淘汰且 `entry[0]` 持有权重强引用，重绑后旧 storage 不释放。**
B 表最后一行：重绑后 `cache_len=2`，`held_ptrs` 里仍有旧 `data_ptr`，旧 storage
（本例 256 B）没有被回收。`_linear_cache` 是 per-module 的普通 dict（`:123`），
生命周期跟 module 一样长；对 622 MB 的 `[151936,1024]` head 来说，一次
"换成新的 LM head"就是一次 622 MB 的静默留存，而代码里没有任何 `clear()` 或弱引用。

**第七条：面板路径与 `F.linear` 不逐位相等，小 N 时差 2.38e-07 / 4.77e-07。**
C 表第一段：只有 rows=1 逐位相等，rows=2..7 差 `2.38e-07`、rows=8 差 `4.77e-07`；
direct 路径（rows 9/10）则严格相等。同样，padded 分支在 rows=1 上给出 `1.19e-07`
（C 表第 3 行），而 `tests/test_linear_single_row_fallthrough.py` 的注释
（`:20-22`）也承认"value-preserving but not bit-exact"。所以 `tests/test_linear_layout.py:104`
在真实形状上钉住的"rows 1/8 逐位相等"是 **N 足够大时的实测巧合**：N=2 的玩具面板
立刻破坏它。这条要写下来的原因很实际——任何"面板路径不可能改变 logits"的推理
都是错的，正确的说法是"在 0.6B 的四个 gated 形状上实测没变"。

**第八条：非连续的 `x` 仍然走 `bmm`，dispatch 只看 `dim()==2` 与行数。**
C 表"非连续 x"一行：`base[::2]`（stride 2）在 rows=3 时依旧进面板分支，
`bmm` 接受这个 layout，结果与 `.contiguous()` 副本的 `F.linear` 差 `2.38e-07`。
反过来非连续 **weight** 会退回 direct（A 表第 9 行），因为视图不能再切面板。
入口的 `0 < x.size(0)` 也解释了 rows=0 为什么走 `F.linear`——空 batch 不配面板。

**第九条：tp 状态是"构造期快照 + 模块全局"，顺序错了不报错。**
D 表第 3 行：tp=2 时建的层在 reset 回 tp=1 之后仍是 `tp_size=2`、weight 仍是 `(8,4)`。
`init_parallel_state`（`parallel.py:15-18`）只有 int 强转、没有"已初始化则拒绝"的守卫，
`LinearBase.__init__`（`:124-125`）每次构造都读一次，`QKVParallelLinear`
（`:194-199`）甚至在 `super().__init__` 之前读 `get_tp_size()` 算 head 数。
`model_runner.py:88` 是唯一的正确调用点；如果哪天有人先 `build_model()` 再设 tp，
模型会按 tp=1 建好并安静地跑，唯一的迹象是权重形状不对——而 `weight_loader` 的
`narrow`/`copy_` 在 tp=1 下形状自洽，不会抛。

**第十条：只有 `divide` 有断言，`chunk` 那条路没有。**
D 表 `divide(10,3)` → `AssertionError: 10 not divisible by 3`（带信息）。
但 `MergedColumnParallelLinear` 与 `QKVParallelLinear` 的装载都写
`loaded_weight.chunk(tp_size, tp_dim)[self.tp_rank]`（`:179`、`:215`）：`chunk` 在
不可整除时返回**少于 tp_size 个块**，越界抛的是 `IndexError`（信息里没有层名、
没有 shape、没有 tp_size），而不是 `divide` 那种可读断言。E 表最后一行同时说明
MergedColumn 有两套独立的切分公式（偏移用 `sum//tp`、数据用 `chunk[tp_rank]`），
一旦 `output_sizes` 某一项不能被 tp 整除，两者会错位。

**第十一条：shard 越界的三种报错信息质量差三个量级。**
E 表：`MergedColumn` 的 `shard_id=2` → `IndexError: list index out of range`（无上下文）；
`QKV` 的 `"qk"` → `AssertionError:`（**空信息**，`linear.py:204` 的 assert 没写 message）；
而 `embed_head.py:35-44` 的 `weight_loader` 是带完整解释的长 `ValueError`（§7.278 第十条）。
同一个仓里三套风格，排障时差距是"看日志能否定位"与"必须读源码"的区别。

**第十二条：`LinearBase` 可实例化但 `forward` 抽象，`_linear_cache` 在基类就建好。**
F 表：`bias=False` 走 `register_parameter("bias", None)`（`:132`），`weight_loader`
挂在参数上（`:127`），所以外部加载器只要拿到 `param` 就能调；基类的 `forward`
直接 `NotImplementedError`（`:137-138`），`_linear_cache = {}`（`:123`）在基类初始化，
四个子类都复用它。这意味着任何新 Linear 子类只要忘了传 `self._linear_cache`，
面板路径就退化成"每次重算 plan"，功能正确但每步多一次 `_panel_plan`
（B 表第 1 行），没有任何报警。

caveats:
- 全部结论来自直接调函数 + 玩具张量（in=4、out=16、head_size 不参与），
  没有加载 Qwen3-0.6B 权重、没有跑真实前向；`2.38e-07`/`4.77e-07`/`1.19e-07`
  是特定随机权重的一次抽样，换种子会在同量级浮动，不构成误差上界；
- 第 7 条只说明"这两条路径在小 N 上不逐位相等"，**没有**测量这对 12 条
  accuracy 用例或 B8 曲线的实际影响；`tests/test_linear_layout.py` 在真实形状上的
  逐位相等本轮没有重跑（它属全量套件）；
- tp>1 的 `forward`（`RowParallelLinear` 的 `dist.all_reduce`，`:235-236`）与前向
  数值没有触发：那需要 `torch.distributed` 进程组。第 9 条是"构造期快照"的
  代码推导 + D 表实测（快照不回写），不是 tp=2 端到端跑通；第 4 条提到的
  "rank 0 带 bias / 其他 rank 不带"也只观测到 tp=1 下的 dispatch 差异
  （C 表 bias 一行），没有两个 rank 的实际数值对比；
- 大权重只测了 `_panel_plan` 返回的视图形状（`(64000,1000)`、`(63992,1000)`），
  没有对这一尺寸真的做 `bmm`；`linear.py:22-27`、`:60-76` 里的耗时/带宽数字
  都是历史测量，本轮没有重测；
- `MergedColumnParallelLinear`/`QKVParallelLinear` 的 `chunk` 不可整除行为
  （第十条）是按 `torch.chunk` 语义推的，本轮没有构造不可整除的 `output_sizes`
  （tp=1 下 `divide` 会先拦住 `__init__`，要绕过得手工构造）；
- release-safety 文档记录，未跑门禁、未改代码；本轮无 perf 变量，
  `perf_index` 不适用。

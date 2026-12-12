# 未合并分支清单（只读盘点）

契约要求失败/未裁决的轮次保留分支（`TEAM_PROTOCOL.md`：不删分支），所以
`refs/heads/bench-dev-improved-*` 一路累积。本文件是这些分支的唯一清点口径，
数据由 `benchmarks/results/gates/090007/branch_inventory.py` 生成（只读 `git`
plumbing + `benchmarks/ledger/*.json`，约 31 s 可复跑）。

盘点时间 2026-12-03 09:01，基线 `prerelease` = `fc7a552`。

## 1. 总量

| 项 | 数 |
| --- | --- |
| 本地 head 总数 | 357 |
| 本地分支（357 扣除 `main`/`prerelease`；含非周期分支，见下） | 355 |
| 其中：仍带**未落地代码改动**（`git cherry` patch-id 判定） | 83 |
| 其中：只剩未落地的台账/证据提交 | 33 |
| 其中：补丁已进 `prerelease`（只是 sha 不同） | 239 |
| 参考：真是周期分支 `bench-dev-improved-*` 的条数（纯周期口径） | 353 |

"未落地"用 `git cherry prerelease <branch>` 判定，即按 patch-id 比较，
所以 cherry-pick 过来的同一改动会算作已落地——这正是本仓库的落地方式
（开发分支 → `prelease_publish.py`，脚本实为 `scripts/prelease_publish.py`）。

355 条里 353 条是 `bench-dev-improved-*`，另两条不是周期分支：
`attn-kv-015004-backup`（带 1 个未落地代码提交）和 `dash-live-cycles`（已落地）。
所以三行"其中"是**这 355 条**的划分，不是纯周期分支的划分：83 里的非周期分支就是
`attn-kv-015004-backup`（纯周期分支口径 82），239 里含 `dash-live-cycles`
（纯周期口径 238），只有 33 完全落在周期分支内。摘掉这两条后是 82+33+238=353，
与表末"纯周期口径"那一行一致。（`git` 侧逐条核对 `gates/090007/branch_inventory.json`
的 `branches` 355 条：`has_code` 83、`unlanded_commits>0` 且无代码 33、其余 239。）

这也解释了 `BRANCH_TRIAGE.md` 为什么写 82：那一份（`093001`）只数周期分支，
82 与 83 不是同一集合的两种说法，差的正是这条 backup 分支。

## 2. 台账侧

| `kind` | 行数 |
| --- | --- |
| `no_gate` | 236 |
| `gate_comparison` | 53 |
| 未填（早期行） | 59 |

| `decision` | 行数 |
| --- | --- |
| `rejected` | 327 |
| `accepted` | 11 |
| `inconclusive` | 9 |
| `timeout` | 1 |

两张表都是**快照**，不是今天的行数：它们是 `090007` 盘点（2026-12-03 09:01，基线
`fc7a552`）时的台账，截止到按 `created_at` 排序的第 348 行 `085003`
（2026-12-03T08:50:49+0800），下一行是 09:17 的 `090007`。快照自洽：
236+53+59=348 与 327+11+9+1=348，且与 `gates/090007/branch_inventory.json` 的
`ledger_kinds`/`ledger_decisions` 逐项相同。之后每个周期都在追加，到 `190004-r2`
（2026-12-06 19:02）已是 750 行：`no_gate` 631、`gate_comparison` 60、未填 59
（合计 750）；`rejected` 718、`accepted` 11、`inconclusive` 9、`timeout` 12
（合计 750）。**读这两张表时按快照读**——特别是 `timeout` 已从 1 涨到 12，
`rejected` 已翻倍到 718，别把 327 当成今天的拒绝数。

## 3. 有真实测值的门禁轮（81 次）按 `perf_index` 分档

| 档 | 次数 |
| --- | --- |
| `>=1.03`（当时的 bar，仍被别的规则拒掉） | 27 |
| `[1.00,1.01)` | 13 |
| `<1.00` | 26 |
| `[1.01,1.02)` | 9 |
| `[1.02,1.03)`（E 的 bar 才够得着） | 6 |

注意：`>=1.03` 那 27 次里 12 次是**线程加宽**类（`prefill-*`、
`runtime-threads-*`、`thd-*`），它们是"清过 bar、被 decode 底线或 CV 上限
拒掉"的历史形态。**线程数/亲和性已经是测死的杠杆**（`CLOSED_DOORS.md`
BC1-E6/E7），这批分支不得当作"可捞回的工作"重新提交。

## 4. 结论

- 分支不是垃圾堆也不是待办队列：**355 个分支里只有 83 个还带代码**；余下 272 个再分两类——
  239 个的补丁已经在 `prerelease` 里（分支只是保留了当时的 sha），另 33 个还有未落地的 commit
  但只动 `benchmarks/`、`tests/`、`docs/`、`scripts/` 这些记账文件，没有引擎代码。
  83 + 33 + 239 = 355：`branch_inventory.json` 的 `n_cycle_branches=355`、`branches_with_code=83`，
  且 `has_code=false` 且 `unlanded_commits=0` 的正好 239 个——只写「其余 239 个」会漏掉那 33 个。
- `[1.02,1.03)` 这一档 4 次里，**1 次是 A/A 空跑**（`aa-105009` 读到 1.029，
  见 `PROPOSAL_GATE_CALIBRATION.md` §2.10——该节只有 2.10，没有 2.10C 子节），真实候选只有 3 次：`053641`
  1.0237、`170725` 1.0278、`200739` 1.0274（后两次还另带
  `candidate_worktree_dirty`）。这量化了校准争论里"降 bar 能捞回多少"：
  **个位数轮次，不是一批**。
- 剩下 `[1.02,1.03)` 的 2 次与全部 `>=1.03` 被拒轮次，失败原因都在
  CV 上限 / decode 底线 / 工作区脏，**加轮次（E/H）修不了这些**；见
  `docs/PROPOSAL_GATE_CALIBRATION.md` §2.10 的实测（CV 触顶率对轮数免疫——该文没有
  §2.11 节，编号到 §2.10 为止；此前这行写的是 §2.11，指向一个不存在的节）。

## 5. 复跑

```bash
python benchmarks/results/gates/090007/branch_inventory.py
# -> benchmarks/results/gates/090007/branch_inventory.json
```

JSON 里 `branches[]` 是逐分支明细（tip sha / 日期 / ahead / 未落地提交数与
文件 / 是否有代码 / 对应台账行），`branches_with_code[]` 是那 83 个。
本文件只做清点，不删除、不重命名任何分支。

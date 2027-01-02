# 提案（草案，不生效）：同一补丁重抽 12 次，判决翻 12 次

状态：**DRAFT**。本文件不改阈值、不改判定。它把档案里一件可以直接数出来的事写清楚：
**候选补丁内容相同、基线在动的情况下，accept/reject 不可复现**，而 bind 的不是
`perf_index >= 1.03` 这条 bar。

## 1. 证据：scoped prefill widen 的 12 次重抽

台账里最干净的族是 scoped prefill widen（补丁集 `b454f53+80d7a17`）。其中 4 次
（`011837`、`013045`、`014232`、`010202`）明确记录"tree identical to 56058ae, no new
construction"，即**没有新构造，补丁内容与上一次完全相同**。

| run_id | `perf_index` | 判决 | 台账给出的否决理由 |
| --- | --- | --- | --- |
| `091641` | **1.1659** | **accepted** | — |
| `011837` | 1.1006 | rejected | `decode_b8.baseline.ttft_cv=0.082>0.08` |
| `033005` | 1.0995 | **accepted** | — |
| `030001` | 1.0795 | rejected | `decode_b8.baseline.ttft_cv=0.082`、`decode_b8.candidate.ttft_cv=0.094` |
| `014232` | 1.0717 | rejected | `decode_b1.candidate.primary_tok_s_cv=0.101`、`decode_b1.candidate.ttft_cv=0.081`、`prefill_512.baseline.primary_tok_s_cv=0.089`、`prefill_512.baseline.ttft_cv=0.086` |
| `013045` | 1.0694 | rejected | `decode_b8.candidate.ttft_cv=0.091`、`prefill_512.baseline.primary_tok_s_cv=0.092`、`prefill_512.baseline.ttft_cv=0.084`、`decode_b8_regressed:0.980` |
| `010202` | 1.0529 | rejected | `decode_b8.candidate.ttft_cv=0.092`、`prefill_512.baseline.primary_tok_s_cv=0.088`、`decode_b1_regressed:0.948`、`decode_b8_regressed:0.973` |
| `004224` | 1.0672 | rejected | `decode_b8.candidate.ttft_cv=0.118`、`prefill_512.baseline.primary_tok_s_cv=0.090`、`decode_b1_regressed:0.960` |
| `001005` | 1.0594 | rejected | `decode_b1.baseline.ttft_cv=0.098`、`decode_b1_regressed:0.977`、`decode_b8_regressed:0.952` |
| `003246` | 1.0507 | rejected | **仅** `decode_b8_regressed:0.975`（零 CV 触顶） |
| `010008` | 1.0913 | inconclusive | 轮间不一致 + CV |
| `031012`（时间在 `030001` 之后） | 1.0994 | rejected | 基线臂 CV（`decode_b1.baseline.primary_tok_s_cv=0.080`、`prefill_512.baseline.primary_tok_s_cv=0.091`、`prefill_512.baseline.ttft_cv=0.084`） |

表里的「否决理由」列逐字抄自该 run 台账行的 `failure_reasons`（`benchmarks/ledger/<run>.json`），
`perf_index` 与判决同源、取 4 位小数。2026-12-06 的一次复核按行重读了这 12 行：`004224`
原写的 `decode_b8_regressed` 在台账里并不存在（实际是 `decode_b1_regressed:0.960`），
`031012` 原标成「`030001` 之前」而它的 `created_at`（`03:16:19`）在 `030001`（`03:07:37`）
之后、括号里的 `decode_b8.baseline.ttft_cv` 也不属于该行（该行是 `decode_b1` 与
`prefill_512` 的基线臂 CV）；两处已按台账改正，其余 10 行的 `perf_index`、判决与理由逐项对得上。

四个可以直接读出来的事实：

1. **12 次重抽全部清过 1.03 bar**（最低 1.0507），`perf_index` 落在 1.0507–1.1659，
   中位数约 1.08；**12 次里 2 accepted / 9 rejected / 1 inconclusive**。
2. **没有一次否决写的是 "bar 没过"**：全部是 `ttft_cv` 触顶、`primary_tok_s_cv` 触顶，
   或候选不针对的 case 上的 `*_regressed` 点估计地板。
3. **基线臂参与否决**：`011837` 的唯一理由是 `decode_b8.**baseline**.ttft_cv=0.082`，
   台账原文已经写明"a metric not scored for that case"；`030001`、`001005`、`021313`
   同样带基线臂 CV。候选代码不可能改变基线臂的排队抖动。
4. **同一个数在不同次重抽里跨过阈值**：`decode_b8.baseline.ttft_cv` 在 12 次里读到
   0.082（否）、0.083（否）、0.095（否），而接受的那两次读到的值低于 0.08。CV 本身是
   二阶量，估计误差比它判的对象还大。

## 1.1 一个必须先说清楚的反面结果：树对象级的"同树"并不存在

`same_tree_draws.py` 把 53 个真跑过门禁的候选分支按 `git rev-parse <branch>^{tree}`
分组：**53 个互不相同的树，0 组重复**。也就是说，档案里**没有**两次门禁测的是
bit-identical 的树——每次"重抽"都因为基线前进而 rebase 出新的 tree oid，补丁内容相同但
树不同。

所以本文的"同一补丁"是**补丁内容级**的（台账自述 + 相同 hunk 集），不是对象级证明。
这正是 `docs/BRANCH_TRIAGE.md` 用 `git cherry`/patch-id 做的判定，也是这里唯一能做的判定。
**如果读者要对象级证据，答案是"没有"**——这一点必须写在提案里，不能含糊。

## 2. 为什么这件事比 bar 的松紧更重要

`docs/PROPOSAL_GATE_CALIBRATION.md` 的 E/H 争论的是 bar 放 1.02 还是 1.03、跑 8 轮还是
16 轮。上表说明：**bar 从来没有 bind**（12/12 清过），bind 的是两条辅助规则：

- **CV 上限，且常常在基线臂上**。`094005` 已量到 CV 触顶全部由 `ttft_cv` 引发，8 次纯
  TTFT 触顶全部只在基线臂；`095007` 的族表里再现了同一模式。
- **per-case 点估计地板**：`decode_b1_regressed:0.948`、`decode_b8_regressed:0.952`…
  一个 case 的比值 0.948 与 0.98 之间没有统计判据，而同一批样本的池化 CV 可以到 0.10
  （`010008` 的 `decode_b8.baseline.primary_tok_s_cv=0.100`）。**用 CV 0.10 的样本判
  0.98 的地板，等于拿噪声判刑。**

结果：一个 prefill 真提速 5–25% 的候选（`011837` 记 prefill 1.2484/1.2255）会被
"基线臂 TTFT 抖了 0.002"或"decode 臂这次低 2%"反复判死，台账理由写 `rejected`，
`perf_index` 写在旁边但没人读。

## 3. 提议（三条，都是记账/判据定义，不碰 bar）

> **A. 基线臂的 CV 触顶不得否决候选。** 全部超限单元在 `baseline` 臂时记
> `inconclusive:baseline_dispersion`，允许重抽一次（与 `PROPOSAL_CV_DECOMPOSITION.md`
> 规则 A 合并实施；该文件有 094005 的字段级证据）。
>
> **B. per-case 地板要带"这次测得出这个差吗"的门。** 从点估计 `ratio < floor` 改成
> 成对样本是否支持该结论（bootstrap 下界，或要求该 case 的 CV 低于可判性阈值才启用点
> 估计地板）。理由是上表的 0.975 / 0.952 都出现在 CV 0.08–0.10 的抽样上。
>
> **C. 台账记"同补丁重抽"的次数**，并把同补丁的 accept 比例作为仪器可复现性指标与
> `perf_index` 并列展示。上表这个指标是 2/12。

三条都不改 `perf_index` 定义、不改 1.03、不改 `--max-cv 0.08` 的数值。

## 4. 反例与局限

1. **"同补丁"依赖台账自述**，见 §1.1：对象级同树不存在，因此严格说这是"同一杠杆族 +
   4 次自述同树"的重抽，不是 12 次 bit-identical。
2. **地板确实抓到过真回归**：`045010` 记录 decode 线程加宽在位 −8%（0.9206），是地板
   拦住的。提议 B 不是删地板，而是要求地板先证明自己这次测得出。
3. **高 `perf_index` 不等于该落地**：widen 族的高 pi 里既有真实 prefill 收益，也有门禁
   配置与真实服务配置的差异（`cd#16` 在位 0.9206 即反例）。本文只说**判决不可复现**。
4. 结论不新：`PROPOSAL_GATE_CALIBRATION.md` §2 已从 CV 废品率角度说过"30% 的抽样与轮数
   无关地死掉"。本文的新内容是把**同一补丁被反复判死**的实例列出来，并把 bind 的东西
   从"bar"改成"基线臂 CV + 点估计地板"，外加 §1.1 这个反面结果。

## 5. 若要生效需要什么

人类批准 A/B/C + 在 `docs/CYCLE_RUNBOOK.md` 增加"同补丁重抽"记账要求；B 需要定义
"可判性阈值"的具体数值（新增阈值，必须单独批准，本文件不给建议值）。

## 6. 复跑

```bash
python benchmarks/results/gates/095007/same_tree_draws.py   # 树对象级分组（0 组重复）
python benchmarks/results/gates/095007/chain_audit.py       # 版本链的树是否还在 HEAD
```

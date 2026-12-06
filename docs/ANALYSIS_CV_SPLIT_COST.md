# 按字段拆 CV 的收益，正好等于它的代价：同码 `111224` 会在 1.0316 被放行

上一轮（`ANALYSIS_CV_FIELD_ATTRIBUTION.md`）数出：6 次同码 A/A 拒绝里有 4 次只因为
`decode_b1 / baseline / ttft` 越界，而该字段不进 `perf_index`（`run_gate.py:451`：decode 用
`primary_tok_s`，只有 prefill 用 ttft）。按字段拆 CV 会把接受率从 45.5% 抬到 81.8%。
但放宽规则在回放里是要还的——本轮把 **11 次带 `comparison.json` 的归档 draw 逐条重算两种规则下的判决**。

复现：`benchmarks/results/gates/141004/verdict_replay.{py,json}`。只读归档，不跑基准、不改阈值。

## 1. 回放结果

| draw | `perf_index` | 现行 | 只查判决字段 | 被丢弃的理由 |
|---|---|---|---|---|
| **`111224`** | **1.0316** | rejected | **ACCEPTED** | `decode_b1.baseline.ttft_cv=0.090>0.08` |
| `122003` | 1.0037 | rejected | rejected | b1/base/ttft（另有 pi 不足） |
| `122008` | 0.9953 | rejected | rejected | b1/base/ttft（另有 pi 不足） |
| `125002` | 1.0124 | rejected | rejected | b1/base/ttft（另有 pi 不足） |
| `123009` | 1.0043 | rejected | rejected | b1/base/ttft（tok_s 0.086/0.105 保留） |
| `113627` | 1.0017 | rejected | rejected | 无（prefill ttft/tok_s 都是判决字段） |
| 其余 5 条 | 0.988–1.027 | rejected | rejected | 无 CV 理由或与 CV 无关 |

**11 次里恰好 1 次判决翻转：`111224`，而它的 `perf_index` 是 1.0316 —— 高于 1.03 的 bar。**
也就是说这次翻转不是"多读一次无害的通过"，而是**把一次同码 A/A 抽成 +3.16% 的假通过**。
`111224` 在现行规则下唯一的拒绝理由就是 `decode_b1.baseline.ttft_cv=0.090`；去掉它之后
`failure_reasons` 为空，四个 round 的 median 也高于 1.0，精度 12/12 —— 它会一路合入。

## 2. 为什么这不是巧合

`111224` 是档案里已知的那次"同码 1.0316"（`ANALYSIS_NULL_RECALIBRATION`、`ANALYSIS_BAR_CLEARERS`
都引用过）。它的 b1 baseline 那一段同时在抖 ttft（CV 0.090），而 `perf_index` 的 b1 因子正是
**同一段窗口**里量出来的 `primary_tok_s`。所以 CV 在 ttft 上亮红灯，实际是**给 b1 这一段不稳定
打了个代理信号**——规则"打错了字段"，但抓对了 draw。

这解释了为什么前面几种改法都失败：trimmed/MAD/`--max-cv 0.09`/组内 CV 都留不住 `111224`
（前三种仍释放它，第四种把破限从 59 格推到 76 格）。**CV 的拒绝率和它的保护作用是同一个东西，
按字段放宽等于用"多放行一条 1.0316"换"少拒绝 4 条零效应"。**

## 3. 结论

1. `PROPOSAL_CV_DECOMPOSITION.md`（按字段拆 CV）**实测收益 = 实测代价**：接受率 +36 个百分点，
   代价是一次 1.0316 的同码假通过。在 `RELEASE_STANDARD` 的假通过预算下不可接受，
   除非同时改 bar 或 draw 数——那又回到 §7 的那张表。
2. 所以 CV 这条线的真正结论不是"该怎么放宽"，而是：**b1 的判决字段本身噪声 ±1.5%，
   任何放松守卫的改法都会把 b1 的噪声变成假通过**。要动的不是守卫，是 b1 的读数
   （更多独立 draw、或更稳的 b1 估计量），两者都在 `PROPOSAL_GATE_CALIBRATION.md` 里，等人类一票。
3. 本轮**没有改** `--max-cv`、`run_gate.py`、bar 或任何 golden 用例；也没有跑门禁。

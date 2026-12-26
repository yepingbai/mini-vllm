# `--max-cv` 的拒绝几乎只来自一个格子：`decode_b1 / baseline / ttft` —— 而那个字段根本不进 `perf_index`

`PROPOSAL_CV_DECOMPOSITION.md` 请人类裁决"按字段拆 CV"，但一直只有定性论证。本轮把
**15 次同码 A/A draw 中带 `comparison.json` 的 11 次**逐格逐字段数了一遍（`run_gate` 自己的
估计量：`cv() = pstdev/mean`，8 个样本，上限 0.08，`scripts/run_gate.py:381`）。

复现：`benchmarks/results/gates/140010/cv_field_split.{py,json}`。只读归档，不跑基准、不改阈值。

## 1. 谁在触发

11 次 draw 里 **6 次被拒（54.5%）**，共 **9 个破限格**。按字段拆开：

| draw | b1 baseline tok_s CV | b1 baseline ttft CV | 破限格 |
|---|---|---|---|
| `111224` | 0.043 | **0.0895** | b1/base/ttft |
| `122003` | 0.054 | **0.0852** | b1/base/ttft |
| `122008` | 0.055 | **0.0812** | b1/base/ttft |
| `125002` | 0.059 | **0.0920** | b1/base/ttft |
| `113627` | 0.041 | 0.0712 | prefill/cand/tok_s 0.0816 + ttft 0.0948 |
| `123009` | **0.0855** | **0.0881** | b1/base/tok_s、b1/cand/tok_s 0.1052、b1/base/ttft |

* **6 次里的 4 次只破一个格子：`decode_b1 / baseline / ttft`**，CV 0.0812–0.0920，
  即只越过 0.08 这条线 **1.5%–15%**（全池破限 CV 中位 0.0881、最大 0.1052）。
* 这 4 次里，**真正进判决的那个字段（b1 baseline `primary_tok_s`）的 CV 是 0.043–0.059**，
  全部远低于 0.08 —— ttft 的越界没有传导到吞吐字段。

## 2. 关键事实：`decode_*` 的 ttft 不进 `perf_index`

`scripts/run_gate.py:451-455`：

```python
def case_ratio(case, base, cand):
    if case == "prefill_512":
        return ratio(base["ttft_p50_ms"], cand["ttft_p50_ms"])   # prefill 用 ttft
    return ratio(cand["primary_tok_s"], base["primary_tok_s"])   # decode 用 tok_s
```

即 `perf_index` 的三因子是 `b1_tok_s × b8_tok_s × prefill_ttft` 的几何平均。
**`decode_b1`/`decode_b8` 的 ttft 只是诊断量，不进判决**（`CASE_FLOORS` 也是按 tok_s 定）。
而 CV 检查对 `primary_tok_s_cv` 和 `ttft_cv` 一视同仁（`run_gate.py:381`）——
于是 **4/6 的拒绝，来自一个不参与判决的字段**。

## 3. 按字段拆 CV 能买到什么（实测接受率）

| CV 规则 | 被拒 draw | 接受率 | 真实 +2% 的落地功效（bar 1.030） |
|---|---|---|---|
| 现行：所有字段 | 6/11 | 45.5% | 11.4% |
| **只查进判决的字段**（decode 查 tok_s、prefill 查 ttft） | **2/11** | **81.8%** | **20.5%** |
| 只查 ttft（丢掉 tok_s） | 6/11 | 45.5% | 11.4% |
| 不查 CV | 0/11 | 100% | 25.1% |

剩下的 2 次拒绝（`113627`、`123009`）**都真的落在判决字段上**（prefill ttft 0.0948、
b1 tok_s 0.0855/0.1052），也就是说这条规则**不会放走任何一次"判决字段在抖"的 draw**。

## 4. 这条结果支持什么、不支持什么

**支持**：`PROPOSAL_CV_DECOMPOSITION.md` 的按字段拆分是**唯一一版有实测收益的 CV 改法**——
接受率 45.5%→81.8%，且不牺牲判决字段的稳定性。它也是前面几种改法（trimmed/MAD/
`--max-cv 0.09`/组内 CV，见 `ANALYSIS_CV_MECHANISM`、`ANALYSIS_ROUND_ORDER`）都没做到的：
那些是"放宽同一条线"，这条是"**不再对不参与判决的字段提要求**"。

**不支持**：
* 不能把它读成"CV 无关紧要"——去掉 CV 后 `123009` 那种 b1 tok_s CV 0.1052 的 draw 也会被放行。
* 与 `DECISION_PACKET_GATE.md` §7 一致：即使接受率提到 81.8%，bar 1.030 对 +2% 的落地功效
  仍是 20.5%（因为 bar 距 1.0 有 3 个点）；要让功效有意义的**仍然要人类裁 bar**。
* 本轮**没有改** `--max-cv`、没有改 `run_gate.py`、没有跑门禁。这只是一张给投票用的计数表。

**注意口径差异**：`ANALYSIS_CV_FALSE_REJECT.md` 记的 7/15 = 46.7% 用的是 15 次 draw 全集，其中
4 次早期 `gate_aa*` 没有 `comparison.json`，无法逐字段归因；本节只能在 11 次上计数（6/11 = 54.5%）。
两个数分母不同，不可混用。

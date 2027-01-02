# 门禁的 4 轮不是 4 个独立样本：一个 ±0.82% 的起始顺序台阶，和一个被证伪的"分pass算 CV"修法

本轮不跑门禁、不改代码，只回答一个记账问题：`--rounds 4` 到底给了几个自由度。
结论先行：

1. 同代码 A/A draw 上，第 3–4 轮（candidate-first pass）的 `perf_index` 比第 1–2 轮低
   **1.65%（t = −4.72，n = 11 发 A/A）**，三个 case 同向，b8 最大（−2.67%）。
2. 这个台阶**在 pass 内部完全不衰减**（pass 内第 2 轮 − 第 1 轮 = +0.19%，t = 0.46），
   所以它不是热身瞬态，而是整段 pass 的**电平偏移**——4 轮实际只有 **2 个独立块**。
3. 它解释了 `rounds_not_consistent` 为什么在小效应上频繁触发，也解释了 MDE 为什么卡在 3%。
4. 但**它只占每格 CV 方差的 ~11–22%**；把 CV 改成"pass 内算"（去掉台阶）反而把破限格
   从 59 涨到 76——**这条路也关掉**，与 `ANALYSIS_CV_MECHANISM` 的其余尺度类修法一致。

复现：`benchmarks/results/gates/131004/round_order.py`（轮级）、`pass_effect.py`（格级），
各自输出同目录同名 `.json`。两者都只读档案里的 `comparison.json`，不跑 benchmark。

## 1. 结构：位置与 pass 完全混淆

`run_gate.pass_windows()`（`scripts/run_gate.py:529` 的 `def pass_windows(rounds)`，由 `:660` 的 `passes = pass_windows(args.rounds)` 调用）把 4 轮切成两个起始顺序相反的 pass：

| 轮 | 臂序 | pass | 谁先起 |
| --- | --- | --- | --- |
| 1 | ABBA | baseline-first | baseline |
| 2 | BAAB | baseline-first | baseline |
| 3 | ABBA | candidate-first | candidate |
| 4 | BAAB | candidate-first | candidate |

所以"第 3–4 轮"同时是"更晚"和"candidate 先起"。可分离的只有**同一 pass 内**的 1 vs 2、
3 vs 4（起始顺序相同、只差臂序），以及 pass 与 pass 之间的对比（混淆的）。

`pass_windows` 的 docstring 已经记下这个偏差的来源：*第二个被启动的服务器快约 2%*
（页缓存/hugepage/时钟顺序），所以设计上用两个等长 pass 让合并中位数把偏差抵掉。

## 2. 轮级：台阶 −1.65%，且 pass 内不衰减

对每发 4 轮 draw 先减去它自己的 4 轮均值（这样候选的真实效应被消掉，剩下的只能是测量），
再按位置平均。单位是 `perf_index` 的 %：

| n | 第 1 轮 | 第 2 轮 | 第 3 轮 | 第 4 轮 | pass 差（3,4 − 1,2） | t |
| --- | --- | --- | --- | --- | --- | --- |
| **A/A 11 发** | +0.77 | +0.88 | −0.95 | −0.69 | **−1.65%** | **−4.72** |
| 全部 69 发 | +1.10 | −0.05 | −0.64 | −0.41 | −1.05% | −3.69 |

* **pass 内漂移几乎为零**：`r2−r1` = +0.11%、`r4−r3` = +0.26%，合并 +0.19%（t = 0.46）。
  也就是说第二个服务器的那份优势**不会在第一轮之后衰减**，两轮都吃满。
* **最后一轮是四轮最小值的比例 45.5%**（A/A），无结构时期望 25%；全部 draw 上 27.5%。
* 三个 case 同向：b8 **−2.67%**、b1 −0.97%、prefill −1.31%（A/A 池）。

它对 `perf_index` 的**中位数**没有偏置（两级台阶在等权中位数里正好抵消，这正是设计意图），
但对**每轮的值**给了 ±0.82% 的结构性跨度；真效应只要小于约 1.6%，
四轮就会呈现"一半上一半下"，`rounds_not_consistent`（要求 `median(rounds) > 1.0`，
`run_gate.py:446`）于是在真实小增益上也会响。这与档案里反复出现的
"rounds 0.996/1.015/0.995/0.990 被判不一致"是同一件事。

## 3. 格级：台阶是真的，但只占 CV 方差的 ~15%

`comparison.json` 每侧每 case 存 8 个样本（`primary_tok_s_values`、`ttft_values`），
即 `decide()` 算 CV 的那 8 个数，每轮 2 个、按轮序排列。于是样本 0–3 属于第一个 pass、
4–7 属于第二个。A/A 池上按"pass 2 − pass 1"的符号平均：

| 指标/臂 | 台阶（A/A，n = 33 格） | pass 占格内方差 |
| --- | --- | --- |
| `primary_tok_s` / baseline | **+1.21%** | 0.14 |
| `primary_tok_s` / candidate | **−0.42%** | 0.18 |
| `ttft_p50_ms` / baseline | +0.06% | 0.22 |
| `ttft_p50_ms` / candidate | −0.66% | 0.22 |

**内部一致性检验**：candidate 相对 baseline 的台阶 = −0.42 − (+1.21) = **−1.63%**，
与第 2 节轮级独立算出的 −1.65% 吻合到 0.02%。符号也正好是"pass 2 里 baseline 是第二个
启动的（更快）"。

但台阶在格内方差里的占比中位数只有 **0.113**（均值 0.214，超过 0.5 的格只有 15%）：
每格 CV 的主体（约 85%）仍然是 pass 内部的噪声，不是这个台阶。

### 3.1 反事实：按 pass 内算 CV —— 更糟，关掉

把每个 4 样本块的组内方差合并（自由度 3+3）、除以均值，重算"去台阶后的 CV"：

| | 破限格数 | 破限 draw 数 | 中位 CV |
| --- | --- | --- | --- |
| 现状（8 样本） | 59 | 25 | 0.0276 |
| pass 内（去台阶） | **76** | **29** | 0.0261 |

台阶虽然是真的，但**去掉它把自由度从 7 砍到 6、样本块从 8 砍到 4**，破限反而增加 29%。
所以"在 pass 内算 CV"和 trimmed / MAD / 抬 `--max-cv` 一样，都不是修法——
这是 `ANALYSIS_CV_MECHANISM` §4 那条结论的第五个独立确认。

## 4. 对决策的实际含义

* **别再把 4 轮当成 4 个独立观测**。做区间估计、算 SE、写 AC(4) 那类修正时，
  有效样本量应按 **2 个块**算；把 4 轮当 4 个独立点会把 SE 低估约 √2 倍。
* **`--rounds 6` 不会按 6 个自由度改善功效**（3+3 pass），但会按 3 个块改善；
  这解释了为什么加轮数在档案里从没把 MDE 压到 2% 以下。
* **`rounds_not_consistent` 的门槛落在 1.6% 的结构性跨度里**，它对 ±2% 的真效应
  有一半概率误报——和 CV 硬失败是两个独立乘数，且都作用在同一个 8 样本/4 轮结构上。
* 这些都不改判据：本轮没动 `run_gate.py`、没动阈值、没跑门禁。

## 5. 复现

```bash
cd /data/home/lucasbai/code/mini-vllm
python benchmarks/results/gates/131004/round_order.py   # 轮级：位置均值 / pass 差 / 一致率
python benchmarks/results/gates/131004/pass_effect.py   # 格级：台阶符号 / 方差占比 / 反事实
```

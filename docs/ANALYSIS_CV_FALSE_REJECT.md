# CV 规则自己的误杀率：15 发同代码 draw 里 7 发（46.7%）被它否掉

一个必须单独量出来的事实：`run_gate.decide()` 里 per-cell CV 是**硬失败**，
和 `perf_index` 完全独立（`scripts/run_gate.py:373-385`：每个 case、每一侧、`primary_tok_s` 与 `ttft`
两个 CV，任一 > `--max-cv 0.08` 就写一条 failure reason，`perf_index` 再高也拦）。
所以在同代码（A/A）draw 上数它触发的频率，就得到**这个规则对"真实候选"的误杀率**——
因为 A/A draw 里不存在候选侧效应，任何触发都只能是噪声。

## 1. 普查结果（n = 15 发 A/A draw，全部有 `comparison.json`）

| draw | 最大 CV | 触发格 |
| --- | --- | --- |
| frozen-aa-1 | 0.0419 | — |
| frozen-aa-2 | 0.0618 | — |
| frozen-aa-3 | 0.0260 | — |
| frozen-aa-4 | 0.0899 | `decode_b8.baseline.primary_tok_s_cv` 0.0862、`decode_b8.candidate.primary_tok_s_cv` 0.0899 |
| quiet-1 | 0.0692 | — |
| quiet-2（`111224`） | 0.0895 | `decode_b1.baseline.ttft_cv` 0.0895 |
| post-freeze-1 | 0.0948 | `prefill_512.candidate.ttft_cv` 0.0948、`prefill_512.candidate.primary_tok_s_cv` 0.0816 |
| post-freeze-2 | 0.0852 | `decode_b1.baseline.ttft_cv` 0.0852 |
| post-freeze-3 | 0.0704 | — |
| post-freeze-4 | 0.0583 | — |
| draw-9（`114004`） | 0.0753 | — |
| draw-10（`122008`） | 0.0812 | `decode_b1.baseline.ttft_cv` 0.0812 |
| draw-11（`123009`） | 0.1052 | `decode_b1.candidate.primary_tok_s_cv` 0.105、`decode_b1.baseline.primary_tok_s_cv` 0.086、`decode_b1.baseline.ttft_cv` 0.088 |
| draw-12（`125002`） | 0.0920 | `decode_b1.baseline.ttft_cv` 0.092 |
| draw-13（`130001`） | 0.0777 | —（离限 0.08 只差 0.0023） |

**7 / 15 = 46.7% 的零效应 draw 会触发 CV 硬失败。** 每格只有 8 个样本
（`samples: 8`），CV 的抽样波动天然在 0.08 附近，规则把这条波动当成了数据质量问题。

**最有力的反证：主机一直是空的，CV 照样触发。** 门禁记录的主机侧负载 `provenance.env_start`
在有记录的 7 发里是 0.60 / 0.69 / 0.81 / 0.90 / 0.98 / 1.19 / **1.70**（draw-13 是档案最高），
而 draw-13 恰好是**没触发**的那一发；15 发里 7 发触发 CV。（早先版本把 `comparison.loadavg` 的 6–12 当成主机负载，其实那是门禁自己
16 个线程的 `env_end`，见 `ANALYSIS_LOAD_PROVENANCE`。）所以"等机器空下来 CV 就会好"不只是错的、
而是**没有这条轴**：CV 是 8 样本估计量的内在散布。

## 2. 为什么这是结构性的，而不是"运气不好"

* **触发与效应量无关。** 五发触发里有四发落在 **baseline 侧**——baseline 就是 `prerelease`
  的同一个 sha，候选代码再快也不会改变它的 CV。也就是说这条规则在**任何**候选上都有
  约 42% 的概率亮红灯，和候选是否真的更快无关。
* **它把功效封了顶。** 无论 bar 放在哪、跑几发 draw，接受概率都被乘上
  `cv_clear_rate = 0.5333`（15 发里 8 发没触发；12 发 0.583 → 13 发 0.538 → 14 发 0.500 → 15 发 0.533）：

  | 选项 | `perf_index` 功效（+2%） | **计入 CV 后的实现功效（+2%）** | +5% |
  | --- | --- | --- | --- |
  | A：1.030 / 1 发 | 25% | **13.4%** | 48.6% |
  | B：1.013 / 4 发 | 83% | **44.1%** | 53.2% |
  | C：1.015 / 3 发 | 72% | **38.4%** | 52.8% |

  **53.3% 是任何"只动 bar / draw 数"的选项的硬上限**：真值哪怕是 +5%，也仍有约一半
  的概率被一条与效应无关的规则否掉。B 在 +3.5% 时已经贴着这个上限。

* **已落地版本是幸存者样本。** 11 个 accepted 版本当然都没有 CV 触发（否则不会 accepted），
  所以历史链里看不到这 42%，只有把**被拒的**同代码 draw 一起数才看得见。

## 3. 注意事项（别把这 42% 用过头）

1. CV 触发与 `perf_index` 偏低**不完全独立**：机器抖得厉害的一发既容易 CV 破限、也容易
   `perf_index` 偏低，所以「乘以 0.583」得到的实现功效是**略偏乐观**的上界；真实值在
   0.58×功效与直接把 CV 当独立事件之间。
2. n = 15，46.7% 的 95% 置信区间大致是 22%–72%（Wilson），**方向确定、数值不确定**。
   要把区间收到 ±10% 以内，需要再攒十几发 A/A draw（每发约 200 s）；按现在约 2 发/小时的
   采样速度，这是一天量级的活。
3. 这条规则**不是**没用的：`111224`（零 delta）正是被它拦下的，A/B/C 三个选项都不动 CV，
   所以它们会把那个 no-op 放进来（见 `ANALYSIS_OPTION_REPLAY` §2.1）。CV 的问题不是"该删"，
   而是**它现在的触发率（47%）远高于它的设计意图**，且它对 baseline 侧也生效。

## 4. 复现

```bash
cd /data/home/lucasbai/code/mini-vllm
python benchmarks/results/gates/112156/null_recalibration.py \
  > benchmarks/results/gates/112156/null_recalibration.json   # 含 cv_breach 段
python benchmarks/results/gates/121012/option_replay.py        # 含 cv_clear_rate 与 realized_power
```

数据来自档案里 15 发同代码 draw 的 `comparison.json`（最新三发是 `123009`、`125002`、`130001`）；
不跑 benchmark、不改任何阈值。

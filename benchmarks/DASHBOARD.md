# 性能看板（DASHBOARD）

`benchmarks/results/dashboard/index.html` 是 mini-vllm 在 `prerelease` 上的性能展示层：
一个自包含 HTML，双击就能开，无 CDN、无字体下载、无 Python 运行时依赖。

数据来源只有两处，都是提交进仓库的证据：

| 来源 | 用途 |
| --- | --- |
| `benchmarks/ledger/*.json`（只追加） | 每一轮优化周期的原始记账，含失败轮次 |
| `benchmarks/results/versions/*/manifest.json` | 每个合入版本的契约（指标/门禁/commit） |

看板自己不做任何测量，也不改写证据；它只是渲染。

## 生成

```bash
python scripts/prelease_publish.py --run-id 081008   # 推荐：快照 + 趋势 + 看板 + 摘要
python benchmarks/make_dashboard.py                  # 只重建看板
python benchmarks/make_dashboard.py --out-dir /tmp/x --no-figs   # 预览到别处
```

产物：

```
benchmarks/results/dashboard/index.html     # 看板（单文件）
benchmarks/results/dashboard/dashboard.json # 同一份数据的机器可读版
benchmarks/results/figs/perf_trend.svg      # 给 RESULTS.md 内嵌
benchmarks/results/figs/perf_abs.svg
```

## 页面结构

1. **KPI 行** — 累计加速（accepted 几何链乘）、最新 B1/B8 tok/s、prefill p50 TTFT、
   合入/轮次计数、`prerelease` HEAD。
2. **性能优化曲线** — 每轮 `perf_index`（当轮 ABBA 同基线），带 G3=1.03 门禁线、
   1.00 持平线、0.98–1.02 的 A/A 噪声带；绿=合入、红=否决、琥珀=不确定。
3. **分项曲线** — B1 decode / B8 decode / prefill TTFT 的 baseline vs candidate，
   以及 accepted 的累计加速阶梯。
4. **逐项比值热力** — 每轮三个 case 的 candidate÷baseline；失败轮次照样上图。
5. **周期时间轴** — 每轮 `run_id · perf_index`，点一下跳到明细行。
6. **版本性能产物** — 每个合入版本的卡片，链到 `versions/vNNN/dashboard.html`。
7. **周期明细** — 全部轮次表格，可按「全部 / 合入 / 否决 / 不确定」过滤。

交互都在本地：悬停出 tooltip、按钮过滤表格、`#` 列跳转。用 http 打开时每 120s
自动刷新一次；`file://` 打开时是静态快照（浏览器不允许本地轮询）。

## 口径（重要）

- `perf_index` **不是**跨历史绝对值。每个点都是「当轮 baseline 与当轮 candidate 同机
  ABBA 对拍」的比值，基线随时代变化，所以曲线回答的是「这一轮改动值不值」，不是
  「今天比第一天快多少」。跨历史的绝对速度看分项曲线里的 candidate 实线。
- `perf_index` 是 B1 / B8 / prefill 三项的几何平均（cube-root），单项飙分会被其他项抵消。
- 门禁 `G3 ≥ 1.03`；A/A 噪声基线 ≈1.007，所以 1.00–1.02 的差异不构成回归结论。
- 失败轮次全部入图（含 `perf_index=null` 的轮次，在图上表现为缺口），不挑数据。

## 版本快照

`versions/vNNN/` 每份都含：

| 文件 | 内容 |
| --- | --- |
| `manifest.json` | 版本契约：perf_index、累计、三 case 指标、commit、精度、CV、门禁 |
| `ledger.jsonl` | 该轮 ledger 条目逐字节拷贝 |
| `metrics.csv` | `case,baseline,candidate,ratio`，可直接进表格 |
| `trend.json` | 截至该版本的完整曲线数据 |
| `dashboard.html` | 截至该版本的看板快照 |
| `README.md` | 人读摘要，可贴进 PR |

快照按 `run_id` 幂等：已存在就跳过，绝不回改。编号按 accepted 轮次的时间顺序递增，
所以一个版本号永远对应同一个 commit 与同一组数字。

## 实现约束（改代码前先读）

- 只用标准库：图表是手写 SVG（`chart()`），不引 matplotlib，保证在 bench 机器上能跑。
- HTML 模板用 `@@key@@` 占位符 + `_fill()`，**不要**用 `str.format`（CSS 大括号会炸）。
- 数字格式化统一走 `_fmt_num`，避免 `1.0300000000000002` 这类浮点噪声。
- 新增可视化前先确认数据已经在 ledger 里；缺数据宁可不画，不要编。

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
benchmarks/results/dashboard/index.html        # 看板（单文件）
benchmarks/results/dashboard/dashboard.json    # 同一份数据的机器可读版
benchmarks/results/dashboard/live.html         # 动态页：运行时读 versions/
benchmarks/results/dashboard/live-cycles.html  # 静态外壳（不含数据）
benchmarks/results/dashboard/live-cycles-data.js # 上面那页刷新时读的数据
benchmarks/results/dashboard/ledger-index.json # http 模式的轻量索引
benchmarks/results/figs/perf_trend.svg         # 给 RESULTS.md 内嵌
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

## 动态页 `live.html`（运行时读目录）

`index.html` 是**构建期**产物：数字在生成时就被写进文件，数据一变就得重跑
`make_dashboard.py`。`live.html` 反过来，它自己**不含任何性能数字**，只在打开时
`fetch` 目录：

```
versions/index.json            →  版本目录
versions/vNNN/manifest.json    →  每个版本的契约（指标、commit、门禁）
versions/vNNN/<file>           →  HEAD 校验产物是否真的在
```

于是它有两种工作模式：

| 模式 | 触发 | 行为 |
| --- | --- | --- |
| live | http(s) 打开 | 读真实目录；每 30s 轮询一次 `index.json`，出现新版本自动重绘，无需重新生成页面 |
| seed | `file://` 打开 | 浏览器禁止读本地目录，回退到构建时内嵌的快照，页头会说明原因 |

本地看 live 模式：

```bash
python -m http.server -d benchmarks/results 8787
# http://localhost:8787/dashboard/live.html
```

页面提供：累计加速曲线、每版 `perf_index` 曲线、三 case 逐版本比值条（每列独立刻度）、
选中版本的产物清单（真实文件名 + 大小，可直接点开原件）、任意两版对比
（跨版本绝对值 vs 同轮 ratio）、全部版本表。

`live.html` 仍然由 `prelease_publish.py` 每轮重新生成一次——因为内嵌 seed 要跟着
新版本走，否则 `file://` 下看到的还是旧快照。`--check` 会把它一起比对，旧了会报 stale。

## 轮次页 `live-cycles.html`（静态页 + 刷新读本地产物）

`live.html` 画的是**已合入的版本**（快照式，一条轮次只看得到结局）。`live-cycles.html`
换一个视角：它读整个 append-only ledger，把**每一轮**都摆上曲线——包括被否决的、
以及因为没测出三条 case 而没进 perf_index 的轮次。想看"为什么这轮挂了"、"中间缺了
哪几轮"，看这页；想看"当前版本有多快"，看 `live.html`。

这页拆成两个文件，因为两者的更新频率不一样：

| 文件 | 是什么 | 什么时候变 |
| --- | --- | --- |
| `live-cycles.html` | **静态外壳**：CSS/JS/图表代码，不含任何数字 | 改代码时才变（同一个 ledger 渲染两次字节相同） |
| `live-cycles-data.js` | `window.__CYCLES__ = {...}`，从 ledger 生成的整份轮次数据 | 每轮发布都重写 |
| `ledger-index.json` | 轻量索引（run_id 列表 + 门禁），给 http 模式用 | 每轮发布都重写 |

打开（或按 F5 刷新）时按当前协议取数：

```
http(s):  ledger-index.json → 目录列表 → dashboard.json   （直读 ledger/*.json）
file://:  live-cycles-data.js                             （<script> 标签，刷新重读）
兜底:     都读不到 → 页头标"未加载"，并给出生成命令
```

`file://` 下浏览器既禁 `fetch` 也禁 `XHR`，但**子资源 `<script>` 加载是允许的**——所以
把数据写成 `.js` 而不是 `.json`，双击打开就能用，不需要起服务器；注入时带
`?t=<毫秒>` 戳，F5 一定重读磁盘上的新产物。（这也是为什么数据侧要单独一个文件：页面
本身永远是同一份字节，数字化只发生在被读的那份产物里。）

想看更实时的（每轮直读 `ledger/*.json`、不用等发布重写产物）就起个服务：

```bash
python -m http.server -d benchmarks 8787
# http://localhost:8787/results/dashboard/live-cycles.html
```

注意用 `-d benchmarks` 而不是 `-d benchmarks/results`：ledger 在 `benchmarks/ledger/`，
比 `results/` 高一层，只服务 `results` 的话页面会掉到 `dashboard.json` 退化模式（页头标
`board`）。四种模式页头都会写明当前数据来自哪里。

页面提供：七个 KPI（总轮次 / 合入 / 否决-未测 / 当前累计 / 近 10 轮中位 / 未测缺口 /
最新一轮）、逐轮 `perf_index` 曲线（画出门禁 1.03 虚线、A/A 噪声带 0.98–1.02、未测缺口
chip）、累计加速阶梯图、三 case 绝对值曲线、决策分布表、按决策过滤 + 窗口选择、全量轮次表。
两种模式都是每 30s 比对一次轮次指纹（http 读索引，`file://` 重读数据脚本），有新轮次自动重绘。

约定：未测轮次**不插值**，曲线在该处断开并标注缺口；拒绝轮次仍然画点（红），只是不进
累计链；`perf_index` 永远是同一轮自己的 baseline 配对结果，不跨轮比较。

### 单文件快照：`--static`

要一个能直接发出去的文件（截图、贴邮件、离线看、扔进文档附件）时，按需导出：

```bash
python benchmarks/make_live_cycles.py --static                      # 写到 dashboard/live-cycles-static.html
python benchmarks/make_live_cycles.py --static /tmp/board.html      # 或者指定路径
```

产物是**一张自包含 HTML**：同一套外壳 + 内嵌的 `window.__CYCLES__`，约 400 KB / 400+ 轮。
页头标 `static · 单文件快照`，隐藏"ledger 目录 / 重新加载"，不起 30s 轮询——数字在生成那
一刻就定住了，刷新也不会变。它**不进发布流程**（`prelease_publish.py` 不重建它），所以不
会随每轮发布提交，也不会过期报警：要新的就再导一次。口径与动态页完全一致（同一个
`collect_seed()`）。

## 实现约束（改代码前先读）

- 只用标准库：图表是手写 SVG（`chart()`），不引 matplotlib，保证在 bench 机器上能跑。
- HTML 模板用 `@@key@@` 占位符 + `_fill()`，**不要**用 `str.format`（CSS 大括号会炸）。
- 数字格式化统一走 `_fmt_num`，避免 `1.0300000000000002` 这类浮点噪声。
- 新增可视化前先确认数据已经在 ledger 里；缺数据宁可不画，不要编。
- `live.html` 同样零依赖、无外链（不引 CDN/字体/图表库），JS 内联在模板里；
  它是唯一允许在浏览器里做计算的页面，但只做**呈现**计算，绝不改写仓里的数据。
- `live.html` 里的数字必须来自 `manifest.json`/`index.json`，不要在模板里写死版本号或指标。
- `live-cycles.html` 的 JS `fromLedger()` 是 `make_dashboard.load_cycles()` 的镜像：改口径
  必须两处一起改，否则浏览器里算出来的曲线会和静态看板对不上。它同样不许写死 run_id。

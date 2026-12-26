# mini-vllm v011 · run `033005`

- 合入时间：2026-12-03T03:37:06+0800
- 提案：`runtime-threads-033005` · agent `—`
- 候选 commit：`324e09d6`
- 基线 commit：`738679e5`（ref `prerelease`）
- perf_index：**1.0995×**（门禁 ≥ 1.03，当轮 ABBA 同基线）
- 累计 accepted 轮几何链乘（非端到端）：**2.837×**——8 版逐轮同轮 ABBA 比值连乘，非端到端 A/B；端点实测 2.01×（95% CI 1.90–2.11，gates/204001）
- 精度：12/12 · CV_max：7.58%

| case | baseline | candidate | ratio | 说明 |
| --- | --- | --- | --- | --- |
| B1 decode | 15.09 tok/s | 15.94 tok/s | ×1.0558 | 越高越好 |
| B8 decode | 80.30 tok/s | 78.76 tok/s | ×0.9808 | 越高越好 |
| prefill 512 TTFT | 1157.45 ms | 901.63 ms | ×1.2837 | 越低越好 |

## 本目录内容

- `manifest.json` — 版本契约（指标、门禁、commit、环境），看板直接读它
- `ledger.jsonl` — 该轮原始 ledger 条目，逐字节拷贝，未加工
- `metrics.csv` — 三 case 的 baseline/candidate/ratio，可直接进表格
- `trend.json` — 该版本在全局曲线上的位置（截至本轮的完整序列）
- `dashboard.html` — 截至本版本的看板快照，`file://` 可直接打开

原始证据：`benchmarks/ledger/033005.json`

_由 `scripts/version_snapshot.py` 生成于 2026-12-03T03:37:08+0800，内容不可回改。_

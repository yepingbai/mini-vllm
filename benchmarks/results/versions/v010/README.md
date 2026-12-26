# mini-vllm v010 · run `091641`

- 合入时间：2026-12-02T09:58:30+0800
- 提案：`thd-091641-prefill-threads` · agent `—`
- 候选 commit：`2753a9a1`
- 基线 commit：`55c1b650`（ref `prerelease`）
- perf_index：**1.1659×**（门禁 ≥ 1.03，当轮 ABBA 同基线）
- 累计 accepted 轮几何链乘（非端到端）：**2.580×**——8 版逐轮同轮 ABBA 比值连乘，非端到端 A/B；端点实测 2.01×（95% CI 1.90–2.11，gates/204001）
- 精度：12/12 · CV_max：5.51%

| case | baseline | candidate | ratio | 说明 |
| --- | --- | --- | --- | --- |
| B1 decode | 15.99 tok/s | 16.59 tok/s | ×1.0375 | 越高越好 |
| B8 decode | 80.02 tok/s | 80.25 tok/s | ×1.0029 | 越高越好 |
| prefill 512 TTFT | 1335.39 ms | 876.65 ms | ×1.5233 | 越低越好 |

## 本目录内容

- `manifest.json` — 版本契约（指标、门禁、commit、环境），看板直接读它
- `ledger.jsonl` — 该轮原始 ledger 条目，逐字节拷贝，未加工
- `metrics.csv` — 三 case 的 baseline/candidate/ratio，可直接进表格
- `trend.json` — 该版本在全局曲线上的位置（截至本轮的完整序列）
- `dashboard.html` — 截至本版本的看板快照，`file://` 可直接打开

原始证据：`benchmarks/ledger/091641.json`

_由 `scripts/version_snapshot.py` 生成于 2026-12-02T09:58:33+0800，内容不可回改。_

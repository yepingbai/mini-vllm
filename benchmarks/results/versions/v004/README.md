# mini-vllm v004 · run `040006`

- 合入时间：2026-11-30T04:12:36+0800
- 提案：`gemm-linear-040006` · agent `—`
- 候选 commit：`d6f88296`
- 基线 commit：`af1f0197`（ref `prerelease`）
- perf_index：**1.0573×**（门禁 ≥ 1.03，当轮 ABBA 同基线）
- 累计加速：**1.675×**
- 精度：12/12 · CV_max：4.32%

| case | baseline | candidate | ratio | 说明 |
| --- | --- | --- | --- | --- |
| B1 decode | 9.98 tok/s | 10.60 tok/s | ×1.0624 | 越高越好 |
| B8 decode | 55.07 tok/s | 60.26 tok/s | ×1.0942 | 越高越好 |
| prefill 512 TTFT | 1381.47 ms | 1358.68 ms | ×1.0168 | 越低越好 |

## 本目录内容

- `manifest.json` — 版本契约（指标、门禁、commit、环境），看板直接读它
- `ledger.jsonl` — 该轮原始 ledger 条目，逐字节拷贝，未加工
- `metrics.csv` — 三 case 的 baseline/candidate/ratio，可直接进表格
- `trend.json` — 该版本在全局曲线上的位置（截至本轮的完整序列）
- `dashboard.html` — 截至本版本的看板快照，`file://` 可直接打开

原始证据：`benchmarks/ledger/040006.json`

_由 `scripts/version_snapshot.py` 生成于 2026-11-30T09:56:25+0800，内容不可回改。_

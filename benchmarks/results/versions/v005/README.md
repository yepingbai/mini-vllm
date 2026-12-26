# mini-vllm v005 · run `042006`

- 合入时间：2026-11-30T04:33:04+0800
- 提案：`gemm-linear-042006` · agent `—`
- 候选 commit：`ed46880d`
- 基线 commit：`54f0832f`（ref `prerelease`）
- perf_index：**1.0462×**（门禁 ≥ 1.03，当轮 ABBA 同基线）
- 累计加速：**1.753×**
- 精度：12/12 · CV_max：3.39%

| case | baseline | candidate | ratio | 说明 |
| --- | --- | --- | --- | --- |
| B1 decode | 10.73 tok/s | 12.21 tok/s | ×1.1379 | 越高越好 |
| B8 decode | 62.85 tok/s | 61.62 tok/s | ×0.9804 | 越高越好 |
| prefill 512 TTFT | 1362.73 ms | 1327.82 ms | ×1.0263 | 越低越好 |

## 本目录内容

- `manifest.json` — 版本契约（指标、门禁、commit、环境），看板直接读它
- `ledger.jsonl` — 该轮原始 ledger 条目，逐字节拷贝，未加工
- `metrics.csv` — 三 case 的 baseline/candidate/ratio，可直接进表格
- `trend.json` — 该版本在全局曲线上的位置（截至本轮的完整序列）
- `dashboard.html` — 截至本版本的看板快照，`file://` 可直接打开

原始证据：`benchmarks/ledger/042006.json`

_由 `scripts/version_snapshot.py` 生成于 2026-11-30T09:56:25+0800，内容不可回改。_

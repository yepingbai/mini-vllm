# mini-vllm v001 · run `20261130-004831`

- 合入时间：2026-11-30T00:55:53+0800
- 提案：`P-0001` · agent `—`
- 候选 commit：`d99e4405`
- 基线 commit：`bc0da9d8`（ref `prerelease`）
- perf_index：**1.0969×**（门禁 ≥ 1.03，当轮 ABBA 同基线）
- 累计加速：**1.097×**
- 精度：12/12 · CV_max：2.56%

| case | baseline | candidate | ratio | 说明 |
| --- | --- | --- | --- | --- |
| B1 decode | 5.45 tok/s | 5.50 tok/s | ×1.0099 | 越高越好 |
| B8 decode | 29.69 tok/s | 38.21 tok/s | ×1.2868 | 越高越好 |
| prefill 512 TTFT | 1409.41 ms | 1387.74 ms | ×1.0156 | 越低越好 |

## 本目录内容

- `manifest.json` — 版本契约（指标、门禁、commit、环境），看板直接读它
- `ledger.jsonl` — 该轮原始 ledger 条目，逐字节拷贝，未加工
- `metrics.csv` — 三 case 的 baseline/candidate/ratio，可直接进表格
- `trend.json` — 该版本在全局曲线上的位置（截至本轮的完整序列）
- `dashboard.html` — 截至本版本的看板快照，`file://` 可直接打开

原始证据：`benchmarks/ledger/20261130-004831.json`

_由 `scripts/version_snapshot.py` 生成于 2026-11-30T09:56:25+0800，内容不可回改。_

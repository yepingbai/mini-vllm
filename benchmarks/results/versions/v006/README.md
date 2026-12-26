# mini-vllm v006 · run `044012`

- 合入时间：2026-11-30T04:49:19+0800
- 提案：`decode-sampling-044012` · agent `—`
- 候选 commit：`e0917978`
- 基线 commit：`d1615ce1`（ref `prerelease`）
- perf_index：**1.1153×**（门禁 ≥ 1.03，当轮 ABBA 同基线）
- 累计加速：**1.955×**
- 精度：12/12 · CV_max：2.93%

| case | baseline | candidate | ratio | 说明 |
| --- | --- | --- | --- | --- |
| B1 decode | 12.51 tok/s | 15.16 tok/s | ×1.2116 | 越高越好 |
| B8 decode | 62.45 tok/s | 70.82 tok/s | ×1.1340 | 越高越好 |
| prefill 512 TTFT | 1354.55 ms | 1341.57 ms | ×1.0097 | 越低越好 |

## 本目录内容

- `manifest.json` — 版本契约（指标、门禁、commit、环境），看板直接读它
- `ledger.jsonl` — 该轮原始 ledger 条目，逐字节拷贝，未加工
- `metrics.csv` — 三 case 的 baseline/candidate/ratio，可直接进表格
- `trend.json` — 该版本在全局曲线上的位置（截至本轮的完整序列）
- `dashboard.html` — 截至本版本的看板快照，`file://` 可直接打开

原始证据：`benchmarks/ledger/044012.json`

_由 `scripts/version_snapshot.py` 生成于 2026-11-30T09:56:25+0800，内容不可回改。_

# mini-vllm v008 · run `172002`

- 合入时间：2026-11-30T17:26:54+0800
- 提案：`lin-164007-kv-mirror-b8` · agent `—`
- 候选 commit：`28873c66`
- 基线 commit：`471c913f`（ref `prerelease`）
- perf_index：**1.0436×**（门禁 ≥ 1.03，当轮 ABBA 同基线）
- 累计加速：**2.112×**
- 精度：12/12 · CV_max：3.27%

| case | baseline | candidate | ratio | 说明 |
| --- | --- | --- | --- | --- |
| B1 decode | 16.14 tok/s | 16.23 tok/s | ×1.0055 | 越高越好 |
| B8 decode | 71.25 tok/s | 79.24 tok/s | ×1.1122 | 越高越好 |
| prefill 512 TTFT | 1350.05 ms | 1328.49 ms | ×1.0162 | 越低越好 |

## 本目录内容

- `manifest.json` — 版本契约（指标、门禁、commit、环境），看板直接读它
- `ledger.jsonl` — 该轮原始 ledger 条目，逐字节拷贝，未加工
- `metrics.csv` — 三 case 的 baseline/candidate/ratio，可直接进表格
- `trend.json` — 该版本在全局曲线上的位置（截至本轮的完整序列）
- `dashboard.html` — 截至本版本的看板快照，`file://` 可直接打开

原始证据：`benchmarks/ledger/172002.json`

_由 `scripts/version_snapshot.py` 生成于 2026-11-30T17:26:56+0800，内容不可回改。_

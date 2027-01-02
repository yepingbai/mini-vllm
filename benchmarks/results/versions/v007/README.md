# mini-vllm v007 · run `081008`

- 合入时间：2026-11-30T08:20:58+0800
- 提案：`attn-kv-081008` · agent `—`
- 候选 commit：`622c4159`
- 基线 commit：`672d4b4f`（ref `prerelease`）
- perf_index：**1.0352×**（门禁 ≥ 1.03，当轮 ABBA 同基线）
- 累计加速：**2.024×**
- 精度：12/12 · CV_max：4.17%

| case | baseline | candidate | ratio | 说明 |
| --- | --- | --- | --- | --- |
| B1 decode | 15.23 tok/s | 16.27 tok/s | ×1.0681 | 越高越好 |
| B8 decode | 70.18 tok/s | 72.15 tok/s | ×1.0280 | 越高越好 |
| prefill 512 TTFT | 1350.19 ms | 1336.43 ms | ×1.0103 | 越低越好 |

## 本目录内容

- `manifest.json` — 版本契约（指标、门禁、commit、环境），看板直接读它
- `ledger.jsonl` — 该轮原始 ledger 条目，逐字节拷贝，未加工
- `metrics.csv` — 三 case 的 baseline/candidate/ratio，可直接进表格
- `trend.json` — 该版本在全局曲线上的位置（截至本轮的完整序列）
- `dashboard.html` — 截至本版本的看板快照，`file://` 可直接打开

原始证据：`benchmarks/ledger/081008.json`

_由 `scripts/version_snapshot.py` 生成于 2026-11-30T09:56:25+0800，内容不可回改。_

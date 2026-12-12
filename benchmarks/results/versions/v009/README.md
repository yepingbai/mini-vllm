# mini-vllm v009 · run `082254`

- 合入时间：2026-12-02T08:57:29+0800
- 提案：`sched-082254-callsite-rewrite` · agent `—`
- 候选 commit：`710c06d1`
- 基线 commit：`62e1387c`（ref `prerelease`）
- perf_index：**1.0480×**（门禁 ≥ 1.03，当轮 ABBA 同基线）
- 累计 accepted 轮几何链乘（非端到端）：**2.213×**——8 版逐轮同轮 ABBA 比值连乘，非端到端 A/B；端点实测 2.01×（95% CI 1.90–2.11，gates/204001）
- 精度：12/12 · CV_max：4.43%

| case | baseline | candidate | ratio | 说明 |
| --- | --- | --- | --- | --- |
| B1 decode | 15.64 tok/s | 17.17 tok/s | ×1.0976 | 越高越好 |
| B8 decode | 79.23 tok/s | 82.40 tok/s | ×1.0400 | 越高越好 |
| prefill 512 TTFT | 1341.46 ms | 1330.54 ms | ×1.0082 | 越低越好 |

## 本目录内容

- `manifest.json` — 版本契约（指标、门禁、commit、环境），看板直接读它
- `ledger.jsonl` — 该轮原始 ledger 条目，逐字节拷贝，未加工
- `metrics.csv` — 三 case 的 baseline/candidate/ratio，可直接进表格
- `trend.json` — 该版本在全局曲线上的位置（截至本轮的完整序列）
- `dashboard.html` — 截至本版本的看板快照，`file://` 可直接打开

原始证据：`benchmarks/ledger/082254.json`

_由 `scripts/version_snapshot.py` 生成于 2026-12-02T08:57:32+0800，内容不可回改。_

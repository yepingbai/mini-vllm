# G4 可复现性登记（GATE_REGISTRY）

> 本文件由 `python scripts/gate_registry.py` 生成，**不要手改**；`--check` / `tests/test_gate_registry.py` 会逐字节比对。
> 输入只有 `benchmarks/ledger/*.json` 与归档证据目录的存在性：无模型、无 git、无时钟。

## 为什么存在这张表

`benchmarks/ledger/*.json` 是**只追加**的，历史条目不得编辑。`131730` 之前的记账器把 G4
写成“`failure_reasons` 里没有 `cv` 两个字母”，于是**根本没烧 gate**（`metrics` 为 `null`
或 `{}`）的轮次也记了 `true`。这些绿点删不掉，只能在派生物里作废：

- `recorded_g4`：不可变 ledger 里写的值（历史行可能是误记）。
- `structural_g4`：用当前结构规则 `scripts.record_ledger.reproducibility` 对同一份存档证据
  重新判定的值。`—` 表示**未测**（不是通过，也不是失败）。
- **判定以 `structural_g4` 为准**；两者不一致的行就是历史误记。
- 只有状态 `measured_clean` 可以当作“G4 已评估且干净”。
- 作废编号 **G4-E1**：下表中 `recorded_true_unmeasured` 的全部行（23 条）。

## 汇总

| 项 | 数量 |
| --- | --- |
| ledger 条目总数 | 714 |
| 可引用的 G4 绿点（`measured_clean`） | **59** |
| 已实测但不稳定（`measured_unstable`） | 29 |
| 记录 true 但结构上未测（`recorded_true_unmeasured`） | **23** |
| 未评估（`not_assessed`） | 603 |
| 有 metrics 的条目 | 88 |
| 有 metrics 却改变判定的条目 | **0** |
| true → false（把实测干净误判成失败） | **0** |
| `recorded_g4 != structural_g4` 的条目 | 23 |

### 按 decision × 状态

| decision | 已实测·干净 | 已实测·不稳定 | 记录 true·未测（历史误记） | 记录 false·未测 | 未评估 | 冲突（需人工） | 合计 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| accepted | 11 | 0 | 0 | 0 | 0 | 0 | 11 |
| inconclusive | 1 | 5 | 0 | 0 | 3 | 0 | 9 |
| rejected | 47 | 24 | 23 | 0 | 595 | 0 | 689 |
| timeout | 0 | 0 | 0 | 0 | 5 | 0 | 5 |

### 不变量（历史条目豁免，之后一条都不许再犯）

- 规则：`no ledger entry recorded after 131730 may have G4_reproducibility=true with empty metrics`。
- 豁免集：固定的 23 个历史 run id（见 JSON 的
  `invariant.exempt_run_ids`，全部 ≤ `131730`）。
- 当前违规：0 条

## 全表

| run_id | decision | recorded G4 | structural G4 | metrics | 状态 | 证据 |
| --- | --- | --- | --- | --- | --- | --- |
| 20261130-004831 | accepted | true | true | measured | 已实测·干净 | — |
| 010008 | inconclusive | false | false | measured | 已实测·不稳定 | comparison_attempt1.json+comparison_attempt2.json |
| 011820 | accepted | true | true | measured | 已实测·干净 | — |
| 015004 | inconclusive | false | false | measured | 已实测·不稳定 | — |
| 021011 | rejected | false | false | measured | 已实测·不稳定 | — |
| 023005 | inconclusive | false | false | measured | 已实测·不稳定 | — |
| 025005 | inconclusive | true | true | measured | 已实测·干净 | — |
| 031005 | accepted | true | true | measured | 已实测·干净 | — |
| 033007 | rejected | true | true | measured | 已实测·干净 | — |
| 034009 | rejected | true | true | measured | 已实测·干净 | — |
| 040006 | accepted | true | true | measured | 已实测·干净 | — |
| 042006 | accepted | true | true | measured | 已实测·干净 | — |
| 044012 | accepted | true | true | measured | 已实测·干净 | — |
| 045003 | rejected | true | true | measured | 已实测·干净 | — |
| 051009 | rejected | true | true | measured | 已实测·干净 | — |
| 052008 | rejected | **true ⚠** | — | null | 记录 true·未测（历史误记） | — |
| 053005 | rejected | true | true | measured | 已实测·干净 | — |
| 054005 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 060012 | rejected | **true ⚠** | — | empty | 记录 true·未测（历史误记） | — |
| 061009 | rejected | **true ⚠** | — | empty | 记录 true·未测（历史误记） | — |
| 063006 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 065006 | rejected | **true ⚠** | — | empty | 记录 true·未测（历史误记） | — |
| 070004 | rejected | **true ⚠** | — | empty | 记录 true·未测（历史误记） | — |
| 071008 | rejected | **true ⚠** | — | empty | 记录 true·未测（历史误记） | — |
| 072008 | rejected | **true ⚠** | — | empty | 记录 true·未测（历史误记） | — |
| 073004 | rejected | **true ⚠** | — | empty | 记录 true·未测（历史误记） | — |
| 074008 | rejected | true | true | measured | 已实测·干净 | — |
| 080007 | rejected | true | true | measured | 已实测·干净 | — |
| 081008 | accepted | true | true | measured | 已实测·干净 | — |
| 083006 | rejected | **true ⚠** | — | null | 记录 true·未测（历史误记） | — |
| 084008 | rejected | **true ⚠** | — | null | 记录 true·未测（历史误记） | — |
| 090005 | rejected | **true ⚠** | — | null | 记录 true·未测（历史误记） | — |
| 091006 | rejected | **true ⚠** | — | null | 记录 true·未测（历史误记） | — |
| 093004 | rejected | **true ⚠** | — | null | 记录 true·未测（历史误记） | — |
| 094009 | rejected | — | — | empty | 未评估 | — |
| 100041 | rejected | **true ⚠** | — | null | 记录 true·未测（历史误记） | — |
| 101004 | rejected | **true ⚠** | — | empty | 记录 true·未测（历史误记） | — |
| 102001 | rejected | **true ⚠** | — | empty | 记录 true·未测（历史误记） | — |
| 103009 | rejected | **true ⚠** | — | empty | 记录 true·未测（历史误记） | — |
| 104009 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 105009 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 110009 | rejected | **true ⚠** | — | null | 记录 true·未测（历史误记） | no_gate.json |
| 111014 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 112001 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 113036 | rejected | **true ⚠** | — | null | 记录 true·未测（历史误记） | no_gate.json |
| 114011 | rejected | **true ⚠** | — | null | 记录 true·未测（历史误记） | no_gate.json |
| 115006 | rejected | **true ⚠** | — | null | 记录 true·未测（历史误记） | no_gate.json |
| 120804 | rejected | true | true | measured | 已实测·干净 | comparison.json+comparison_precommit_dirty.json |
| 122800 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 123839 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 125347 | rejected | **true ⚠** | — | null | 记录 true·未测（历史误记） | no_gate.json |
| 130009 | rejected | **true ⚠** | — | null | 记录 true·未测（历史误记） | no_gate.json |
| 131730 | rejected | — | — | null | 未评估 | no_gate.json |
| 133419 | rejected | — | — | null | 未评估 | no_gate.json |
| 135205 | rejected | — | — | null | 未评估 | no_gate.json |
| 140001 | rejected | — | — | null | 未评估 | no_gate.json |
| 141216 | rejected | — | — | null | 未评估 | no_gate.json |
| 142146 | rejected | — | — | null | 未评估 | no_gate.json |
| 143001 | rejected | — | — | null | 未评估 | no_gate.json |
| 144001 | rejected | — | — | null | 未评估 | no_gate.json |
| 145008 | rejected | — | — | null | 未评估 | no_gate.json |
| 150354 | rejected | — | — | null | 未评估 | no_gate.json |
| 151152 | rejected | — | — | null | 未评估 | no_gate.json |
| 152002 | rejected | — | — | null | 未评估 | no_gate.json |
| 153137 | rejected | — | — | null | 未评估 | no_gate.json |
| 154326 | rejected | — | — | null | 未评估 | no_gate.json |
| 155137 | rejected | — | — | null | 未评估 | no_gate.json |
| 160003 | rejected | — | — | null | 未评估 | no_gate.json |
| 161533 | rejected | — | — | null | 未评估 | no_gate.json |
| 162157 | rejected | — | — | null | 未评估 | no_gate.json |
| 163001 | rejected | — | — | null | 未评估 | no_gate.json |
| 164007 | rejected | — | — | null | 未评估 | no_gate.json |
| 165003 | rejected | — | — | null | 未评估 | no_gate.json |
| 170256 | rejected | — | — | null | 未评估 | no_gate.json |
| 171253 | rejected | — | — | null | 未评估 | no_gate.json |
| 172002 | accepted | true | true | measured | 已实测·干净 | comparison.json |
| 173005 | rejected | — | — | null | 未评估 | no_gate.json |
| 174002 | rejected | — | — | null | 未评估 | no_gate.json |
| 175001 | rejected | — | — | null | 未评估 | no_gate.json |
| 180002 | rejected | — | — | null | 未评估 | no_gate.json |
| 181001 | rejected | — | — | null | 未评估 | no_gate.json |
| 182109 | rejected | — | — | null | 未评估 | no_gate.json |
| 183001 | rejected | — | — | null | 未评估 | no_gate.json |
| 184940 | rejected | — | — | null | 未评估 | no_gate.json |
| 190244 | rejected | — | — | null | 未评估 | no_gate.json |
| 191001 | rejected | — | — | null | 未评估 | no_gate.json |
| 192001 | rejected | — | — | null | 未评估 | no_gate.json |
| 193007 | rejected | — | — | null | 未评估 | no_gate.json |
| 194006 | rejected | — | — | null | 未评估 | no_gate.json |
| 200001 | rejected | — | — | null | 未评估 | no_gate.json |
| 201005 | rejected | — | — | null | 未评估 | no_gate.json |
| 203001 | rejected | — | — | null | 未评估 | no_gate.json |
| 204001 | rejected | — | — | null | 未评估 | no_gate.json |
| 205057 | rejected | — | — | null | 未评估 | no_gate.json |
| 210002 | rejected | — | — | null | 未评估 | no_gate.json |
| 211001 | rejected | — | — | null | 未评估 | no_gate.json |
| 212002 | rejected | — | — | null | 未评估 | no_gate.json |
| 213002 | rejected | — | — | null | 未评估 | no_gate.json |
| 214001 | rejected | — | — | null | 未评估 | no_gate.json |
| 215002 | rejected | — | — | null | 未评估 | no_gate.json |
| 220003 | rejected | — | — | null | 未评估 | no_gate.json |
| 221001 | rejected | — | — | null | 未评估 | no_gate.json |
| 222002 | rejected | — | — | null | 未评估 | no_gate.json |
| 223002 | rejected | — | — | null | 未评估 | no_gate.json |
| 224003 | rejected | — | — | null | 未评估 | no_gate.json |
| 225001 | rejected | — | — | null | 未评估 | no_gate.json |
| 225538 | rejected | — | — | null | 未评估 | no_gate.json |
| 230536 | rejected | — | — | null | 未评估 | no_gate.json |
| 231811 | rejected | — | — | null | 未评估 | no_gate.json |
| 232819 | rejected | — | — | null | 未评估 | no_gate.json |
| 233439 | rejected | — | — | null | 未评估 | no_gate.json |
| 234227 | rejected | — | — | null | 未评估 | no_gate.json |
| 235754 | rejected | — | — | null | 未评估 | no_gate.json |
| 002252 | rejected | — | — | null | 未评估 | no_gate.json |
| 003730 | rejected | — | — | null | 未评估 | no_gate.json |
| 005237 | rejected | — | — | null | 未评估 | no_gate.json |
| 011824 | rejected | — | — | null | 未评估 | no_gate.json |
| 014602 | rejected | — | — | null | 未评估 | no_gate.json |
| 022241 | rejected | — | — | null | 未评估 | no_gate.json |
| 030704 | rejected | — | — | null | 未评估 | no_gate.json |
| 034350 | rejected | — | — | null | 未评估 | no_gate.json |
| 035759 | rejected | — | — | null | 未评估 | no_gate.json |
| 041205 | rejected | — | — | null | 未评估 | no_gate.json |
| 050312 | rejected | — | — | null | 未评估 | no_gate.json |
| 052241 | rejected | — | — | null | 未评估 | no_gate.json |
| 053951 | rejected | — | — | null | 未评估 | no_gate.json |
| 055436 | rejected | — | — | null | 未评估 | no_gate.json |
| 060611 | rejected | — | — | null | 未评估 | no_gate.json |
| 062055 | rejected | — | — | null | 未评估 | no_gate.json |
| 063237 | rejected | — | — | null | 未评估 | no_gate.json |
| 064602 | rejected | — | — | null | 未评估 | no_gate.json |
| 070003 | rejected | — | — | null | 未评估 | no_gate.json |
| 071002 | rejected | — | — | null | 未评估 | no_gate.json |
| 072002 | rejected | — | — | null | 未评估 | no_gate.json |
| 073003 | rejected | — | — | null | 未评估 | no_gate.json |
| 074006 | rejected | — | — | null | 未评估 | no_gate.json |
| 075002 | rejected | — | — | null | 未评估 | no_gate.json |
| 081107 | rejected | — | — | null | 未评估 | no_gate.json |
| 082843 | rejected | — | — | null | 未评估 | no_gate.json |
| 084118 | rejected | — | — | null | 未评估 | no_gate.json |
| 090436 | rejected | — | — | null | 未评估 | no_gate.json |
| 092654 | rejected | — | — | null | 未评估 | no_gate.json |
| 095921 | rejected | — | — | null | 未评估 | no_gate.json |
| 101021 | rejected | — | — | null | 未评估 | no_gate.json |
| 102117 | rejected | — | — | null | 未评估 | no_gate.json |
| 103200 | rejected | — | — | null | 未评估 | no_gate.json |
| 104950 | rejected | — | — | null | 未评估 | no_gate.json |
| 105920 | rejected | — | — | null | 未评估 | no_gate.json |
| 110939 | rejected | — | — | null | 未评估 | no_gate.json |
| 112435 | rejected | — | — | null | 未评估 | no_gate.json |
| 113341 | rejected | — | — | null | 未评估 | no_gate.json |
| 114408 | rejected | true | true | measured | 已实测·干净 | comparison.json+comparison_precommit_dirty.json |
| 120420 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 123215 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 124848 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 130141 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 132037 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 134408 | rejected | — | — | null | 未评估 | no_gate.json |
| 140620 | rejected | — | — | null | 未评估 | no_gate.json |
| 142609 | rejected | — | — | null | 未评估 | no_gate.json |
| 150015 | rejected | — | — | null | 未评估 | no_gate.json |
| 151625 | rejected | — | — | null | 未评估 | no_gate.json |
| 153348 | rejected | — | — | null | 未评估 | no_gate.json |
| 154905 | rejected | — | — | null | 未评估 | no_gate.json |
| 160658 | rejected | — | — | null | 未评估 | no_gate.json |
| 161911 | rejected | — | — | null | 未评估 | no_gate.json |
| 163446 | rejected | — | — | null | 未评估 | no_gate.json |
| 170725 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 172746 | rejected | — | — | null | 未评估 | no_gate.json |
| 173425 | rejected | — | — | null | 未评估 | no_gate.json |
| 175339 | rejected | — | — | null | 未评估 | no_gate.json |
| 180643 | rejected | — | — | null | 未评估 | no_gate.json |
| 182416 | rejected | — | — | null | 未评估 | no_gate.json |
| 183626 | rejected | — | — | null | 未评估 | no_gate.json |
| 185431 | rejected | — | — | null | 未评估 | no_gate.json |
| 192243 | rejected | — | — | null | 未评估 | no_gate.json |
| 200739 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 203302 | rejected | — | — | null | 未评估 | no_gate.json |
| 204426 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 210328 | rejected | — | — | null | 未评估 | no_gate.json |
| 211737 | rejected | — | — | null | 未评估 | no_gate.json |
| 212955 | rejected | — | — | null | 未评估 | no_gate.json |
| 215201 | rejected | — | — | null | 未评估 | no_gate.json |
| 220218 | rejected | — | — | null | 未评估 | no_gate.json |
| 221308 | rejected | — | — | null | 未评估 | no_gate.json |
| 222644 | rejected | — | — | null | 未评估 | no_gate.json |
| 224801 | rejected | — | — | null | 未评估 | no_gate.json |
| 231304 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 233337 | rejected | — | — | null | 未评估 | no_gate.json |
| 234419 | rejected | — | — | null | 未评估 | no_gate.json |
| 235932 | rejected | — | — | null | 未评估 | no_gate.json |
| 001511 | rejected | — | — | null | 未评估 | no_gate.json |
| 010139 | rejected | — | — | null | 未评估 | no_gate.json |
| 022616 | rejected | — | — | null | 未评估 | no_gate.json |
| 032309 | rejected | — | — | null | 未评估 | no_gate.json |
| 034015 | rejected | — | — | null | 未评估 | no_gate.json |
| 035026 | rejected | — | — | null | 未评估 | no_gate.json |
| 041759 | rejected | — | — | null | 未评估 | no_gate.json |
| 042613 | rejected | — | — | null | 未评估 | no_gate.json |
| 044045 | rejected | — | — | null | 未评估 | no_gate.json |
| 045005 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 050157 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 051250 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 052121 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 053641 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 055510 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 060435 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 062041 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 063119 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 064432 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 065907 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 072201 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 073351 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 075357 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 080448 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 082254 | accepted | true | true | measured | 已实测·干净 | comparison.json |
| 085813 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 091641 | accepted | true | true | measured | 已实测·干净 | comparison.json |
| 095948 | rejected | — | — | null | 未评估 | no_gate.json |
| 101136 | rejected | — | — | null | 未评估 | no_gate.json |
| 102416 | rejected | — | — | null | 未评估 | no_gate.json |
| 103024 | rejected | — | — | null | 未评估 | no_gate.json |
| 104154 | rejected | — | — | null | 未评估 | no_gate.json |
| 105040 | rejected | — | — | null | 未评估 | no_gate.json |
| 111041 | rejected | — | — | null | 未评估 | no_gate.json |
| 112453 | rejected | — | — | null | 未评估 | no_gate.json |
| 113627 | rejected | false | false | measured | 已实测·不稳定 | comparison.json |
| 114552 | rejected | — | — | null | 未评估 | no_gate.json |
| 115705 | rejected | — | — | null | 未评估 | no_gate.json |
| 120335 | rejected | — | — | null | 未评估 | no_gate.json |
| 121236 | rejected | — | — | null | 未评估 | no_gate.json |
| 122003 | rejected | false | false | measured | 已实测·不稳定 | comparison.json |
| 123320 | rejected | — | — | null | 未评估 | no_gate.json |
| 124249 | rejected | — | — | null | 未评估 | no_gate.json |
| 125019 | rejected | — | — | null | 未评估 | no_gate.json |
| 130003 | rejected | — | — | null | 未评估 | no_gate.json |
| 131001 | rejected | — | — | null | 未评估 | no_gate.json |
| 132240 | rejected | — | — | null | 未评估 | no_gate.json |
| 133041 | rejected | — | — | null | 未评估 | no_gate.json |
| 134002 | rejected | — | — | null | 未评估 | no_gate.json |
| 135001 | rejected | — | — | null | 未评估 | no_gate.json |
| 140002 | rejected | — | — | null | 未评估 | no_gate.json |
| 141035 | rejected | — | — | null | 未评估 | no_gate.json |
| 142003 | rejected | — | — | null | 未评估 | no_gate.json |
| 143001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 144002 | rejected | — | — | null | 未评估 | no_gate.json |
| 145002 | rejected | — | — | null | 未评估 | no_gate.json |
| 150004 | rejected | — | — | null | 未评估 | no_gate.json |
| 151114 | rejected | — | — | null | 未评估 | no_gate.json |
| 152001 | rejected | — | — | null | 未评估 | no_gate.json |
| 153001 | rejected | — | — | null | 未评估 | no_gate.json |
| 154122 | rejected | — | — | null | 未评估 | no_gate.json |
| 155012 | rejected | — | — | null | 未评估 | no_gate.json |
| 160003-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 161020 | rejected | — | — | null | 未评估 | no_gate.json |
| 162001 | rejected | — | — | null | 未评估 | no_gate.json |
| 163002 | rejected | — | — | null | 未评估 | no_gate.json |
| 164001 | rejected | — | — | null | 未评估 | no_gate.json |
| 165002 | rejected | — | — | null | 未评估 | no_gate.json |
| 170001 | rejected | — | — | null | 未评估 | no_gate.json |
| 171001 | rejected | — | — | null | 未评估 | no_gate.json |
| 172001 | rejected | — | — | null | 未评估 | no_gate.json |
| 173001 | rejected | — | — | null | 未评估 | no_gate.json |
| 174001 | rejected | — | — | null | 未评估 | no_gate.json |
| 175001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 180159 | rejected | — | — | null | 未评估 | no_gate.json |
| 181440 | rejected | — | — | null | 未评估 | no_gate.json |
| 182245 | rejected | — | — | null | 未评估 | no_gate.json |
| 183646 | rejected | — | — | null | 未评估 | no_gate.json |
| 184740 | rejected | — | — | null | 未评估 | no_gate.json |
| 190035 | rejected | — | — | null | 未评估 | no_gate.json |
| 191154 | rejected | — | — | null | 未评估 | no_gate.json |
| 192030 | rejected | — | — | null | 未评估 | no_gate.json |
| 193004 | rejected | — | — | null | 未评估 | no_gate.json |
| 194006-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 195117 | rejected | — | — | null | 未评估 | no_gate.json |
| 200128 | rejected | — | — | null | 未评估 | no_gate.json |
| 201159 | rejected | — | — | null | 未评估 | no_gate.json |
| 202002 | rejected | — | — | null | 未评估 | no_gate.json |
| 203002 | rejected | — | — | null | 未评估 | no_gate.json |
| 204130 | rejected | — | — | null | 未评估 | no_gate.json |
| 205315 | rejected | — | — | null | 未评估 | no_gate.json |
| 210135 | rejected | false | false | measured | 已实测·不稳定 | comparison.json |
| 212458 | rejected | false | false | measured | 已实测·不稳定 | comparison.json |
| 214206 | rejected | — | — | null | 未评估 | no_gate.json |
| 215701 | rejected | false | false | measured | 已实测·不稳定 | comparison.json |
| 220932 | rejected | — | — | null | 未评估 | no_gate.json |
| 222029 | rejected | — | — | null | 未评估 | no_gate.json |
| 223004 | rejected | — | — | null | 未评估 | no_gate.json |
| 224237 | rejected | — | — | null | 未评估 | no_gate.json |
| 225002 | rejected | — | — | null | 未评估 | no_gate.json |
| 230001 | rejected | — | — | null | 未评估 | no_gate.json |
| 231008 | rejected | — | — | null | 未评估 | no_gate.json |
| 232002 | rejected | — | — | null | 未评估 | no_gate.json |
| 233002 | rejected | — | — | null | 未评估 | no_gate.json |
| 234625 | inconclusive | — | — | null | 未评估 | no_gate.json |
| 235159 | inconclusive | — | — | null | 未评估 | no_gate.json |
| 000002 | inconclusive | — | — | null | 未评估 | no_gate.json |
| 001005 | rejected | false | false | measured | 已实测·不稳定 | comparison.json |
| 002004 | rejected | false | false | measured | 已实测·不稳定 | comparison.json |
| 003246 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 004224 | rejected | false | false | measured | 已实测·不稳定 | comparison.json |
| 010202 | rejected | false | false | measured | 已实测·不稳定 | comparison.json |
| 011837 | rejected | false | false | measured | 已实测·不稳定 | comparison.json |
| 013045 | rejected | false | false | measured | 已实测·不稳定 | comparison.json |
| 014232 | rejected | false | false | measured | 已实测·不稳定 | comparison.json |
| 015313 | rejected | false | false | measured | 已实测·不稳定 | comparison.json |
| 021313 | rejected | false | false | measured | 已实测·不稳定 | comparison.json |
| 022341 | inconclusive | false | false | measured | 已实测·不稳定 | comparison.json |
| 023149 | inconclusive | false | false | measured | 已实测·不稳定 | comparison.json |
| 024007 | rejected | — | — | null | 未评估 | no_gate.json |
| 025020 | rejected | — | — | null | 未评估 | no_gate.json |
| 030001 | rejected | false | false | measured | 已实测·不稳定 | comparison.json |
| 031012 | rejected | false | false | measured | 已实测·不稳定 | comparison.json |
| 032007 | rejected | — | — | null | 未评估 | no_gate.json |
| 033005 | accepted | true | true | measured | 已实测·干净 | comparison.json |
| 034002 | rejected | — | — | null | 未评估 | no_gate.json |
| 035008 | rejected | false | false | measured | 已实测·不稳定 | comparison.json |
| 040005 | timeout | — | — | null | 未评估 | no_gate.json |
| 041002 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 042106 | rejected | — | — | null | 未评估 | no_gate.json |
| 043003 | rejected | — | — | null | 未评估 | no_gate.json |
| 044001 | rejected | — | — | null | 未评估 | no_gate.json |
| 045010 | rejected | — | — | null | 未评估 | no_gate.json |
| 050006 | rejected | — | — | null | 未评估 | no_gate.json |
| 051007 | rejected | — | — | null | 未评估 | no_gate.json |
| 052002 | rejected | — | — | null | 未评估 | no_gate.json |
| 053002 | rejected | false | false | measured | 已实测·不稳定 | comparison.json |
| 054006 | rejected | — | — | null | 未评估 | no_gate.json |
| 055007 | rejected | — | — | null | 未评估 | no_gate.json |
| 060005 | rejected | — | — | null | 未评估 | no_gate.json |
| 061001 | rejected | false | false | measured | 已实测·不稳定 | comparison.json |
| 062016 | rejected | — | — | null | 未评估 | no_gate.json |
| 063015 | rejected | — | — | null | 未评估 | no_gate.json |
| 064018 | rejected | — | — | null | 未评估 | no_gate.json |
| 065005 | rejected | — | — | null | 未评估 | no_gate.json |
| 070002 | rejected | — | — | null | 未评估 | no_gate.json |
| 071007 | rejected | — | — | null | 未评估 | no_gate.json |
| 072010 | rejected | — | — | null | 未评估 | no_gate.json |
| 073009 | rejected | — | — | null | 未评估 | no_gate.json |
| 074047 | rejected | — | — | null | 未评估 | no_gate.json |
| 075006 | rejected | — | — | null | 未评估 | no_gate.json |
| 080017 | rejected | — | — | null | 未评估 | no_gate.json |
| 081007 | rejected | — | — | null | 未评估 | no_gate.json |
| 082007 | rejected | — | — | null | 未评估 | no_gate.json |
| 083004 | rejected | — | — | null | 未评估 | no_gate.json |
| 084003 | rejected | — | — | null | 未评估 | no_gate.json |
| 085003 | rejected | — | — | null | 未评估 | no_gate.json |
| 090007 | rejected | — | — | null | 未评估 | no_gate.json |
| 091850 | rejected | — | — | null | 未评估 | no_gate.json |
| 092358 | rejected | — | — | null | 未评估 | no_gate.json |
| 093001 | rejected | — | — | null | 未评估 | no_gate.json |
| 094005 | rejected | — | — | null | 未评估 | no_gate.json |
| 095007 | rejected | — | — | null | 未评估 | no_gate.json |
| 100002 | rejected | — | — | null | 未评估 | no_gate.json |
| 101001 | rejected | — | — | null | 未评估 | no_gate.json |
| 102001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 103001 | rejected | — | — | null | 未评估 | no_gate.json |
| 104001 | rejected | — | — | null | 未评估 | no_gate.json |
| 105002 | rejected | — | — | null | 未评估 | no_gate.json |
| 110003 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 111224 | rejected | false | false | measured | 已实测·不稳定 | comparison.json |
| 112156 | rejected | — | — | null | 未评估 | no_gate.json |
| 113001 | rejected | — | — | null | 未评估 | no_gate.json |
| 114004 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 115006-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 120009 | rejected | — | — | null | 未评估 | no_gate.json |
| 121012 | rejected | — | — | null | 未评估 | no_gate.json |
| 122008 | rejected | false | false | measured | 已实测·不稳定 | comparison.json |
| 123009 | rejected | false | false | measured | 已实测·不稳定 | comparison.json |
| 124004 | rejected | — | — | null | 未评估 | no_gate.json |
| 125002 | rejected | false | false | measured | 已实测·不稳定 | comparison.json |
| 130001 | rejected | true | true | measured | 已实测·干净 | comparison.json |
| 131004 | rejected | — | — | null | 未评估 | no_gate.json |
| 132013 | rejected | — | — | null | 未评估 | no_gate.json |
| 133009 | rejected | — | — | null | 未评估 | no_gate.json |
| 134001 | rejected | — | — | null | 未评估 | no_gate.json |
| 135001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 140010 | rejected | — | — | null | 未评估 | no_gate.json |
| 141004 | rejected | — | — | null | 未评估 | no_gate.json |
| 142005 | rejected | — | — | null | 未评估 | no_gate.json |
| 143007 | rejected | — | — | null | 未评估 | no_gate.json |
| 144009 | rejected | — | — | null | 未评估 | no_gate.json |
| 145007 | rejected | — | — | null | 未评估 | no_gate.json |
| 150001 | rejected | — | — | null | 未评估 | no_gate.json |
| 151003 | rejected | — | — | null | 未评估 | no_gate.json |
| 152040 | rejected | — | — | null | 未评估 | no_gate.json |
| 153003 | rejected | — | — | null | 未评估 | no_gate.json |
| 154001 | rejected | — | — | null | 未评估 | no_gate.json |
| 155005 | rejected | — | — | null | 未评估 | no_gate.json |
| 160004 | rejected | — | — | null | 未评估 | no_gate.json |
| 161004 | rejected | — | — | null | 未评估 | no_gate.json |
| 162026 | rejected | — | — | null | 未评估 | no_gate.json |
| 163054 | rejected | — | — | null | 未评估 | no_gate.json |
| 164007-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 165004 | rejected | — | — | null | 未评估 | no_gate.json |
| 170004 | rejected | — | — | null | 未评估 | no_gate.json |
| 171026 | rejected | — | — | null | 未评估 | no_gate.json |
| 172202 | rejected | — | — | null | 未评估 | no_gate.json |
| 173001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 174001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 175001-r3 | rejected | — | — | null | 未评估 | no_gate.json |
| 180001 | rejected | — | — | null | 未评估 | no_gate.json |
| 181001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 182004 | rejected | — | — | null | 未评估 | no_gate.json |
| 183006 | rejected | — | — | null | 未评估 | no_gate.json |
| 184006 | rejected | — | — | null | 未评估 | no_gate.json |
| 185007 | rejected | — | — | null | 未评估 | no_gate.json |
| 190001 | rejected | — | — | null | 未评估 | no_gate.json |
| 191001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 192004 | rejected | — | — | null | 未评估 | no_gate.json |
| 193152 | rejected | — | — | null | 未评估 | no_gate.json |
| 194001 | rejected | — | — | null | 未评估 | no_gate.json |
| 195002 | rejected | — | — | null | 未评估 | no_gate.json |
| 200017 | rejected | — | — | null | 未评估 | no_gate.json |
| 201001 | rejected | — | — | null | 未评估 | no_gate.json |
| 202001 | rejected | — | — | null | 未评估 | no_gate.json |
| 203024 | rejected | — | — | null | 未评估 | no_gate.json |
| 204007 | rejected | — | — | null | 未评估 | no_gate.json |
| 205005 | rejected | — | — | null | 未评估 | no_gate.json |
| 210001 | rejected | — | — | null | 未评估 | no_gate.json |
| 211001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 212001 | rejected | — | — | null | 未评估 | no_gate.json |
| 213001 | rejected | — | — | null | 未评估 | no_gate.json |
| 214003 | rejected | — | — | null | 未评估 | no_gate.json |
| 215001 | rejected | — | — | null | 未评估 | no_gate.json |
| 220003-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 221002 | rejected | — | — | null | 未评估 | no_gate.json |
| 222003 | rejected | — | — | null | 未评估 | no_gate.json |
| 223109 | rejected | — | — | null | 未评估 | no_gate.json |
| 224006 | rejected | — | — | null | 未评估 | no_gate.json |
| 225004 | rejected | — | — | null | 未评估 | no_gate.json |
| 230657 | rejected | — | — | null | 未评估 | no_gate.json |
| 232400 | rejected | — | — | null | 未评估 | no_gate.json |
| 233455 | rejected | — | — | null | 未评估 | no_gate.json |
| 234127 | rejected | — | — | null | 未评估 | no_gate.json |
| 235003 | rejected | — | — | null | 未评估 | no_gate.json |
| 000053 | rejected | — | — | null | 未评估 | no_gate.json |
| 001003 | rejected | — | — | null | 未评估 | no_gate.json |
| 002002 | rejected | — | — | null | 未评估 | no_gate.json |
| 003409 | rejected | — | — | null | 未评估 | no_gate.json |
| 004244 | rejected | — | — | null | 未评估 | no_gate.json |
| 005001 | rejected | — | — | null | 未评估 | no_gate.json |
| 010001 | rejected | — | — | null | 未评估 | no_gate.json |
| 011001 | rejected | — | — | null | 未评估 | no_gate.json |
| 012001 | rejected | — | — | null | 未评估 | no_gate.json |
| 013006 | rejected | — | — | null | 未评估 | no_gate.json |
| 014012 | rejected | — | — | null | 未评估 | no_gate.json |
| 015003 | timeout | — | — | null | 未评估 | no_gate.json |
| 020001 | rejected | — | — | null | 未评估 | no_gate.json |
| 021335 | rejected | — | — | null | 未评估 | no_gate.json |
| 022102 | rejected | — | — | null | 未评估 | no_gate.json |
| 023001 | rejected | — | — | null | 未评估 | no_gate.json |
| 024003 | rejected | — | — | null | 未评估 | no_gate.json |
| 025204 | timeout | — | — | null | 未评估 | no_gate.json |
| 030253 | rejected | — | — | null | 未评估 | no_gate.json |
| 115004 | rejected | — | — | null | 未评估 | no_gate.json |
| 120002 | rejected | — | — | null | 未评估 | no_gate.json |
| 121001 | rejected | — | — | null | 未评估 | no_gate.json |
| 122004 | rejected | — | — | null | 未评估 | no_gate.json |
| 123001 | rejected | — | — | null | 未评估 | no_gate.json |
| 124002 | rejected | — | — | null | 未评估 | no_gate.json |
| 125017 | rejected | — | — | null | 未评估 | no_gate.json |
| 130001-r2 | timeout | — | — | null | 未评估 | no_gate.json |
| 131004-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 132005 | rejected | — | — | null | 未评估 | no_gate.json |
| 133019 | rejected | — | — | null | 未评估 | no_gate.json |
| 134001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 135001-r3 | rejected | — | — | null | 未评估 | no_gate.json |
| 140001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 141001 | rejected | — | — | null | 未评估 | no_gate.json |
| 142553 | rejected | — | — | null | 未评估 | no_gate.json |
| 143210 | rejected | — | — | null | 未评估 | no_gate.json |
| 144001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 145001 | rejected | — | — | null | 未评估 | no_gate.json |
| 150002 | rejected | — | — | null | 未评估 | no_gate.json |
| 151005 | rejected | — | — | null | 未评估 | no_gate.json |
| 152006 | rejected | — | — | null | 未评估 | no_gate.json |
| 153003-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 154001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 155001 | rejected | — | — | null | 未评估 | no_gate.json |
| 160002 | rejected | — | — | null | 未评估 | no_gate.json |
| 161001 | rejected | — | — | null | 未评估 | no_gate.json |
| 162003 | rejected | — | — | null | 未评估 | no_gate.json |
| 163002-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 164218 | rejected | — | — | null | 未评估 | no_gate.json |
| 165004-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 170002 | rejected | — | — | null | 未评估 | no_gate.json |
| 171001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 172002-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 173002 | rejected | — | — | null | 未评估 | no_gate.json |
| 174001-r3 | rejected | — | — | null | 未评估 | no_gate.json |
| 175002 | rejected | — | — | null | 未评估 | no_gate.json |
| 180002-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 181001-r3 | rejected | — | — | null | 未评估 | no_gate.json |
| 182001 | rejected | — | — | null | 未评估 | no_gate.json |
| 183002 | rejected | — | — | null | 未评估 | no_gate.json |
| 184002 | rejected | — | — | null | 未评估 | no_gate.json |
| 185002 | rejected | — | — | null | 未评估 | no_gate.json |
| 190001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 191001-r3 | rejected | — | — | null | 未评估 | no_gate.json |
| 192001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 193002 | rejected | — | — | null | 未评估 | no_gate.json |
| 194001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 195001 | rejected | — | — | null | 未评估 | no_gate.json |
| 200002 | rejected | — | — | null | 未评估 | no_gate.json |
| 201001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 202001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 203003 | rejected | — | — | null | 未评估 | no_gate.json |
| 204005 | rejected | — | — | null | 未评估 | no_gate.json |
| 205004 | rejected | — | — | null | 未评估 | no_gate.json |
| 210005 | rejected | — | — | null | 未评估 | no_gate.json |
| 211003 | rejected | — | — | null | 未评估 | no_gate.json |
| 212002-r2 | timeout | — | — | null | 未评估 | no_gate.json |
| 213044 | rejected | — | — | null | 未评估 | no_gate.json |
| 214003-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 215002-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 220001 | rejected | — | — | null | 未评估 | no_gate.json |
| 221001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 222002-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 223001 | rejected | — | — | null | 未评估 | no_gate.json |
| 224001 | rejected | — | — | null | 未评估 | no_gate.json |
| 225001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 230001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 231001 | rejected | — | — | null | 未评估 | no_gate.json |
| 232002-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 233001 | rejected | — | — | null | 未评估 | no_gate.json |
| 234001 | rejected | — | — | null | 未评估 | no_gate.json |
| 235001 | rejected | — | — | null | 未评估 | no_gate.json |
| 000001 | rejected | — | — | null | 未评估 | no_gate.json |
| 001001 | rejected | — | — | null | 未评估 | no_gate.json |
| 002006 | rejected | — | — | null | 未评估 | no_gate.json |
| 003003 | rejected | — | — | null | 未评估 | no_gate.json |
| 004002 | rejected | — | — | null | 未评估 | no_gate.json |
| 005001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 010003 | rejected | — | — | null | 未评估 | no_gate.json |
| 011001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 012001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 013001 | rejected | — | — | null | 未评估 | no_gate.json |
| 014002 | rejected | — | — | null | 未评估 | no_gate.json |
| 015001 | rejected | — | — | null | 未评估 | no_gate.json |
| 020002 | rejected | — | — | null | 未评估 | no_gate.json |
| 021001 | rejected | — | — | null | 未评估 | no_gate.json |
| 022001 | rejected | — | — | null | 未评估 | no_gate.json |
| 023003 | rejected | — | — | null | 未评估 | no_gate.json |
| 024003-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 025004 | rejected | — | — | null | 未评估 | no_gate.json |
| 030003 | rejected | — | — | null | 未评估 | no_gate.json |
| 031107 | rejected | — | — | null | 未评估 | no_gate.json |
| 032001 | rejected | — | — | null | 未评估 | no_gate.json |
| 033002 | rejected | — | — | null | 未评估 | no_gate.json |
| 034003 | rejected | — | — | null | 未评估 | no_gate.json |
| 035003 | rejected | — | — | null | 未评估 | no_gate.json |
| 040004 | rejected | — | — | null | 未评估 | no_gate.json |
| 041003 | rejected | — | — | null | 未评估 | no_gate.json |
| 042002 | rejected | — | — | null | 未评估 | no_gate.json |
| 043001 | rejected | — | — | null | 未评估 | no_gate.json |
| 044001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 045001 | rejected | — | — | null | 未评估 | no_gate.json |
| 050002 | rejected | — | — | null | 未评估 | no_gate.json |
| 051001 | rejected | — | — | null | 未评估 | no_gate.json |
| 052002-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 053001 | rejected | — | — | null | 未评估 | no_gate.json |
| 054045 | rejected | — | — | null | 未评估 | no_gate.json |
| 055001 | rejected | — | — | null | 未评估 | no_gate.json |
| 060001 | rejected | — | — | null | 未评估 | no_gate.json |
| 061002 | rejected | — | — | null | 未评估 | no_gate.json |
| 062002 | rejected | — | — | null | 未评估 | no_gate.json |
| 063001 | rejected | — | — | null | 未评估 | no_gate.json |
| 064003 | rejected | — | — | null | 未评估 | no_gate.json |
| 065002 | rejected | — | — | null | 未评估 | no_gate.json |
| 070003-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 071002-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 072013 | rejected | — | — | null | 未评估 | no_gate.json |
| 073002 | rejected | — | — | null | 未评估 | no_gate.json |
| 074001 | rejected | — | — | null | 未评估 | no_gate.json |
| 075002-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 080001 | rejected | — | — | null | 未评估 | no_gate.json |
| 081001 | rejected | — | — | null | 未评估 | no_gate.json |
| 082002 | rejected | — | — | null | 未评估 | no_gate.json |
| 083001 | rejected | — | — | null | 未评估 | no_gate.json |
| 084001 | rejected | — | — | null | 未评估 | no_gate.json |
| 085001 | rejected | — | — | null | 未评估 | no_gate.json |
| 090002 | rejected | — | — | null | 未评估 | no_gate.json |
| 091001 | rejected | — | — | null | 未评估 | no_gate.json |
| 092002 | rejected | — | — | null | 未评估 | no_gate.json |
| 093002 | rejected | — | — | null | 未评估 | no_gate.json |
| 094002 | rejected | — | — | null | 未评估 | no_gate.json |
| 095001 | rejected | — | — | null | 未评估 | no_gate.json |
| 100001 | rejected | — | — | null | 未评估 | no_gate.json |
| 101015 | rejected | — | — | null | 未评估 | no_gate.json |
| 102123 | rejected | — | — | null | 未评估 | no_gate.json |
| 103018 | rejected | — | — | null | 未评估 | no_gate.json |
| 104017 | rejected | — | — | null | 未评估 | no_gate.json |
| 105001 | rejected | — | — | null | 未评估 | no_gate.json |
| 110001 | rejected | — | — | null | 未评估 | no_gate.json |
| 111001 | rejected | — | — | null | 未评估 | no_gate.json |
| 112003 | rejected | — | — | null | 未评估 | no_gate.json |
| 113001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 114001 | rejected | — | — | null | 未评估 | no_gate.json |
| 115006-r3 | rejected | — | — | null | 未评估 | no_gate.json |
| 120046 | rejected | — | — | null | 未评估 | no_gate.json |
| 121056 | rejected | — | — | null | 未评估 | no_gate.json |
| 122042 | rejected | — | — | null | 未评估 | no_gate.json |
| 123025 | rejected | — | — | null | 未评估 | no_gate.json |
| 124020 | rejected | — | — | null | 未评估 | no_gate.json |
| 125020 | rejected | — | — | null | 未评估 | no_gate.json |
| 130001-r3 | rejected | — | — | null | 未评估 | no_gate.json |
| 131031 | rejected | — | — | null | 未评估 | no_gate.json |
| 132024 | rejected | — | — | null | 未评估 | no_gate.json |
| 133031 | rejected | — | — | null | 未评估 | no_gate.json |
| 134048 | rejected | — | — | null | 未评估 | no_gate.json |
| 135001-r4 | rejected | — | — | null | 未评估 | no_gate.json |
| 140001-r3 | rejected | — | — | null | 未评估 | no_gate.json |
| 141001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 142002 | rejected | — | — | null | 未评估 | no_gate.json |
| 143002 | rejected | — | — | null | 未评估 | no_gate.json |
| 144001-r3 | rejected | — | — | null | 未评估 | no_gate.json |
| 145001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 150002-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 151002 | rejected | — | — | null | 未评估 | no_gate.json |
| 152005 | rejected | — | — | null | 未评估 | no_gate.json |
| 153004 | rejected | — | — | null | 未评估 | no_gate.json |
| 154002 | rejected | — | — | null | 未评估 | no_gate.json |
| 155001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 160002-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 161001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 162002 | rejected | — | — | null | 未评估 | no_gate.json |
| 163001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 164002 | rejected | — | — | null | 未评估 | no_gate.json |
| 165001 | rejected | — | — | null | 未评估 | no_gate.json |
| 170002-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 171001-r3 | rejected | — | — | null | 未评估 | no_gate.json |
| 172004 | rejected | — | — | null | 未评估 | no_gate.json |
| 173004 | rejected | — | — | null | 未评估 | no_gate.json |
| 174005 | rejected | — | — | null | 未评估 | no_gate.json |
| 175433 | rejected | — | — | null | 未评估 | no_gate.json |
| 180007 | rejected | — | — | null | 未评估 | no_gate.json |
| 181004 | rejected | — | — | null | 未评估 | no_gate.json |
| 182001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 183701 | rejected | — | — | null | 未评估 | no_gate.json |
| 184003 | rejected | — | — | null | 未评估 | no_gate.json |
| 185004 | rejected | — | — | null | 未评估 | no_gate.json |
| 190004 | rejected | — | — | null | 未评估 | no_gate.json |
| 191001-r4 | rejected | — | — | null | 未评估 | no_gate.json |
| 192002 | rejected | — | — | null | 未评估 | no_gate.json |
| 193002-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 194003 | rejected | — | — | null | 未评估 | no_gate.json |
| 195001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 200001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 201001-r3 | rejected | — | — | null | 未评估 | no_gate.json |
| 202001-r3 | rejected | — | — | null | 未评估 | no_gate.json |
| 203001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 204557 | rejected | — | — | null | 未评估 | no_gate.json |
| 205454 | rejected | — | — | null | 未评估 | no_gate.json |
| 210057 | rejected | — | — | null | 未评估 | no_gate.json |
| 211004 | rejected | — | — | null | 未评估 | no_gate.json |
| 212002-r3 | rejected | — | — | null | 未评估 | no_gate.json |
| 213002-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 214108 | rejected | — | — | null | 未评估 | no_gate.json |
| 215001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 220002 | rejected | — | — | null | 未评估 | no_gate.json |
| 221002-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 222002-r3 | rejected | — | — | null | 未评估 | no_gate.json |
| 223002-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 224001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 225001-r3 | rejected | — | — | null | 未评估 | no_gate.json |
| 230001-r3 | rejected | — | — | null | 未评估 | no_gate.json |
| 231001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 232002-r3 | rejected | — | — | null | 未评估 | no_gate.json |
| 233002-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 234002 | rejected | — | — | null | 未评估 | no_gate.json |
| 235002 | rejected | — | — | null | 未评估 | no_gate.json |
| 000002-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 001245 | rejected | — | — | null | 未评估 | no_gate.json |
| 002002-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 003002 | rejected | — | — | null | 未评估 | no_gate.json |
| 004003 | rejected | — | — | null | 未评估 | no_gate.json |
| 005005 | rejected | — | — | null | 未评估 | no_gate.json |
| 010003-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 011005 | rejected | — | — | null | 未评估 | no_gate.json |
| 012002 | rejected | — | — | null | 未评估 | no_gate.json |
| 013001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 014001 | rejected | — | — | null | 未评估 | no_gate.json |
| 015002 | rejected | — | — | null | 未评估 | no_gate.json |
| 020230 | rejected | — | — | null | 未评估 | no_gate.json |
| 021148 | rejected | — | — | null | 未评估 | no_gate.json |
| 022048 | rejected | — | — | null | 未评估 | no_gate.json |
| 023001-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 024001 | rejected | — | — | null | 未评估 | no_gate.json |
| 025106 | rejected | — | — | null | 未评估 | no_gate.json |
| 030014 | rejected | — | — | null | 未评估 | no_gate.json |
| 031002 | rejected | — | — | null | 未评估 | no_gate.json |
| 032004 | rejected | — | — | null | 未评估 | no_gate.json |
| 033004 | rejected | — | — | null | 未评估 | no_gate.json |
| 034007 | rejected | — | — | null | 未评估 | no_gate.json |
| 035003-r2 | rejected | — | — | null | 未评估 | no_gate.json |
| 040003 | rejected | — | — | null | 未评估 | no_gate.json |
| 041111 | rejected | — | — | null | 未评估 | no_gate.json |
| 042038 | rejected | — | — | null | 未评估 | no_gate.json |
| 044622 | rejected | — | — | null | 未评估 | no_gate.json |
| 050305 | rejected | — | — | null | 未评估 | no_gate.json |
| 051535 | rejected | — | — | null | 未评估 | no_gate.json |
| 052732 | rejected | — | — | null | 未评估 | no_gate.json |
| 053913 | rejected | — | — | null | 未评估 | no_gate.json |
| 055120 | rejected | — | — | null | 未评估 | no_gate.json |
| 060803 | rejected | — | — | null | 未评估 | no_gate.json |
| 062103 | rejected | — | — | null | 未评估 | no_gate.json |
| 063442 | rejected | — | — | null | 未评估 | no_gate.json |
| 064852 | rejected | — | — | null | 未评估 | no_gate.json |
| 070322 | rejected | — | — | null | 未评估 | no_gate.json |
| 071710 | rejected | — | — | null | 未评估 | no_gate.json |
| 073349 | rejected | — | — | null | 未评估 | no_gate.json |
| 075238 | rejected | — | — | null | 未评估 | no_gate.json |

ledger digest: `sha256:21a1aa286612c371634ca13ce9b66b4ee9e85b8bb824081aa8d3b0a78fce42a9`

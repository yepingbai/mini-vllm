# mini-vllm CPU 极限优化章程

> 状态：v1.0（2026-11-30）
> 适用范围：`Qwen/Qwen3-0.6B` 在本机 CPU 上的推理性能优化。
> 本文只定义**大目标、边界和决策原则**；执行细节见
> [`TEAM_PROTOCOL.md`](TEAM_PROTOCOL.md)、[`RELEASE_STANDARD.md`](RELEASE_STANDARD.md)、
> [`CYCLE_RUNBOOK.md`](CYCLE_RUNBOOK.md)。

---

## 1. 一句话目标

在**不改变 greedy 输出**、不牺牲正确性的前提下，把 mini-vllm 在单机 CPU 上跑
Qwen3-0.6B 的推理速度做到该硬件的实际极限，并让每一次性能变化都有可复现、
可审计、同机对照的证据。

## 2. 量化目标

固定基线（`prerelease`，2026-11-30，见 `benchmarks/ledger/`）：

| 指标 | 基线 | 第一阶段目标 | 极限目标 |
| --- | ---: | ---: | ---: |
| decode B=1（tok/s） | ~5.4 | ≥ 10（1.8×） | ≥ 20（3.7×） |
| decode B=8（tok/s） | ~28 | ≥ 45（1.6×） | ≥ 90（3.2×） |
| prefill 512 TTFT（ms） | ~730 | ≤ 500 | ≤ 250 |
| golden 精确匹配 | 100% | 100% | 100% |
| 单元测试 | 全绿 | 全绿 | 全绿 |

目标按**几何平均加速比**（B1、B8、prefill 三项）考核，避免只刷一个场景。
第一阶段目标对应 `perf_index ≥ 1.6`；任何单项回退超过 2% 都不能合入。

> “极限”是方向，不是许可证。每一轮只允许一个可解释的变量，宁可慢一点，
> 也不允许用不可复现的调参、随机种子或环境噪声冒充提升。

## 3. 不可牺牲的约束

1. **输出正确性**：默认 fp32 + greedy 路径必须与冻结 golden 数据逐 token 一致。
   任何近似数值方案（量化、低精度 KV 等）必须单独提案、单独门禁，默认不合入。
2. **不改模型语义**：不换模型、不裁剪层、不改 tokenizer、不降低 `max_model_len`
   来“跑分”。
3. **不碰 main**：所有自动化和实验只允许在 `bench-dev-*` / `prerelease` 上。
   `main` 只接受人工发起、人工审批的 release PR。
4. **同机同口径**：性能数字必须来自同一台机器、同一模型文件、同一线程配置，
   并与**同一轮测出的 baseline** 成对比较；禁止拿历史绝对值和今天绝对值直接比。
5. **单写者**：同一时刻只允许一个优化周期写工作区、跑基准。并发周期必须跳过。
6. **可回滚**：每个合入 prerelease 的提交必须能单独 revert；不得引入不可逆的
   数据/权重格式变更。
7. **零新增重依赖**：不引入新的运行时依赖；基准工具只依赖 torch/transformers
   和标准库。新增开发依赖需 TL 书面批准。

## 4. 分支拓扑

```
main                         ← 人工 release only；自动化永不直接写
└── prerelease               ← 自动回合的唯一合入目标；保持可发布
    ├── bench-dev-improved-113000-agent1   ← 每个 10 分钟周期一条
    ├── bench-dev-improved-114000-agent2
    └── ...
```

- 周期分支从 `prerelease` 最新提交切出。
- 周期内可以多次 commit，但合并前必须 squash 或保持线性历史。
- 合入 prerelease 用 fast-forward 或 `--no-ff` 均可，但必须保留 gate 记录链接。
- 失败分支**保留**（本地和远端），作为负结果证据；不删除、不改写历史。

## 5. 每轮的唯一变量原则

一轮只回答一个问题：

> “把 X 从 A 改成 B，在固定负载下，B1/B8/prefill 是否变快，golden 是否不变？”

禁止同一轮同时做：算法重写 + 线程默认值调整 + 依赖升级 + 格式变更。
如果一个提案必须依赖另一个未合入的提案，标记 `depends_on`，等前置合入后再做。

## 6. 性能口径（唯一主口径）

- **L1 引擎层**：直接驱动 `LLMEngine.step()`，不含 HTTP/SSE/反解。
- 固定负载：
  - `decode_b1`：128 prompt tokens，生成 16 tokens，B=1，greedy，`ignore_eos`。
  - `decode_b8`：8 条**不同**的 128-token prompt，各生成 16 tokens。
  - `prefill_512`：512-token prompt，生成 1 token，取 TTFT。
- 固定环境：fp32、`torch.set_num_threads(8)`、`OMP/MKL=8`、`interop=1`、
  `kvcache_block_size=32`、`num_kvcache_blocks=256`、`max_model_len=2048`、`enforce_eager=True`。
  （容量下限为 `ceil(max_model_len/block_size)=64` 块；`max_model_len` 若不显式设为 2048 而沿用
  模型自身上限 40960，同样的 256 块会在配置阶段被拒绝。）
- 主指标：decode 阶段 `decode_tok_s`（从 batch 首个 token 到最后一个 token 的
  窗口内，Σ生成 token / 窗口时长，**剔除 prefill/TTFT**）与 prefill `ttft_ms`。
  同时保留 `out_tok_s`（整段墙钟）作参考，但它会重复计入 prefill，不作为主判据。
- 去噪：每轮跑 **case 级 ABBA/BAAB × 4 个 round**（baseline/candidate 各 1 个常驻热引擎进
  程，每轮每侧采 2 个样本）；取全部样本中位数；CV > 8% 判噪声并直接拒绝
  （门禁无自动重测；要重测必须人工重跑）。
- 复现性：每个 round 单独算几何均值；规范要求**全部** >1.0，但门禁实现只查
  `median(round perf_index) > 1.0`（`scripts/run_gate.py:434-448`，判定在 `:446`），传 `--no-consistency`
  可整条跳过。收紧到"全部"属于改门禁语义，需单独提案。
- 详细门禁见 [`RELEASE_STANDARD.md`](RELEASE_STANDARD.md)。

## 7. 团队与决策权

| 角色 | 数量 | 决策权 |
| --- | ---: | --- |
| Program Manager（调度器所在的 root agent） | 1 | 守门、编排、记录；不代替 TL 做技术裁决 |
| Tech Leader（TL） | 1 | 提案批准/否决、门禁解释、合入 prerelease 签字 |
| 干活 Agent（8 个专业方向） | 8 | 只能提案；获批后施工；不得自行合入 |

**硬规则：干活 Agent 必须先提交结构化提案，TL 明确回复 `APPROVED` 后才能改代码。**
未获批的改动一律视为越权，直接丢弃并记录。

## 8. 节奏

- 调度器每 10 分钟投递一次周期任务。
- 周期预算：取证/提案 ≤ 3 min，TL 裁决 ≤ 1 min，施工 ≤ 4 min，门禁 ≤ 4 min。
- 超出预算时：保留分支和中间结果，不合入。台账行写 `decision: "timeout"`，产物（`no_gate.json`）的 `decision` 仍写 `rejected`，超时只体现在 `failure_reasons: ["construction_timeout"]`
  （`RELEASE_STANDARD.md:305-310` 的对照表；实例 `075806`：行 `timeout`、产物 `rejected`、两边都有 `construction_timeout`）。行和产物里都没有 `status` 字段——按 `status=timeout` 去找只会扑空。
- 若上一周期仍持锁，本周期**不启动**，输出 `cycle skipped: lock_busy` 后退出（`CYCLE_RUNBOOK.md:33`）。
  这是有意为之：并发跑 benchmark 的数字不可信。

## 9. 成功与失败的定义

**一轮成功**（可合入 prerelease）：
- TL 批准；
- 单测全绿；
- golden 100% 一致；
- 同轮成对门禁 `perf_index ≥ 1.03`；
- B1、B8 均不低于 baseline 的 98%，prefill TTFT 不高于 105.26%（`1/0.95`）；
- 无新增依赖、无越界文件、可回滚。

**一轮失败但仍有价值**：
- 提案被否；
- 实现后性能不达标；
- 精度/测试失败；
- 超时或环境噪声超标。

失败轮次也必须写 ledger（`decision: "rejected"`，没有门禁可跑写 `timeout`；行里没有 `accepted` 字段），并在分支上保留证据。
**负结果不是垃圾，是下一轮不再走弯路的依据。**

## 10. 发版原则

- `prerelease` 是“可发布候选”，不是“随便合”。
- 连续 3 个 accepted 周期、全量 core 基准、24h soak、全量 golden、人工审批，
  才允许 `prerelease → main` 的 release PR。
- 详细标准见 [`RELEASE_STANDARD.md`](RELEASE_STANDARD.md)。
- **审慎发版：没有回滚方案就不发；没有精度回顾就不发；没有性能回顾就不发。**

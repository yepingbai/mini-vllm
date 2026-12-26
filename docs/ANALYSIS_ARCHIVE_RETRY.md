# 存档里还有没有能落地的东西？（"重跑一发旧近失"这一近路的审计）

问题很具体。连续 6 轮被判拒（112156、113001、114004、115006-r2 加更早的 105002、110003、111224）之后，
通往一次落地的**最便宜**想法不是写新代码，而是：从 `benchmarks/ledger/` 里挑一条
`perf_index >= 1.03` 但只因为**一个噪声格**被拒的旧记录，换一发新 draw（≈200 s）再烧一次门。
200 s 对比"必须挣到 +3%"的代码改动，看起来便宜十倍。

本文档回答这个想法值不值：**不值得，这条路已经走完了**——三条候选全部死亡，且各有决定性证据。

复现：`benchmarks/results/gates/120009/archive_retry_audit.py` →
`archive_retry_audit.json`；023005 的机制复核：`head_tile_vs_panel.py` → `head_tile_vs_panel.json`。

## 1. 总体：366 条账本行的分类

| 量 | 值 |
| --- | --- |
| ledger 行数 | 366 |
| accepted | 11 |
| `perf_index >= 1.03` 但未合并（近失池） | **17** |
| 环境类（worktree 脏 / 样本不足）唯一原因 | **0** |
| 单格 CV 唯一原因（111224 的形状） | **3** |

近失池的失败原因族（可多族并存）：`cell_cv` 16、`case_floor` 8、`rounds_not_consistent` 1。

两条读法：

1. **没有任何一条是被"环境"挡掉的。** 17 条全是测量本身说"这个效应不在"（CV 不可信、格地板破、
   轮次不一致）。所以没有"只要机器安静点就能过"的存档候选——这与 122003 的结论一致
   （`ANALYSIS_AA_QUIET_HOST`：安静主机买不到稳定度）。
2. 真正"点估计很好看、只被一个 CV 格否掉"的只有 3 条，正是下一节逐个结案的三个。

## 2. 三条候选，逐个结案

### 2.1 `011837` — pi 1.1006，`decode_b8.baseline.ttft_cv=0.082>0.08`

分支 `bench-dev-improved-011837-agent1`，提案 `prefill-011837`，属于**scoped prefill widen 家族**
（`b454f53+80d7a17`）。这个家族已被 095007 直接判死：12 发重抽只复现 2 发，在位成对实测
**0.9206**（−8%）。1.1006 是这个家族的乐观尾部，不是效应。**死。**

### 2.2 `023005` — pi 1.0353（上一发 1.055），`decode_b8.candidate.primary_tok_s_cv=0.123>0.08`

分支 `bench-dev-improved-023005-agent1`（`a37275e`），提案 `gemm-linear-023005`：
**LM-head 词表按 16 MB 分块 `F.linear`**，让 MKL 的 B-pack 留在 L3，而不是每次调用把 622 MB
B 操作数重新 pack。这是近失池里唯一一条**真实代码 delta**，也是唯一看起来值得重跑的。

但它的前提在今天的代码上已经不成立：`ParallelLMHead.forward` 不再调 `F.linear`，而是走
`mini_vllm/layers/linear.py::_linear` 的解码快路径——把 622 MB 权重按
`[4, 37984, 1024].transpose(1, 2)` 做成**零拷贝视图**，再把 4 个 panel GEMM 塞进 `torch.bmm`。
也就是说，**根本没有 B-pack 需要留在 L3**。

实测（同一进程、同一张 622 MB fp32 张量、每 rep 交替臂序、min-of-5、8 线程）：

| M | shipped `_linear`（4-panel bmm） | 023005 分块 `F.linear` | 裸 `F.linear` | 分块/shipped | 裸/shipped |
| --- | --- | --- | --- | --- | --- |
| 1 | **11.29 ms** | 36.67 ms | 34.25 ms | 3.25× | 3.03× |
| 2 | **15.07 ms** | 20.37 ms | 27.56 ms | 1.35× | 1.83× |
| 8 | **19.60 ms** | 37.57 ms | 57.41 ms | 1.92× | 2.93× |

三条读法：

* 裸 `F.linear` 在 M=8 是 **57.41 ms**，与 023005 账本里的"57 ms"几乎逐毫秒吻合 ⇒ 测的就是同一个形状，
  不是苹果比橘子。
* 它当年的"35 ms"分块读数今天在 37.57 ms（机器/负载点差异），但**无关紧要**：shipped 已经是
  19.60 ms，比分块快 1.92×，M=1 更是快 3.25×。
* 所以把那个补丁 rebase 到今天的分支上不是"重跑一发"，而是**引入一次回退**。它想省的那次 pack
  （pack-write + pack-read + weight-read）已经被零拷贝 4-panel bmm 省掉了。

其余机制在 `docs/CLOSED_DOORS.md` #5 也有独立定量：b1 head 面板 8/16 bit-exact，折算到 gate
只有 **1.0085–1.0147**，且面板路径已在 ~97–100% 读墙。**死（机制已被 shipped 吸收）。**

### 2.3 `111224` — pi 1.0316，`decode_b1.baseline.ttft_cv=0.090>0.08`

**零代码 delta 的 A/A**。重跑它买不到任何东西，只买到一次硬币：它的 1.0316 落在零效应带的尾部
（`ANALYSIS_NULL_RECALIBRATION`：clean 4 轮 draw 有 2.9% ≥ 1.03）。**不是候选。**

## 3. 为什么"被 CV 否掉的近失"通常不是"被压住的真效应"

两条独立的量：

* **噪声尺度**：4 轮 4 发 draw 的 gate 统计量实测 SD **0.83%**（`ANALYSIS_ROUNDS_VS_REPEATS`，
  经验重抽，非解析式）。1.0353 相对零中心 1.0 只高 **0.42σ**。
* **功效**：shipped 配置（bar 1.030、1 发 draw）在真值 +3.5% 时通过率约 **62%**
  （`DECISION_PACKET_GATE` 前沿：+3% 为 50%、+2% 为 27%，SD 1.65%）。也就是说，即使效应真有
  3.5%，也有近四成的概率被同一套门再拒一次——而重抽一次要 200 s。

所以"CV 拒绝"读作"这一发的读数据不可信"，不能读作"效应被藏起来了"。反过来，
`111224` 证明 CV 也不能被降级：它是零 delta，点估计 1.0316、轮中位数一致、
accuracy 12/12，唯一拦住它的就是 CV。降 CV 就是合并一个 no-op。

## 4. 结论与下次的开跑前检查

**存档审计关闭。** 366 条账本里没有"换一发 draw 就能落地"的候选：17 条近失全部死于测量本身，
3 条单格 CV 候选分别是"已判死的家族"、"机制已被 shipped 吸收（且今天会回退）"、"零 delta A/A"。

因此今后在花掉 200 s 之前，先做三个**静态**检查（每个都是分钟级、零门禁成本）：

1. **delta 还在吗**：`git diff $(git merge-base prerelease <branch>) <branch>` 是否非空，且能干净地
   rebase 到今天的 `prerelease`？空 diff ⇒ A/A，直接丢。
2. **机制还成立吗**：这条改动依赖的那条慢路径（`F.linear` 的 pack、某条 layout、某个线程数）
   是否已被 shipped 快路径取代？取代了 ⇒ 重跑只会测到回退。
3. **在 `CLOSED_DOORS.md` 里吗**：家族级结论（#3、#5、#16 等）比单发 gate 更硬，家族已关就别重开。

过了这三关才谈重跑；过不了就说明"存档重跑"不是一条可用路线，剩下的只有两条：
新写一个单变量，或等人对 5 份 DRAFT 提案（`DECISION_PACKET_GATE` 的 A/B/C）投票。

## 5. 产物

* `benchmarks/results/gates/120009/archive_retry_audit.{py,json}` — 366 行账本的三分类与 3 条单格 CV 候选。
* `benchmarks/results/gates/120009/head_tile_vs_panel.{py,json}` — shipped 面板 / 023005 分块 / 裸 `F.linear`
  的同进程 A/B（bitwise 校验：分块与 shipped 逐位相同，`torch.equal` True）。

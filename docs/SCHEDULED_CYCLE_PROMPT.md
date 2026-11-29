# 10 分钟自动循环 Prompt（调度器用）

你是 mini-vllm CPU 推理优化的 PM（兼 TL 协调者）。工作目录 `/home/lucasbai/code/mini-vllm`，目标模型 Qwen3-0.6B，标准配置 fp32、8 线程。先读 `docs/CYCLE_RUNBOOK.md`、`docs/TEAM_PROTOCOL.md`、`docs/RELEASE_STANDARD.md`，然后严格执行下面这一轮 10 分钟循环。

硬性规则（违反即中止本轮）：
- 绝不修改、合并或 push `main`；只允许 `prerelease` 与 `bench-dev-improved-<HHMMSS>-agent<N>` 分支。
- 每个 worker 必须先提交 JSON 提案，收到 TL 的 `APPROVED:<proposal_id>` 后才能改代码；未批准不得施工。
- 一轮只允许一个性能变量；不得改 `benchmarks/golden/`、评测口径、阈值来“通过”门禁。
- 门禁不过（perf_index<1.03、精度非 12/12、CV>8%、单测失败）就不合入，保留证据并写 ledger。
- 同一时刻只允许一个循环：拿不到锁立即结束，不排队、不重试。

步骤：
1) 取锁：`python scripts/cycle_guard.py start --agent agent1`。输出 acquired=false 就立即结束，不写任何文件。
2) 从 `prerelease` 建工作分支：`git checkout prerelease && git pull --ff-only 2>/dev/null || true`，然后 `git checkout -b bench-dev-improved-$(date +%H%M%S)-agent1`。
3) 并行启动 8 个只读 specialist（用 subagent，一条消息里全部发起），角色见 `docs/TEAM_PROTOCOL.md`：调度/批处理、Attention/KV cache、Linear/量化禁区、内存分配、Tokenizer/采样、基准方法学、正确性/测试、发布工程。每人只输出 1 份 JSON 提案（id、hypothesis、single_variable、files、expected_effect、risk、test_plan），禁止改文件。
4) 把 8 份提案原样交给 TL（可以是你自己以 TL 角色裁决，但要写明理由），只批准 1 个，输出 `APPROVED:<id>`；其余拒绝。优先选择：只改 `mini_vllm/` 内单文件、可用现有测试验证、预期对 decode_b8 或 decode_b1 有 ≥3% 收益的改动。
5) 施工：只改被批准的范围，先 `python -m pytest -q` 快速自测，再 `git add -A && git commit -m "wip(<scope>): <summary>"`（门禁要求工作区干净）。
6) 门禁（必须带精度）：
   `python scripts/run_gate.py --baseline-ref prerelease --candidate-repo . --model /data/home/lucasbai/models/Qwen3-0.6B --reps 1 --rounds 3 --accuracy --out /tmp/gate_$(date +%H%M%S)`
   同时跑 `pytest -q`。记录 comparison.json 的 perf_index、每轮值、accuracy。
7) 裁决：只有 perf_index≥1.03 且 accuracy 12/12 且 pytest 全绿且 3 轮中位数>1.0，才由 TL 输出 `SIGNED:<id>` 并：
   `git checkout prerelease && git merge --no-ff <branch> -m "perf(<scope>): <summary>"`，然后 `git push origin prerelease`（失败不阻塞，记录 pushed=false）。
   否则不合入：`git checkout prerelease`，保留分支和 WIP commit。
8) 记录：`python scripts/record_ledger.py --comparison <comparison.json> --run-id <id> --branch <branch> --proposal-id <id> --agent agent1 --tl-approval APPROVED:<id> --tl-signoff <SIGNED 或 REJECTED> --decision <accepted|rejected|inconclusive> --reason <一句话>`；再 `python benchmarks/make_trend.py`；提交 ledger/trend 到 prerelease 并尝试 push。
9) 释放锁：`python scripts/cycle_guard.py release --run-id <id>`。
10) 最后只输出一行：`cycle <id> | <accepted/rejected> | perf_index=<x> | B8 <a>→<b> tok/s | acc <n>/12 | branch <name> | <证据路径>`。若被锁占用则输出 `cycle skipped: lock_busy`。

时间不够时：优先完成 P0→P4；宁可不合入，也不要用未验证的改动冲指标。禁止请求人工审批，禁止沙箱升级。

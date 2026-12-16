# mini-vllm

一个从零实现的教学级 LLM 推理引擎
**OpenAI 兼容的 HTTP API Server**（流式 / 非流式、并发请求、中止、指标）。

代码约 5.2k 行（含测试），刻意保持小：读完之后你应该能搞清楚 paged attention、
continuous batching、分块 prefill、前缀缓存、请求抢占分别如何实现，为什么要这么实现、核心数据结构如何设计、架构如何取舍。

```
用户请求 ──► AsyncLLMEngine ──► Scheduler ──► ModelRunner ──► Qwen3
 (HTTP)         (后台线程)       (挑 batch)     (KV cache)      (PyTorch)
```

## 特性

- **Paged KV cache**：按 block 分配，哈希去重做前缀缓存，支持跨请求共享。
- **启动即校验**：`num_kvcache_blocks` 装不下一条 `max_model_len` 序列（`< ceil(max_model_len / kvcache_block_size)`）时引擎拒绝启动并给出补救项——`config.py` 只在 `0 < num_kvcache_blocks` 时提前报错，`-1`（默认）和 `0` 都会绕过这个早期检查，真正的保证是自适应之后 `model_runner.py` 里的无条件重查。另有一处独立保护：`add_request` 直接拒绝 `len(prompt) >= max_model_len` 的 prompt。
- **死线程不再静默**：异步引擎的 step 线程一旦因异常退出，`generate()`/`abort()` 立刻抛 `RuntimeError`（原始异常挂在 `__cause__` 上），已在飞的请求同样收到错误而不是空 `abort` 结果，`/health` 转为 503；不会再出现"进程活着、请求永久挂起"。
- **Continuous batching**：每一步重新组 batch，prefill 与 decode 分别成批。
- **Chunked prefill**：长 prompt 按 token 预算切成多步，避免饿死短请求。
- **请求抢占与重算**：KV block 不够时抢占队尾请求，释放 block 后重新 prefill。
- **两种 attention 后端**：
  - `flash`：`flash-attn` 的 varlen / with-kvcache kernel（需要 CUDA）；
  - `naive`：纯 PyTorch 的 gather + `scaled_dot_product_attention`，**CPU 也能跑**。
- **采样**：greedy（`temperature=0`）、temperature、top-k、nucleus top-p、
  repetition penalty、`min_tokens`、`stop` 字符串、`stop_token_ids`、`ignore_eos`。
- **模型**：Qwen3、Llama、Qwen2、Mistral（同一套 Llama 系结构，qk-norm 可选）。
- **`n > 1`**：一次请求生成多个候选（API 层 fan-out，choices 按 OpenAI 语义编号）。
- **API Server**：`/v1/completions`、`/v1/chat/completions`（SSE 流式）、
  `/v1/models`、`/v1/tokenize`、`/v1/detokenize`、`/health`、`/metrics`、Bearer 鉴权；
  `chat_template_kwargs` 透传（Qwen3 可用它开关思考模式）。
- **流式反解**：按 token 增量解码（带上下文窗口），不必每步重解码整段输出。
- **可测**：CPU 上跑完整引擎；测试用随机初始化的迷你 Qwen3 与 transformers 逐 token 对齐。

## 安装

```bash
git clone <this-repo> && cd mini-vllm
pip install -e .            # 运行时依赖：torch / transformers / fastapi / uvicorn ...

# GPU 上想要 flash-attn 后端：
pip install -e ".[gpu]"

# 跑单元测试：
pip install -e ".[dev]" && pytest -qv

# 安装的版本-单独单元测试
pytest -qv
```

## 快速开始

### 1. 离线批量推理

```python
from mini_vllm import LLM, SamplingParams

llm = LLM("/path/to/Qwen3-0.6B")
outputs = llm.generate(
    ["你好，介绍一下你自己", "写一首关于 GPU 的五言绝句"],
    SamplingParams(temperature=0.7, max_tokens=256, stop=["\n\n"]),
)
for out in outputs:
    print(out["text"], out["finish_reason"])
llm.exit()
```

命令行等价写法：

```bash
mini-vllm generate --model /path/to/Qwen3-0.6B --prompt "你好" --max-tokens 128
python examples/offline_generate.py --model /path/to/Qwen3-0.6B
```

还没下权重的话，一行就能拉下来（`huggingface_hub`，只取 safetensors 与分词器，
约 1.5 GB）：

```bash
hf download Qwen/Qwen3-0.6B --local-dir /path/to/Qwen3-0.6B \
  --exclude "*.pth" "*.gguf" "*.h5" "*.msgpack" "*.ot"
```

### 2. 起一个 OpenAI 兼容服务

```bash
mini-vllm serve --model /path/to/Qwen3-0.6B --port 8000
```

```bash
curl -s http://127.0.0.1:8000/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"Qwen3-0.6B","messages":[{"role":"user","content":"你好"}],"max_tokens":64}'
```

流式：

```bash
curl -N http://127.0.0.1:8000/v1/completions \
  -H 'Content-Type: application/json' \
  -d '{"prompt":"你好","max_tokens":64,"stream":true}'
```

也可以直接用官方 OpenAI SDK：

```python
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key="not-needed")
stream = client.chat.completions.create(
    model="Qwen3-0.6B",
    messages=[{"role": "user", "content": "你好"}],
    max_tokens=64,
    stream=True,
)
for chunk in stream:
    print(chunk.choices[0].delta.content or "", end="", flush=True)
```

服务端示例客户端：`python examples/api_client.py --stream`。

### 3. CPU 上跑通（无需 GPU）

```bash
mini-vllm serve --model /path/to/tiny-checkpoint --device cpu --dtype float32 \
                --max-model-len 128 --kvcache-block-size 4 --num-kvcache-blocks 64
```

`--device cpu` 会自动选择 `naive` attention 后端并关闭 CUDA graph / `torch.compile`。
`tests/tiny_model.py` 可以现场生成一个几十 MB 的迷你 Qwen3 / Llama 用于试跑：

```bash
python tests/tiny_model.py /tmp/tiny-qwen3          # Qwen3
python tests/tiny_model.py /tmp/tiny-llama llama    # Llama
```

### 4. 真机验证（Qwen3-0.6B，纯 CPU）

本机没有 GPU，仓库里所有端到端结果都是在 CPU 上的 fp32 朴素后端跑出来的。
用 `Qwen/Qwen3-0.6B` 实测（AMD EPYC 7K62 16 核 32 线程、`--dtype float32`、`--enforce-eager`、
`--max-model-len 512`）：

| 检查项 | 结果 |
| --- | --- |
| 权重加载 | 1.5 GB safetensors，28 层 / hidden 1024 / 16:8 GQA / qk-norm，正常加载 |
| greedy 对齐 | 与 `transformers` 逐 token 完全一致（32/32 个 token） |
| 32 token 生成延迟 | ≈ 12 s（含 4 s 权重加载与 KV 分配） |
| 4 并发请求 | 全部 2.8 s 内返回，说明确实合批了 |
| 流式 | SSE 分片正常，UTF-8 边界没有截断字符 |
| `n=3` | 3 个候选互不相同，`usage` 只按 prompt 计一次 |

```bash
mini-vllm generate --model /path/to/Qwen3-0.6B --device cpu --dtype float32 \
  --enforce-eager --max-model-len 512 --kvcache-block-size 32 \
  --num-kvcache-blocks 64 --max-tokens 32 --temperature 0 \
  --prompt "The capital of France is"
```

## HTTP 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/` | 服务信息 |
| GET | `/health` | 存活探针（不需要 API key）；引擎 step 线程死亡后返回 503 `{"status":"error","detail":...}` |
| GET | `/version` | 版本与模型名 |
| GET | `/v1/models`、`/v1/models/{id}` | 模型列表 / 详情 |
| POST | `/v1/tokenize` | 文本 → token id（支持批量） |
| POST | `/v1/detokenize` | token id → 文本 |
| POST | `/v1/completions` | 文本补全，支持 `stream`、批量 `prompt` |
| POST | `/v1/chat/completions` | 对话补全，走 tokenizer 的 chat template |
| GET | `/metrics` | Prometheus 文本指标 |

错误统一成 `{"error": {"message": ..., "type": ...}}`；非法参数返回 400，
带 `--api-key` 时 `/v1/*` 需要 `Authorization: Bearer <key>`。

`/v1/chat/completions` 的 `chat_template_kwargs` 会原样转给
`tokenizer.apply_chat_template`，用来控制模板开关。Qwen3 默认开思考模式，
想让它直接回答就关掉：

```bash
curl -s http://127.0.0.1:8000/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"messages":[{"role":"user","content":"17*23 等于几？"}],
       "max_tokens":64,"temperature":0,
       "chat_template_kwargs":{"enable_thinking":false}}'
```

模板不认识某个 kwarg（抛 `TypeError`）时会自动退回不带参数调用，不会 500。

### 采样参数（`SamplingParams` / 请求体同名字段）

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `temperature` | 1.0 | `0` 表示 greedy（此时忽略 `top_k`/`top_p`） |
| `max_tokens` | 64（API 默认 256） | 本次最多生成的 token 数 |
| `min_tokens` | 0 | 在此之前不因 EOS 停止 |
| `top_k` | -1 | 只保留概率最高的 k 个（-1 关闭） |
| `top_p` | 1.0 | nucleus 采样阈值 |
| `repetition_penalty` | 1.0 | >1 时按 CTRL 方式惩罚已出现过的 token |
| `stop` | 无 | 停止字符串（可多个），不会出现在输出里 |
| `stop_token_ids` | 无 | 遇到这些 token 停止 |
| `ignore_eos` | False | 忽略 EOS，凑满 `max_tokens` 才停 |
| `skip_special_tokens` | True | 反解时丢弃特殊 token |
| `n`（仅 API） | 1 | 每个 prompt 生成几个候选，`choices.index = prompt_index * n + 候选号` |

## 架构与文件

| 模块 | 职责 |
| --- | --- |
| `mini_vllm/engine/sequence.py` | 一个请求的状态：token、状态、block table、缓存进度 |
| `mini_vllm/engine/block_manager.py` | 分页 KV cache：分配 / 引用计数 / 哈希前缀缓存 |
| `mini_vllm/engine/scheduler.py` | 组 batch、分块 prefill、抢占、停止条件判定 |
| `mini_vllm/engine/model_runner.py` | 建模型、KV cache 显存/内存估算、prefill/decode 前向、采样 |
| `mini_vllm/engine/llm_engine.py` | 同步引擎主循环与 `generate()` |
| `mini_vllm/engine/async_engine.py` | 后台线程跑引擎 + 异步队列，供 HTTP 层使用 |
| `mini_vllm/layers/*` | paged attention、并行线性层、RMSNorm、RoPE、采样器 |
| `mini_vllm/models/qwen3.py` | Qwen3 结构（qk-norm 可选） |
| `mini_vllm/models/llama.py` | Llama / Qwen2 / Mistral（复用同一套层，关闭 qk-norm） |
| `mini_vllm/server/api_server.py` | FastAPI 应用、SSE 流式、鉴权、指标 |
| `mini_vllm/server/cli.py` | `mini-vllm serve` / `mini-vllm generate` |
| `benchmarks/bench_cpu.py` | CPU 压测 harness：10 个场景（S0–S9），输出 `summary.csv` + `raw/*.jsonl` |
| `benchmarks/make_report.py` | 从 `summary.csv` 生成 `RESULTS.md` 与手写 SVG 图表 |

### 一次请求的生命周期

1. `add_request()` 生成 `Sequence`，进入 scheduler 的 waiting 队列。
2. `schedule()` 先做 prefill 遍：按 `max_num_batched_tokens` 预算把 waiting 队首
   切成 chunk，分配 KV block（命中前缀缓存则直接复用）；只要这一遍排上了任何请求
   就立刻返回，本步是纯 prefill 步。只有当 prefill 遍一个也没排上时，才进入 decode
   遍，为每个 running 请求各出 1 个 token——一步只做 prefill 或 decode，不混批。
   两个遍都受 `max_num_seqs` 约束，且计数包含已在 running 的序列，所以新请求
   到来不会把运行中的并发推过上限。
3. `ModelRunner.run()` 按 batch 组织 `input_ids / positions / slot_mapping`，
   一次前向把 K/V 写进 paged cache，返回每序列最后一个位置的 logits。
4. `postprocess()` 记录已缓存 token 数、做 block 哈希、采样 token、判断
   `length / stop / abort`，结束的请求释放 block。
5. `AsyncLLMEngine` 把增量文本通过 `asyncio.Queue` 推给 HTTP handler，
   由 `StreamingResponse` 逐条 `data: {...}\n\n` 发出。

### 与 nano-vllm 的差异

| 方面 | nano-vllm | mini-vllm |
| --- | --- | --- |
| 对外形态 | 只有离线 `LLM.generate` | 离线 `LLM` + **OpenAI 兼容 API Server** + CLI |
| 异步/流式 | 无 | `AsyncLLMEngine`、SSE 流式、可中止 |
| attention | 只有 flash-attn | flash-attn **或** 纯 PyTorch 后端（CPU 可跑） |
| 采样 | temperature>0 + top-k/top-p | 额外支持 greedy(`temperature=0`)、repetition penalty、`stop` 字符串、`stop_token_ids`、`min_tokens`；API 层支持 `n>1` |
| 模型 | 仅 Qwen3 | Qwen3 / Llama / Qwen2 / Mistral |
| 流式反解 | 无 | 按 token 增量解码 + UTF-8 边界处理 |
| 前缀缓存 | 有 | 有，另可在 `--no-prefix-caching` 关闭以便对比 |
| 指标 | 无 | `/metrics` Prometheus 文本 + `engine.stats()` |
| KV 不足 | `assert` 直接崩 | 抢占并重算；彻底放不下时抛可读的 `RuntimeError` |
| 测试 | 无 | 5219 个测试，含与 transformers 的逐 token 对齐、分块/前缀缓存一致性、HTTP 全链路、压测工具与报告 |
| 压测 | 无 | `benchmarks/`：10 个场景（S0–S9）+ 一键出 SVG 图表与 RESULTS.md |
| CI | 无 | GitHub Actions：PR 与合并各跑一次，3 个 Python 版本 + CLI/压测链路冒烟 |

改动是重写而非复制：nano-vllm 是 MIT 许可，这里保留了它的核心数据结构
（`Sequence` / `BlockManager` 语义、调度顺序）以便对照阅读。

## 测试

```bash
pytest -q
```

- `test_block_manager.py`：分配、引用计数、前缀缓存命中/未命中、块边界追加。
- `test_scheduler.py`：分块 prefill 预算、批大小上限、停止条件、抢占与重算、
  KV 不足的报错。
- `test_sampling.py`：greedy、top-k、top-p、repetition penalty、混合 batch。
- `test_models.py`：架构注册、Qwen3 与 Llama 两条路径都与 transformers 逐 token 对齐。
- `test_detokenizer.py`：增量解码、跨 token 切开的 UTF-8 字符、stop 字符串回退、
  解码开销（断言不再逐步重解码整段输出）。
- `test_engine_e2e.py`：与 transformers 的 greedy 逐 token 对齐、批量一致性、
  分块 prefill 与不分块等价、前缀缓存复用、stop、abort。
- `test_api_server.py`：全部 HTTP 路由、SSE 分片还原、`n>1` 的 choices 编号与用量、
  `chat_template_kwargs` 透传与模板降级、鉴权、错误码、指标。
- `test_benchmarks.py`：压测工具本身——百分位取最近秩、TPOT/吞吐算法、roofline
  上界、线程/批大小/长度的场景参数生成、prompt 去重、`Ctx` 预算裁剪、summary 列的
  顺序与中位数聚合、`--fresh` 清理、`raw/*.jsonl` 往返、`trace` 钩子与 `preemptions`
  计数、bf16 模拟检测。全部用假 tokenizer / 极小模型，不加载真权重，秒级完成。
- `test_make_report.py`：报告生成——`summary.csv` 数值强制转换、场景标签归一化
  （`S6on`→`S6`）、空数据降级、刻度与 SVG 结构、roofline/MFU/线程效率/前缀缓存
  收益的计算、SLO 判定、章节编号连续、`main()` 端到端。

`tests/` 下共 502 个 `test_*.py`、5,219 个用例；`pytest -q` 整套视主机负载约 15-90 秒（不加载真权重；单文件仍是秒级）。

## 持续集成

`.github/workflows/ci.yml`，两个 job，全程 CPU（不装 CUDA 版 torch，省 2.5 GB 下载）：

| job | 做什么 |
| --- | --- |
| `test (py3.10 / 3.11 / 3.12)` | `pip install -e ".[dev]"` → `compileall` → `pytest -v --durations=10` |
| `harness smoke` | 造一个 tiny Qwen3 → 跑 `mini-vllm generate` → 跑 `bench_cpu --scenario smoke` → `make_report` → 断言产物齐全、每行 `status=ok`、报告章节在，最后把结果作为 artifact 上传 |

触发时机：

- **提 MR**：`pull_request` → 开 PR / 往 PR 推新 commit / 重新打开，各触发一次；
- **真正合并**：`push` to `main` → 合并（merge commit 或 squash）后触发一次。

只监听 `push` 和 `pull_request` 的默认类型，刻意**不**监听 `pull_request: closed`，
所以一次合并只跑一条流水线，不会因为「PR 关闭 + 落主干」被触发两遍。
PR 上连续推送会取消上一次（`concurrency.cancel-in-progress`），main 上的合并结果不互相取消。

CI 里的压测用的是随机初始化的小模型，只验证「链路能跑通、产物自洽」，
**数字没有意义**（几 MB 的模型当然是几千 tok/s）；真数字只在目标机器上用 Qwen3-0.6B 跑。

## CPU 性能压测

`benchmarks/` 下是一套可复现的 CPU 压测工具，回答的问题是「**这台机器上 mini-vllm
的引擎层到底能跑多快，瓶颈在哪**」。判定标准、指标定义、场景参数都写在
[BENCHMARK.md](benchmarks/BENCHMARK.md)，结果报告由脚本从原始数据自动生成，不手填数字。

```bash
python benchmarks/bench_cpu.py --scenario smoke --model <模型目录> --fresh   # 2-6 min，冒烟
python benchmarks/bench_cpu.py --scenario core  --model <模型目录> --fresh   # 7-13 min，核心
python benchmarks/bench_cpu.py --scenario full  --model <模型目录> --fresh   # 20-30 min，全量
python benchmarks/make_report.py                                            # 生成 RESULTS.md + SVG
```

`--fresh` 会清掉上次的 `summary.csv` / `env.json` / `hw.json` / `figs/` / `raw/`，
保证一次 run 的数据是自洽的。
`--threads N` 覆盖 torch 线程数，`--reps N` 覆盖重复次数（默认 2，取中位数）。
也可以用 `MINI_VLLM_BENCH_MODEL` 指定模型，省掉 `--model`。

### 场景一览（S0–S9）

| 编号 | 名字 | 测什么 |
| --- | --- | --- |
| S0 | `hw` | 硬件探针：内存拷贝/读带宽、fp32 与 bf16 GEMM，用来算 roofline |
| S1 | `threads` | 线程数 × 批大小（8/16/32 × B1/B8） |
| S2 | `batch` | 批大小扫描 B=1/2/4/8/16，decode 吞吐主曲线 |
| S3 | `prompt_len` | 输入长度 128/512/2048，prefill 与 TTFT |
| S4 | `output_len` | 输出长度扫描（`full` 档） |
| S5 | `dtype` | fp32 vs bf16（检测到 bf16 是模拟实现就自动跳过） |
| S6 | `prefix_cache` | 前缀缓存开/关，同前缀请求的 TTFT 与 KV 占用对比 |
| S7 | `chunk_budget` | 分块 prefill 预算（`max_num_batched_tokens`）对比 |
| S8 | `capacity` | KV 池打满：B=8/B=32 @ L=512，抢占次数与吞吐塌陷 |
| S9 | `api` | 走 HTTP 的端到端（L2），与 L1 引擎层对比看框架开销 |

### 指标口径

- **TTFT / ITL / TPOT / E2E** 都取 p50、p90、p99（最近秩，不插值）。
- **out_tok_s** = 总输出 token ÷ 总墙钟；**total_tok_s** 把 prompt token 也算进去。
- **roofline**：decode 每步要读「全部权重 + 本 batch 的 KV」，用实测内存读带宽除一下
  就是理论上界；单流和批量分别按各自工况算，不拿批量吞吐去比单流上界。
- **MFU** = 2·参数量·out_tok_s ÷ 实测 fp32 GFLOPS；**E_T** = 实测吞吐 ÷ (单线程吞吐 × 线程数)。
- 采样固定 `temperature=0` + `ignore_eos`，避免 EOS 提前结束污染长度统计；
  KV 池显式给 128 blocks × 32 = 4096 token，不开自动估算。
- 每个点先 warmup 再跑 `--reps` 次取中位数；`raw/*.jsonl` 保留逐请求与逐 step 的原始数据。

### 本机实测结论（Qwen3-0.6B / fp32 / 16 线程）

> 线程口径：这一节的数来自 16 线程的扫描；发布门禁跑的是 `--threads 8`（`scripts/run_gate.py:111` 的默认值，每轮 artifact 都按 8 线程记账），两套数不要混着引用。

完整报告见 [benchmarks/results/RESULTS.md](benchmarks/results/RESULTS.md)，这里只放结论：

| 结论 | 数字 |
| --- | --- |
| decode 吞吐上限 | **42.3 tok/s**（B=16） |
| 单流吞吐 / roofline 上界 | 5.5 / 25.9 tok/s（**21%**） |
| 批量吞吐 / 同工况上界 | 42.3 / 343.0 tok/s（**12%**） |
| 单流 ITL p50 | 181 ms |
| 前缀缓存收益 | TTFT 3,849 → 467 ms（**8.2×**），KV 峰值 0.53 → 0.18 |
| 输入 2048 token 的 TTFT | 4.0 s |
| 峰值 MFU | **5.7%** |

几个值得注意的现象：

- **线程数不是越多越好**：16 线程比 8 线程慢 10%（B=8 时 29.3 vs 32.5 tok/s），
  32 线程再慢 34%（19.4 tok/s），CPU 利用率却从 0.25 涨到 0.91 —— 时间花在等锁和
  跨 CCX 访存上，不是算力不够。
- **B=1 → B=2 每步反而更快**（ITL 182 → 131 ms）：说明每 step 有一大块与批大小无关的
  固定开销（Python 调度 + kernel launch + 权重读），批到 2 才把它摊薄。
- **KV 池在 B=8 就已打满**（`kv_usage=1.0`，开始抢占重算），S8 里 B=32 的 TTFT p50 冲到
  32.9 s（p99 53.2 s）、e2e p99 56.9 s —— 打满的是上面钉住的 128 × 32 = 4096 token 评测池
  （`num_kvcache_blocks=-1` 才是引擎按可用内存自动推导的默认值），所以这条曲线量的是评测池
  容量，不是算力。
- **框架开销很小**：HTTP 端到端 26.1 tok/s vs 引擎层 27.9 tok/s，L2/L1 ≈ 0.93，
  说明瓶颈确实在引擎的 kernel 层而不是 FastAPI。
- 本机 **bf16 GEMM 只有 fp32 的 0.07%**（无原生 BF16 指令，torch 走模拟），所以这条
  机器上 bf16 权重不会更快，S5 自动跳过。

## 已知限制

- 只实现了 Llama 系结构（Qwen3 / Llama / Qwen2 / Mistral）；MoE、MLA 等需要另写模型文件。
- 不支持 logprobs、beam search、presence/frequency penalty（repetition penalty 有）。
- 增量反解每步会解码「4 个上下文 token + 新 token」，总量是线性的；若 tokenizer
  不是前缀稳定的，会退化成整段重解码（有日志可查，实际很少发生）。
- CPU 后端是 fp32 的朴素实现，只用于验证正确性，不追求吞吐。
- 不支持动态批处理之外的优先级调度、LoRA、多模态。

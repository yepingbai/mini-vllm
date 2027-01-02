"""Seventeen cases for the recommendations-cite-their-measurement arm.

Each figure a recommendation prints in its evidence cell has to be the
measurement the summary table holds for the run that figure names.
"""

import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "scripts" / "check_release_state.py"

FIXTURE_PAGE = """\
# mini-vllm CPU 压测结果

> 由 `benchmarks/make_report.py` 自动生成。

## 2. 环境与复现

- 模型：/models/Qwen3-0.6B（596M 参数估算），dtype=float32

## 12. 瓶颈定位与优化建议（本轮只测不改）

### 12.3 建议清单（按 收益 ÷ 改动成本 排序）

| # | 现象（本报告实测） | 改动 | 预期收益 | 怎么验证 |
| --- | --- | --- | --- | --- |
| R1 | 最忙配置 MFU 只有 **10.7%**、单流 ITL p50 为 **56 ms**（均为本轮实测），说明每步有大量与 batch 无关的固定开销 | 重写 `_naive_decode`：把每层、每请求的 `_gather_cached` 合成一次 `index_select`，或直接按 block 视图构造 SDPA 的 mask，不再物理拼接 KV | decode 2–4×（预期最大的一笔） | 重跑 S2/S3，看 ITL p50 与 out_tok_s；并核对与 transformers 的逐 token 一致性测试仍然通过 |
| R2 | 32 线程比 8/16 线程慢 **85%**（S1 最差批，本轮实测，CPU 利用率最高 0.98） | 默认线程数按物理核（16）而不是逻辑核（32）设置，并在 README/CLI 帮助里写明 | 1.2–1.4×（免超订） | 重跑 S1，比较 T=8/16/32 的 out_tok_s |
| R3 | S8 在 128 块 KV 下并发 8 就把 KV 池打满（`kv_usage=1.0`），并发 32 时 TTFT 涨到 32.9 s（本轮实测） | `num_kvcache_blocks` 按可用内存自动推导，启动日志打印 token 容量；抢占时优先换出而不是整段重算 | 消除抢占抖动；容量翻 4× 只需多 ~2.8 GB 内存（每 32 token 块 7.34 MB，128 块 ≈ 0.94 GB，再买 3 池 = 2.82 GB） | 重跑 S8，看 preemptions 是否归零、out_tok_s 是否单调上升 |
| R4 | S6 证实前缀缓存有效：TTFT 4,241 → 490 ms（8.7×），KV 占用 0.53 → 0.18。但命中前提是「该前缀已经 prefill 过」——同一批里 4 个完全相同的 prompt 同时调度时命中率为 0（未验证：本轮没有同批重复 prompt 的 on/off 对照，上面的 8.7× 是预热后的），因为谁都没先算完 | 批内前缀共享：同一 prefill step 里相同前缀的请求只算一次，其余等待/挂靠；或对 shared-prefix 场景（system prompt）做预填缓存预热接口 | 同批共享前缀场景 TTFT 再降 2×+（对比当前 490 ms） | 重跑 S6，比较 S6on/S6off 的 ttft_p50_ms 与 kv_usage |
| R5 | prefill 的 TTFT 随输入长度上升（S3 本轮实测：L_in=128 → 0.36 s，L_in=2048 → 4.46 s） | prefill 复用 decode 的 block 视图，去掉逐层 gather；长 prompt 下开 `torch.compile`（CPU 上只编译线性层与 SDPA） | prefill 1.5–2× | 重跑 S3，看 ttft_p50_ms 与 total_tok_s |
"""

FIXTURE_TABLE = """\
scenario,tier,model,dtype,device,threads,batch,prompt_len,output_len,n_requests,wall_s,ttft_p50_ms,ttft_p99_ms,itl_p50_ms,itl_p99_ms,tpot_p50_ms,e2e_p50_ms,e2e_p99_ms,out_tok_s,total_tok_s,req_s,cpu_util,peak_rss_mb,kv_usage_peak,preemptions,status
S1,core,Qwen3-0.6B,float32,cpu,8,1,128,32,1,2.324,376.19,376.19,62.37,68.765,62.83,2323.985,2323.985,13.769,68.847,0.43,0.29,4296.1,0.039,0,ok
S1,core,Qwen3-0.6B,float32,cpu,16,1,128,32,1,2.18,331.07,331.07,59.38,62.09,59.655,2180.39,2180.39,14.679,73.394,0.459,0.497,6118.1,0.039,0,ok
S1,core,Qwen3-0.6B,float32,cpu,32,1,128,32,1,14.849,3443.48,3443.48,450.63,498.285,367.915,14848.795,14848.795,2.155,10.775,0.067,0.972,7897.1,0.039,0,ok
S1,core,Qwen3-0.6B,float32,cpu,32,8,128,32,8,7.454,2387.285,2387.285,114.74,681.91,163.43,7453.735,7453.735,34.344,171.72,1.073,0.979,7897.1,0.312,0,ok
S2,core,Qwen3-0.6B,float32,cpu,16,8,128,32,8,4.92,2133.365,2133.365,89.57,93.84,89.9,4920.27,4920.27,52.033,260.163,1.626,0.498,9703.3,0.312,0,ok
S3,core,Qwen3-0.6B,float32,cpu,16,1,128,32,1,2.117,362.12,362.12,56.365,59.975,56.63,2117.595,2117.595,15.116,75.579,0.472,0.5,11529.6,0.039,0,ok
S3,core,Qwen3-0.6B,float32,cpu,16,1,512,32,1,2.934,882.135,882.135,65.96,68.93,66.2,2934.46,2934.46,10.907,185.412,0.341,0.575,11529.6,0.133,0,ok
S3,core,Qwen3-0.6B,float32,cpu,16,1,2048,32,1,7.856,4462.74,4462.74,107.125,118.225,109.45,7855.73,7855.73,4.073,264.766,0.127,0.635,11529.6,0.508,0,ok
S6on,core,Qwen3-0.6B,float32,cpu,16,4,512,32,4,4.492,490.13,490.13,129.04,132.51,129.11,4492.46,4492.46,28.49,484.36,0.89,0.5,13298.9,0.18,0,ok
S6off,core,Qwen3-0.6B,float32,cpu,16,4,512,32,4,8.402,4241.09,4241.09,134.79,140.07,134.21,8401.72,8401.72,15.23,258.99,0.48,0.495,15065.8,0.531,0,ok
S8,core,Qwen3-0.6B,float32,cpu,16,8,512,32,8,17.286,9689.61,9689.61,142.48,154.32,144.07,14155.91,17285.89,14.81,251.77,0.46,0.494,16829.8,1.0,1,ok
S8,core,Qwen3-0.6B,float32,cpu,16,32,512,32,32,56.92,32893.01,53243.27,140.18,1010.2,160.47,38207.9,56920.36,17.99,305.83,0.56,0.499,16829.8,1.0,2,ok
"""

FIXTURE_PROBE = '{"matmul_gflops_fp32": 577.8}'


def _module():
    spec = importlib.util.spec_from_file_location("check_release_state", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ARM = "results_recommendations_cite_the_measurement"


def _root(tmp_path, page=None, table=None, probe=FIXTURE_PROBE):
    root = tmp_path / "repo"
    (root / "benchmarks" / "results").mkdir(parents=True)
    if page is not None:
        (root / "benchmarks" / "results" / "RESULTS.md").write_text(page, encoding="utf-8")
    if table is not None:
        (root / "benchmarks" / "results" / "summary.csv").write_text(table, encoding="utf-8")
    if probe is not None:
        (root / "benchmarks" / "results" / "hw.json").write_text(probe, encoding="utf-8")
    return root


def _fails(tmp_path, page=None, table=None, probe=FIXTURE_PROBE):
    return getattr(_module(), "_" + ARM + "_unbound")(_root(tmp_path, page, table, probe))


def _swap(text, old, new):
    assert text.count(old) == 1, (old, text.count(old))
    return text.replace(old, new, 1)


def test_the_real_archive_still_passes():
    getattr(_module(), "_" + ARM + "_unbound")(ROOT) == []


def test_the_arm_is_wired_into_the_problem_list():
    source = MODULE_PATH.read_text(encoding="utf-8")
    assert (
        "    bad_recommendations_cite_their_measurement = _"
        + ARM
        + "_unbound(root)\n"
    ) in source
    assert (
        '         "a recommendation cites a measurement its own table does not hold: "\n'
        '         + "; ".join(bad_recommendations_cite_their_measurement)),\n'
    ) in source


def test_a_page_without_the_table_is_left_alone(tmp_path):
    assert _fails(tmp_path, page=FIXTURE_PAGE, table=None) == []


def test_a_page_without_recommendations_is_named(tmp_path):
    assert _fails(tmp_path, page="# nothing here\n") == [
        "a results page states no recommendation its measurements could back"
    ]


def test_a_wrong_warm_ttft_is_named(tmp_path):
    page = _swap(FIXTURE_PAGE, "→ 490 ms", "→ 491 ms")
    problems = _fails(tmp_path, page=page, table=FIXTURE_TABLE)
    assert len(problems) == 1, problems
    assert problems[0].startswith("recommendation R4 states the warm TTFT")


def test_a_table_without_rows_is_named(tmp_path):
    header = FIXTURE_TABLE.splitlines()[0] + "\n"
    assert _fails(tmp_path, page=FIXTURE_PAGE, table=header) == [
        "a recommendations section cites a measurement table with no rows"
    ]


def test_a_recommendation_the_page_dropped_is_named(tmp_path):
    page = _swap(FIXTURE_PAGE, "| R5 |", "| RX |")
    assert _fails(tmp_path, page=page, table=FIXTURE_TABLE) == [
        "a results page no longer carries recommendation R5"
    ]


def test_a_missing_parameter_estimate_is_named(tmp_path):
    page = _swap(FIXTURE_PAGE, "596M ", "0.6B ")
    assert _fails(tmp_path, page=page, table=FIXTURE_TABLE) == [
        "a results page no longer estimates the parameter count its MFU rests on"
    ]


def test_a_missing_probe_is_named(tmp_path):
    assert _fails(tmp_path, page=FIXTURE_PAGE, table=FIXTURE_TABLE, probe=None) == [
        "a results page states an MFU whose peak GEMM the probe does not measure"
    ]


def test_an_overstated_mfu_is_named(tmp_path):
    page = _swap(FIXTURE_PAGE, "10.7%", "10.8%")
    assert _fails(tmp_path, page=page, table=FIXTURE_TABLE) == [
        "recommendation R1 states the busiest MFU = 10.8 but the measurement it cites is 10.7"
    ]


def test_an_overstated_itl_is_named(tmp_path):
    page = _swap(FIXTURE_PAGE, "56 ms", "57 ms")
    problems = _fails(tmp_path, page=page, table=FIXTURE_TABLE)
    assert len(problems) == 1, problems
    assert problems[0].startswith("recommendation R1 states the fastest single-stream ITL")


def test_an_understated_slowdown_is_named(tmp_path):
    page = _swap(FIXTURE_PAGE, "85%", "84%")
    problems = _fails(tmp_path, page=page, table=FIXTURE_TABLE)
    assert len(problems) == 1, problems
    assert problems[0].startswith("recommendation R2 states the slowdown of the oversubscribed run")


def test_an_understated_cpu_utilisation_is_named(tmp_path):
    page = _swap(FIXTURE_PAGE, "CPU 利用率最高 0.98", "CPU 利用率最高 0.97")
    problems = _fails(tmp_path, page=page, table=FIXTURE_TABLE)
    assert len(problems) == 1, problems
    assert problems[0].startswith("recommendation R2 states the busiest CPU utilisation")


def test_a_wrong_kv_occupancy_is_named(tmp_path):
    page = _swap(FIXTURE_PAGE, "`kv_usage=1.0`", "`kv_usage=0.9`")
    problems = _fails(tmp_path, page=page, table=FIXTURE_TABLE)
    assert len(problems) == 1, problems
    assert problems[0].startswith("recommendation R3 states the KV occupancy at concurrency 8")


def test_a_wrong_prefix_cache_gain_is_named(tmp_path):
    page = _swap(FIXTURE_PAGE, "（8.7×）", "（8.6×）")
    problems = _fails(tmp_path, page=page, table=FIXTURE_TABLE)
    assert len(problems) == 1, problems
    assert problems[0].startswith("recommendation R4 states the prefix-cache gain")


def test_a_wrong_long_prompt_ttft_is_named(tmp_path):
    page = _swap(FIXTURE_PAGE, "L_in=2048 → 4.46 s", "L_in=2048 → 4.45 s")
    problems = _fails(tmp_path, page=page, table=FIXTURE_TABLE)
    assert len(problems) == 1, problems
    assert problems[0].startswith("recommendation R5 states the long-prompt TTFT in seconds")


def test_a_run_the_table_does_not_hold_is_named(tmp_path):
    page = _swap(FIXTURE_PAGE, "L_in=2048 → 4.46 s", "L_in=4096 → 4.46 s")
    assert _fails(tmp_path, page=page, table=FIXTURE_TABLE) == [
        "recommendation R5 no longer states a long-prompt TTFT"
    ]

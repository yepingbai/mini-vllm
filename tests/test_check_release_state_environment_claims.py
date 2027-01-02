"""Seventeen cases for the environment-claim-versus-probe arm.

The report's §2 tells a reader which machine and stack produced every number
below it.  Those facts are written down by the run itself, so the page must
still be the run's own record of its environment.
"""

import importlib.util
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "scripts" / "check_release_state.py"

ARM = "environment_claims_are_the_probe_record"

PAGE = """# 结果

## 2. 环境与复现

- CPU：AMD EPYC 7K62 48-Core Processor / 16 物理核（32 逻辑核）
- torch 2.15.0+cpu / transformers 5.17.0 / Python 3.11.6 / kernel 6.6.119-49.27.tl4.x86_64
- 线程：torch intra-op=16，inter-op=1, OMP=未设置
- 模型：/data/home/lucasbai/models/Qwen3-0.6B（596M 参数估算），dtype=float32
- 代码版本：`90bb8439` @ 2026-12-15T06:33:36+0800

## 3. 硬件探针

| 指标 | 实测 |
| --- | --- |
| fp32 GEMM | 577.8 GFLOPS |
"""

ENV = {
    "cpu_model": "AMD EPYC 7K62 48-Core Processor",
    "cpus": {"logical": 32, "affinity": 32, "physical": 16},
    "threads": {"torch": 16, "interop": 1, "OMP_NUM_THREADS": None},
    "torch": "2.15.0+cpu",
    "transformers": "5.17.0",
    "python": "3.11.6",
    "kernel": "6.6.119-49.27.tl4.x86_64",
    "model": {"path": "/data/home/lucasbai/models/Qwen3-0.6B"},
}

HW = {"logical_cpus": 32, "torch_threads": 16, "matmul_gflops_fp32": 577.8}


def _module():
    spec = importlib.util.spec_from_file_location("check_release_state", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _arm(root):
    return getattr(_module(), "_" + ARM + "_unbound")(root)


def _root(tmp_path, page=PAGE, env=ENV, hw=HW):
    root = tmp_path / "repo"
    (root / "benchmarks" / "results").mkdir(parents=True, exist_ok=True)
    results = root / "benchmarks" / "results"
    if page is not None:
        (results / "RESULTS.md").write_text(page, encoding="utf-8")
    if env is not None:
        (results / "env.json").write_text(json.dumps(env), encoding="utf-8")
    if hw is not None:
        (results / "hw.json").write_text(json.dumps(hw), encoding="utf-8")
    return root


def _swap(text, old, new):
    assert text.count(old) == 1, (old, text.count(old))
    return text.replace(old, new)


def test_the_real_archive_still_passes():
    assert _arm(ROOT) == []


def test_the_arm_is_wired_into_the_problem_list():
    source = MODULE_PATH.read_text(encoding="utf-8")
    assert ("    bad_environment_claims_are_the_probe_record = _" + ARM + "_unbound(root)\n") in source
    assert (
        '         "an environment claim is not the probe record: "\n'
        "         + \"; \".join(bad_environment_claims_are_the_probe_record)),\n"
    ) in source


def test_a_missing_page_is_left_alone(tmp_path):
    assert _arm(_root(tmp_path, page=None)) == []


def test_a_missing_probe_is_left_alone(tmp_path):
    assert _arm(_root(tmp_path, env=None)) == []
    assert _arm(_root(tmp_path, hw=None)) == []


def test_a_page_without_its_environment_section_is_left_alone(tmp_path):
    page = _swap(PAGE, "## 2. 环境与复现", "## 2. 别的小节")
    assert _arm(_root(tmp_path, page=page)) == []


def test_a_different_cpu_model_is_named(tmp_path):
    page = _swap(PAGE, "AMD EPYC 7K62 48-Core Processor", "AMD EPYC 7K83 48-Core Processor")
    assert _arm(_root(tmp_path, page=page)) == [
        "a results page states the CPU is AMD EPYC 7K83 48-Core Processor but the run recorded AMD EPYC 7K62 48-Core Processor"
    ]


def test_a_different_physical_core_count_is_named(tmp_path):
    page = _swap(PAGE, "16 物理核（32 逻辑核）", "24 物理核（32 逻辑核）")
    assert _arm(_root(tmp_path, page=page)) == [
        "a results page states 24 physical cores but the probe recorded 16"
    ]


def test_a_different_logical_core_count_is_named(tmp_path):
    page = _swap(PAGE, "16 物理核（32 逻辑核）", "16 物理核（64 逻辑核）")
    assert _arm(_root(tmp_path, page=page)) == [
        "a results page states 64 logical cores but the probe recorded 32"
    ]


def test_a_different_torch_build_is_named(tmp_path):
    page = _swap(PAGE, "torch 2.15.0+cpu", "torch 2.14.0+cpu")
    assert _arm(_root(tmp_path, page=page)) == [
        "a results page states torch 2.14.0+cpu but the run recorded 2.15.0+cpu"
    ]


def test_a_different_transformers_version_is_named(tmp_path):
    page = _swap(PAGE, "transformers 5.17.0", "transformers 5.16.0")
    assert _arm(_root(tmp_path, page=page)) == [
        "a results page states transformers 5.16.0 but the run recorded 5.17.0"
    ]


def test_a_different_python_version_is_named(tmp_path):
    page = _swap(PAGE, "Python 3.11.6", "Python 3.10.6")
    assert _arm(_root(tmp_path, page=page)) == [
        "a results page states Python 3.10.6 but the run recorded 3.11.6"
    ]


def test_a_different_kernel_is_named(tmp_path):
    page = _swap(PAGE, "kernel 6.6.119-49.27.tl4.x86_64", "kernel 6.6.119-49.28.tl4.x86_64")
    assert _arm(_root(tmp_path, page=page)) == [
        "a results page states kernel 6.6.119-49.28.tl4.x86_64 but the run recorded 6.6.119-49.27.tl4.x86_64"
    ]


def test_a_thread_count_the_run_did_not_use_is_named_twice(tmp_path):
    page = _swap(PAGE, "intra-op=16", "intra-op=8")
    assert _arm(_root(tmp_path, page=page)) == [
        "a results page states 8 torch intra-op threads but the run recorded 16",
        "a results page states 8 torch threads but the probe measured with 16",
    ]


def test_a_different_inter_op_count_is_named(tmp_path):
    page = _swap(PAGE, "inter-op=1", "inter-op=2")
    assert _arm(_root(tmp_path, page=page)) == [
        "a results page states 2 torch inter-op threads but the run recorded 1"
    ]


def test_a_different_model_path_is_named(tmp_path):
    page = _swap(PAGE, "/data/home/lucasbai/models/Qwen3-0.6B（", "/data/home/lucasbai/models/Qwen3-1.7B（")
    assert _arm(_root(tmp_path, page=page)) == [
        "a results page states the model at /data/home/lucasbai/models/Qwen3-1.7B but the run recorded /data/home/lucasbai/models/Qwen3-0.6B"
    ]


def test_a_missing_claim_is_named(tmp_path):
    page = _swap(PAGE, "- 线程：torch intra-op=16，inter-op=1, OMP=未设置\n", "")
    assert _arm(_root(tmp_path, page=page)) == [
        "a results page no longer states the thread policy it ran under"
    ]


def test_a_probe_that_records_no_such_field_is_left_alone(tmp_path):
    env = dict(ENV)
    env.pop("kernel")
    hw = {"torch_threads": 16}
    assert _arm(_root(tmp_path, env=env, hw=hw)) == []

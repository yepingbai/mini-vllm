"""Tests for the arm that holds the page's hardware probe to the probe file."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_probe_numbers_on_the_page_are_the_probe_it_ran_unbound"

HW = {
    "logical_cpus": 32,
    "torch_threads": 16,
    "memcpy_gbs": 52.2,
    "read_gbs": 68.1,
    "matmul_gflops_fp32": 577.8,
    "gemm_noise": 1.34,
    "matmul_size_fp32": 2048,
    "matmul_gflops_bf16": 0.6,
    "matmul_size_bf16": 1024,
    "bf16_emulated": True,
}

SECTION = [
    "## 3. 硬件探针与 roofline",
    "",
    "| 指标 | 实测 |",
    "| --- | --- |",
    "| 内存拷贝带宽 | 52.2 GB/s |",
    "| 内存读带宽 | 68.1 GB/s |",
    "| fp32 GEMM | 577.8 GFLOPS |",
    "| bf16 GEMM | 0.6 GFLOPS（1024² 矩阵，bf16 太慢放不下 2048²） |",
    "",
    "> 采样噪声：fp32 GEMM 的 max/min 为 **1.34×**，说明压测期间机器上还有别的负载。",
    "",
    "> 注意：bf16 GEMM 只有 fp32 的 0.10%——这颗 CPU 没有原生 BF16 指令。",
    "",
    "按每步读取 2.42 GB、68.1 GB/s 读带宽估算，单流 decode 的理论上界约 **28.1 tok/s**。",
    "",
]


def _module():
    spec = importlib.util.spec_from_file_location(
        "release_state_under_test", ROOT / "scripts" / "check_release_state.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def arm():
    return getattr(_module(), ARM)


def _root(tmp_path: Path, section: list[str] | None = None,
          hw: dict | None = None) -> Path:
    results = tmp_path / "benchmarks" / "results"
    results.mkdir(parents=True, exist_ok=True)
    probe = HW if hw is None else hw
    (results / "hw.json").write_text(json.dumps(probe, indent=1), encoding="utf-8")
    body = section if section is not None else list(SECTION)
    page = ["# 结果", "", "## 2. 环境与复现", "", *body, "## 4. S1 线程数扫描", ""]
    (results / "RESULTS.md").write_text("\n".join(page) + "\n", encoding="utf-8")
    return tmp_path


def _swap(section: list[str], old: str, new: str) -> list[str]:
    return [line.replace(old, new) for line in section]


def test_consistent_page_passes(arm, tmp_path):
    assert arm(_root(tmp_path)) == []


def test_copy_bandwidth_row_is_the_probe(arm, tmp_path):
    bad = arm(_root(tmp_path, _swap(SECTION, "| 52.2 GB/s |", "| 61.2 GB/s |")))
    assert len(bad) == 1 and "memcpy_gbs" in bad[0]


def test_read_bandwidth_row_is_the_probe(arm, tmp_path):
    bad = arm(_root(tmp_path, _swap(SECTION, "| 68.1 GB/s |", "| 71.4 GB/s |")))
    assert len(bad) == 1 and "read_gbs" in bad[0]


def test_fp32_rate_is_the_probe(arm, tmp_path):
    bad = arm(_root(tmp_path, _swap(SECTION, "| 577.8 GFLOPS |", "| 640.0 GFLOPS |")))
    assert len(bad) == 1 and "matmul_gflops_fp32" in bad[0]


def test_bf16_rate_is_the_probe(arm, tmp_path):
    bad = arm(_root(tmp_path, _swap(SECTION, "| 0.6 GFLOPS（", "| 2.6 GFLOPS（")))
    assert len(bad) == 1 and "matmul_gflops_bf16" in bad[0]


def test_noise_ratio_is_the_probe(arm, tmp_path):
    bad = arm(_root(tmp_path, _swap(SECTION, "max/min 为 **1.34×**", "max/min 为 **1.91×**")))
    assert len(bad) == 1 and "gemm_noise" in bad[0]


def test_repeated_bandwidth_is_the_probe(arm, tmp_path):
    bad = arm(_root(tmp_path, _swap(SECTION, "68.1 GB/s 读带宽估算", "60.4 GB/s 读带宽估算")))
    assert len(bad) == 1 and "read_gbs" in bad[0]


def test_bf16_share_is_the_two_probe_rates(arm, tmp_path):
    bad = arm(_root(tmp_path, _swap(SECTION, "只有 fp32 的 0.10%", "只有 fp32 的 4.50%")))
    assert len(bad) == 1 and "bf16 GEMM is 4.50%" in bad[0] and "0.1%" in bad[0]


def test_zero_fp32_rate_is_not_judged(arm, tmp_path):
    section = _swap(SECTION, "| 577.8 GFLOPS |", "| 0.0 GFLOPS |")
    assert arm(_root(tmp_path, section, hw=dict(HW, matmul_gflops_fp32=0.0))) == []


def test_finer_printed_precision_still_passes(arm, tmp_path):
    section = _swap(SECTION, "| 52.2 GB/s |", "| 52.20 GB/s |")
    assert arm(_root(tmp_path, section)) == []


def test_missing_page_is_not_judged(arm, tmp_path):
    root = _root(tmp_path)
    (root / "benchmarks" / "results" / "RESULTS.md").unlink()
    assert arm(root) == []


def test_missing_probe_is_not_judged(arm, tmp_path):
    root = _root(tmp_path)
    (root / "benchmarks" / "results" / "hw.json").unlink()
    assert arm(root) == []


def test_probe_that_is_not_an_object_is_not_judged(arm, tmp_path):
    root = _root(tmp_path)
    (root / "benchmarks" / "results" / "hw.json").write_text("[1, 2]", encoding="utf-8")
    assert arm(root) == []


def test_probe_that_does_not_parse_is_not_judged(arm, tmp_path):
    root = _root(tmp_path)
    (root / "benchmarks" / "results" / "hw.json").write_text("{not json", encoding="utf-8")
    assert arm(root) == []


def test_page_without_the_probe_section_is_not_judged(arm, tmp_path):
    page = ["# 结果", "", "## 2. 环境与复现", "", "| 内存拷贝带宽 | 99.9 GB/s |", ""]
    root = _root(tmp_path, section=page)
    assert arm(root) == []


def test_archive_itself_passes(arm):
    assert arm(ROOT) == []


def test_wiring_names_the_arm_and_its_message():
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert ("    bad_probe_numbers_on_the_page = "
            "_probe_numbers_on_the_page_are_the_probe_it_ran_unbound(root)\n") in source
    assert ("        (not bad_probe_numbers_on_the_page,\n"
            "         \"a results page quotes a hardware probe the probe file does not report: \"\n"
            "         + \"; \".join(bad_probe_numbers_on_the_page)),\n") in source

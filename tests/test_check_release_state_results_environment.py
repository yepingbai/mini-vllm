"""Tests for the arm that holds the page's environment section to env.json."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_results_page_environment_is_the_probe_it_ran_unbound"

ENV = {
    "timestamp": "2026-12-15T06:33:36+0800",
    "python": "3.11.6",
    "torch": "2.15.0+cpu",
    "transformers": "5.17.0",
    "kernel": "6.6.119-49.27.tl4.x86_64",
    "cpu_model": "AMD EPYC 7K62 48-Core Processor",
    "cpus": {"logical": 32, "affinity": 32, "physical": 16},
    "threads": {"torch": 16, "interop": 1, "OMP_NUM_THREADS": None,
                "MKL_NUM_THREADS": None},
    "mem_available_gb": 40.9,
}

SECTION = [
    "## 2. 环境与复现",
    "",
    "- CPU：AMD EPYC 7K62 48-Core Processor / 16 物理核（32 逻辑核）",
    "- torch 2.15.0+cpu / transformers 5.17.0 / Python 3.11.6 / kernel 6.6.119-49.27.tl4.x86_64",
    "- 线程：torch intra-op=16，inter-op=1, OMP=未设置",
    "- 模型：/data/home/lucasbai/models/Qwen3-0.6B（596M 参数估算），dtype=float32",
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
          env: dict | None = None) -> Path:
    results = tmp_path / "benchmarks" / "results"
    results.mkdir(parents=True, exist_ok=True)
    (results / "env.json").write_text(json.dumps(ENV if env is None else env, indent=1),
                                      encoding="utf-8")
    body = section if section is not None else list(SECTION)
    page = ["# 结果", "", *body, "## 3. 硬件探针与 roofline", ""]
    (results / "RESULTS.md").write_text("\n".join(page) + "\n", encoding="utf-8")
    return tmp_path


def _swap(section: list[str], old: str, new: str) -> list[str]:
    return [line.replace(old, new) for line in section]


def test_consistent_section_passes(arm, tmp_path):
    assert arm(_root(tmp_path)) == []


def test_cpu_model_is_the_probe(arm, tmp_path):
    bad = arm(_root(tmp_path, _swap(SECTION, "AMD EPYC 7K62", "AMD EPYC 9K84")))
    assert len(bad) == 1 and "cpu_model" in bad[0]


def test_physical_core_count_is_the_probe(arm, tmp_path):
    bad = arm(_root(tmp_path, _swap(SECTION, "16 物理核", "24 物理核")))
    assert len(bad) == 1 and "cpus.physical" in bad[0]


def test_logical_core_count_is_the_probe(arm, tmp_path):
    bad = arm(_root(tmp_path, _swap(SECTION, "32 逻辑核", "48 逻辑核")))
    assert len(bad) == 1 and "cpus.logical" in bad[0]


def test_torch_version_is_the_probe(arm, tmp_path):
    bad = arm(_root(tmp_path, _swap(SECTION, "torch 2.15.0+cpu", "torch 2.16.0+cpu")))
    assert len(bad) == 1 and "torch" in bad[0]


def test_transformers_version_is_the_probe(arm, tmp_path):
    bad = arm(_root(tmp_path, _swap(SECTION, "transformers 5.17.0", "transformers 5.18.0")))
    assert len(bad) == 1 and "transformers" in bad[0]


def test_python_version_is_the_probe(arm, tmp_path):
    bad = arm(_root(tmp_path, _swap(SECTION, "Python 3.11.6", "Python 3.12.1")))
    assert len(bad) == 1 and "python" in bad[0]


def test_kernel_is_the_probe(arm, tmp_path):
    bad = arm(_root(tmp_path, _swap(SECTION, "kernel 6.6.119", "kernel 6.7.001")))
    assert len(bad) == 1 and "6.7.001" in bad[0]


def test_intra_op_threads_are_the_probe(arm, tmp_path):
    bad = arm(_root(tmp_path, _swap(SECTION, "intra-op=16", "intra-op=8")))
    assert len(bad) == 1 and "threads.torch" in bad[0]


def test_inter_op_threads_are_the_probe(arm, tmp_path):
    bad = arm(_root(tmp_path, _swap(SECTION, "inter-op=1", "inter-op=4")))
    assert len(bad) == 1 and "threads.interop" in bad[0]


def test_unset_omp_hides_a_recorded_setting(arm, tmp_path):
    env = dict(ENV, threads=dict(ENV["threads"], OMP_NUM_THREADS="8"))
    bad = arm(_root(tmp_path, env=env))
    assert len(bad) == 1 and "OMP_NUM_THREADS" in bad[0]


def test_printed_omp_count_is_the_probe(arm, tmp_path):
    section = _swap(SECTION, "OMP=未设置", "OMP=8")
    env = dict(ENV, threads=dict(ENV["threads"], OMP_NUM_THREADS="8"))
    assert arm(_root(tmp_path, section, env)) == []


def test_missing_page_is_not_judged(arm, tmp_path):
    root = _root(tmp_path)
    (root / "benchmarks" / "results" / "RESULTS.md").unlink()
    assert arm(root) == []


def test_missing_probe_is_not_judged(arm, tmp_path):
    root = _root(tmp_path)
    (root / "benchmarks" / "results" / "env.json").unlink()
    assert arm(root) == []


def test_probe_that_is_not_an_object_is_not_judged(arm, tmp_path):
    root = _root(tmp_path, env={})
    (root / "benchmarks" / "results" / "env.json").write_text("[]", encoding="utf-8")
    assert arm(root) == []


def test_page_without_the_environment_section_is_not_judged(arm, tmp_path):
    section = ["## 1. 结论摘要", "", "- CPU：pasted elsewhere / 2 物理核（1 逻辑核）", ""]
    assert arm(_root(tmp_path, section)) == []


def test_archive_itself_passes_and_wiring_names_the_arm():
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert ("    bad_results_page_environment = "
            "_results_page_environment_is_the_probe_it_ran_unbound(root)\n") in source
    assert ("         \"a results page describes a machine the environment file does not: \"\n"
            "         + \"; \".join(bad_results_page_environment)),\n") in source
    assert getattr(_module(), ARM)(ROOT) == []

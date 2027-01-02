"""Tests for the arm that holds the registry page's summary block to the census."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_registry_page_summary_is_the_census_it_reports_unbound"

SUMMARY = [
    "| 项 | 数量 |",
    "| --- | --- |",
    "| ledger 条目总数 | 4 |",
    "| 可引用的 G4 绿点（`measured_clean`） | **1** |",
    "| 已实测但不稳定（`measured_unstable`） | 1 |",
    "| 记录 true 但结构上未测（`recorded_true_unmeasured`） | **1** |",
    "| 未评估（`not_assessed`） | 1 |",
    "| 有 metrics 的条目 | 1 |",
    "| 有 metrics 却改变判定的条目 | **0** |",
    "| true → false（把实测干净误判成失败） | **0** |",
    "| `recorded_g4 != structural_g4` 的条目 | 2 |",
    "",
]

ENTRIES = [
    {"run_id": "a", "decision": "accepted", "status": "measured_clean",
     "recorded_g4": True, "structural_g4": True, "metrics": "measured"},
    {"run_id": "b", "decision": "rejected", "status": "measured_unstable",
     "recorded_g4": False, "structural_g4": True, "metrics": "null"},
    {"run_id": "c", "decision": "rejected", "status": "recorded_true_unmeasured",
     "recorded_g4": True, "structural_g4": None, "metrics": "empty"},
    {"run_id": "d", "decision": "timeout", "status": "not_assessed",
     "recorded_g4": None, "structural_g4": None, "metrics": "null"},
]

REGISTRY = {
    "by_status": {"measured_clean": 1, "measured_unstable": 1,
                  "recorded_true_unmeasured": 1, "not_assessed": 1,
                  "contradiction": 0, "recorded_false_unmeasured": 0},
    "entries": ENTRIES,
}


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


def _root(tmp_path: Path, summary: list[str] | None = None,
          registry: dict | None = None) -> Path:
    results = tmp_path / "benchmarks" / "results"
    results.mkdir(parents=True, exist_ok=True)
    (results / "gate_registry.json").write_text(
        json.dumps(REGISTRY if registry is None else registry, indent=1), encoding="utf-8")
    body = summary if summary is not None else list(SUMMARY)
    page = ["# G4 登记", "", "## 为什么存在这张表", "", "prose", "", "## 汇总", "", *body,
            "## 全表", "", "| run_id | 决策 |", "| --- | --- |", "| a | accepted |", ""]
    (results / "GATE_REGISTRY.md").write_text("\n".join(page) + "\n", encoding="utf-8")
    return tmp_path


def _swap(summary: list[str], old: str, new: str) -> list[str]:
    return [line.replace(old, new) for line in summary]


def test_consistent_summary_passes(arm, tmp_path):
    assert arm(_root(tmp_path)) == []


def test_total_entry_count_is_the_entries(arm, tmp_path):
    bad = arm(_root(tmp_path, _swap(SUMMARY, "| ledger 条目总数 | 4 |", "| ledger 条目总数 | 5 |")))
    assert len(bad) == 1 and "ledger 条目总数" in bad[0]


def test_green_count_is_the_census(arm, tmp_path):
    bad = arm(_root(tmp_path, _swap(
        SUMMARY, "| 可引用的 G4 绿点（`measured_clean`） | **1** |",
        "| 可引用的 G4 绿点（`measured_clean`） | **2** |")))
    assert len(bad) == 1 and "可引用的 G4 绿点" in bad[0]


def test_unstable_count_is_the_census(arm, tmp_path):
    bad = arm(_root(tmp_path, _swap(SUMMARY, "| 已实测但不稳定（`measured_unstable`） | 1 |",
                                      "| 已实测但不稳定（`measured_unstable`） | 3 |")))
    assert len(bad) == 1 and "已实测但不稳定" in bad[0]


def test_recorded_unmeasured_count_is_the_census(arm, tmp_path):
    bad = arm(_root(tmp_path, _swap(
        SUMMARY, "| 记录 true 但结构上未测（`recorded_true_unmeasured`） | **1** |",
        "| 记录 true 但结构上未测（`recorded_true_unmeasured`） | **7** |")))
    assert len(bad) == 1 and "记录 true 但结构上未测" in bad[0]


def test_not_assessed_count_is_the_census(arm, tmp_path):
    bad = arm(_root(tmp_path, _swap(SUMMARY, "| 未评估（`not_assessed`） | 1 |",
                                      "| 未评估（`not_assessed`） | 9 |")))
    assert len(bad) == 1 and "未评估" in bad[0]


def test_metrics_count_is_the_measured_marker(arm, tmp_path):
    bad = arm(_root(tmp_path, _swap(SUMMARY, "| 有 metrics 的条目 | 1 |",
                                      "| 有 metrics 的条目 | 4 |")))
    assert len(bad) == 1 and "有 metrics 的条目" in bad[0]


def test_metrics_changed_verdict_count_is_its_own_count(arm, tmp_path):
    registry = dict(REGISTRY, entries=[
        dict(ENTRIES[0], recorded_g4=False, structural_g4=True, metrics="measured"),
        dict(ENTRIES[1], recorded_g4=True),
        *ENTRIES[2:],
    ])
    bad = arm(_root(tmp_path, registry=registry))
    assert len(bad) == 1 and "有 metrics 却改变判定" in bad[0]


def test_true_to_false_count_is_its_own_count(arm, tmp_path):
    registry = dict(REGISTRY, entries=[
        *ENTRIES[:2], dict(ENTRIES[2], structural_g4=False), ENTRIES[3],
    ])
    bad = arm(_root(tmp_path, registry=registry))
    assert len(bad) == 1 and "true → false" in bad[0]


def test_disagreement_count_is_its_own_count(arm, tmp_path):
    bad = arm(_root(tmp_path, _swap(SUMMARY, "| `recorded_g4 != structural_g4` 的条目 | 2 |",
                                      "| `recorded_g4 != structural_g4` 的条目 | 0 |")))
    assert len(bad) == 1 and "recorded_g4 != structural_g4" in bad[0]


def test_missing_page_is_not_judged(arm, tmp_path):
    root = _root(tmp_path)
    (root / "benchmarks" / "results" / "GATE_REGISTRY.md").unlink()
    assert arm(root) == []


def test_missing_registry_is_not_judged(arm, tmp_path):
    root = _root(tmp_path)
    (root / "benchmarks" / "results" / "gate_registry.json").unlink()
    assert arm(root) == []


def test_registry_without_entries_is_not_judged(arm, tmp_path):
    assert arm(_root(tmp_path, registry={"by_status": {}})) == []


def test_registry_that_does_not_parse_is_not_judged(arm, tmp_path):
    root = _root(tmp_path)
    (root / "benchmarks" / "results" / "gate_registry.json").write_text("{oops", encoding="utf-8")
    assert arm(root) == []


def test_page_without_the_summary_block_is_not_judged(arm, tmp_path):
    page = ["# G4 登记", "", "## 全表", "", "| ledger 条目总数 | 99 |", ""]
    assert arm(_root(tmp_path, page)) == []


def test_thousands_separator_is_read(arm, tmp_path):
    section = _swap(SUMMARY, "| ledger 条目总数 | 4 |", "| ledger 条目总数 | 4 |")
    registry = dict(REGISTRY, entries=ENTRIES)
    section = [line.replace("| ledger 条目总数 | 4 |", "| ledger 条目总数 | 4 |") for line in section]
    root = _root(tmp_path, section, registry)
    bad = arm(root)
    assert bad == []


def test_archive_itself_passes_and_wiring_names_the_arm():
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert ("    bad_registry_page_summary = "
            "_registry_page_summary_is_the_census_it_reports_unbound(root)\n") in source
    assert ("         \"a registry page states a census its own registry does not: \"\n"
            "         + \"; \".join(bad_registry_page_summary)),\n") in source
    assert getattr(_module(), ARM)(ROOT) == []

"""A runbook section's suite counts must be the counts its run recorded.

Measured: 61 sections state their counts beside a named run, and all 61 match the
passed and failed numbers their run's pytest.json recorded.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _artifact(root, run, passed, failed=0, baseline=None):
    d = Path(root) / "benchmarks" / "results" / "gates" / run
    d.mkdir(parents=True, exist_ok=True)
    body = {"run_id": run, "passed": passed, "failed": failed}
    if baseline is not None:
        body["baseline"] = baseline
    (d / "pytest.json").write_text(json.dumps(body))


def _runbook(root, text):
    d = Path(root) / "docs"
    d.mkdir(parents=True, exist_ok=True)
    (d / "CYCLE_RUNBOOK.md").write_text(text)


def _section(number, run, body):
    return f"## {number} Cycle {run} (tooling): x\n\n{body}\n\n"


def test_counts_that_match_the_artifact_are_green(tmp_path):
    _artifact(tmp_path, "210000", 1299)
    _runbook(tmp_path, _section("7.1", "210000", "**计数。** 1299 passed / 0 failed（基线 1284，+15）"))
    assert crs._runbook_suite_count_unbound(tmp_path) == []


def test_a_passed_count_above_the_artifact_is_red(tmp_path):
    _artifact(tmp_path, "210001", 1284)
    _runbook(tmp_path, _section("7.2", "210001", "1310 passed / 0 failed（基线 1284，+15）"))
    bad = crs._runbook_suite_count_unbound(tmp_path)
    assert len(bad) == 1 and "210001" in bad[0] and "passed" in bad[0]


def test_a_failed_count_that_hides_a_failure_is_red(tmp_path):
    _artifact(tmp_path, "210002", 1299, failed=4)
    _runbook(tmp_path, _section("7.3", "210002", "1299 passed / 0 failed（基线 1284，+15）"))
    bad = crs._runbook_suite_count_unbound(tmp_path)
    assert len(bad) == 1 and "failed" in bad[0]


def test_the_text_names_the_section(tmp_path):
    _artifact(tmp_path, "210003", 1)
    _runbook(tmp_path, _section("7.44", "210003", "99 passed / 0 failed（基线 1，+98）"))
    assert "§7.44" in crs._runbook_suite_count_unbound(tmp_path)[0]


def test_a_section_without_counts_is_not_judged(tmp_path):
    _artifact(tmp_path, "210004", 1)
    _runbook(tmp_path, _section("7.5", "210004", "这一轮只加了一条臂。"))
    assert crs._runbook_suite_count_unbound(tmp_path) == []


def test_a_section_without_a_run_is_not_judged(tmp_path):
    _runbook(tmp_path, "## 7.6 旧的一节\n\n1299 passed / 0 failed（基线 1284，+15）\n\n")
    assert crs._runbook_suite_count_unbound(tmp_path) == []


def test_a_run_without_an_artifact_is_not_judged(tmp_path):
    _runbook(tmp_path, _section("7.7", "210007", "1299 passed / 0 failed（基线 1284，+15）"))
    assert crs._runbook_suite_count_unbound(tmp_path) == []


def test_an_unreadable_artifact_is_not_judged(tmp_path):
    d = Path(tmp_path) / "benchmarks/results/gates/210008"
    d.mkdir(parents=True)
    (d / "pytest.json").write_text("not json")
    _runbook(tmp_path, _section("7.8", "210008", "1299 passed / 0 failed（基线 1284，+15）"))
    assert crs._runbook_suite_count_unbound(tmp_path) == []


def test_the_baseline_narration_is_not_judged(tmp_path):
    _artifact(tmp_path, "210009", 1299, baseline=999)
    _runbook(tmp_path, _section("7.9", "210009", "1299 passed / 0 failed（基线 1284，+15）"))
    assert crs._runbook_suite_count_unbound(tmp_path) == []


def test_the_added_count_narration_is_not_judged(tmp_path):
    _artifact(tmp_path, "210010", 1299)
    _runbook(tmp_path, _section("7.10", "210010", "1299 passed / 0 failed（基线 1，+7）"))
    assert crs._runbook_suite_count_unbound(tmp_path) == []


def test_a_boolean_recorded_field_is_not_judged(tmp_path):
    d = Path(tmp_path) / "benchmarks/results/gates/210011"
    d.mkdir(parents=True)
    (d / "pytest.json").write_text(json.dumps({"passed": True, "failed": 0}))
    _runbook(tmp_path, _section("7.11", "210011", "1299 passed / 0 failed（基线 1284，+15）"))
    assert crs._runbook_suite_count_unbound(tmp_path) == []


def test_a_run_suffix_is_read_as_part_of_the_run_name(tmp_path):
    _artifact(tmp_path, "210012-r2", 77)
    _runbook(tmp_path, _section("7.12", "210012-r2", "77 passed / 0 failed（基线 62，+15）"))
    assert crs._runbook_suite_count_unbound(tmp_path) == []


def test_two_bad_sections_are_reported_separately(tmp_path):
    _artifact(tmp_path, "210013", 10)
    _artifact(tmp_path, "210014", 20)
    _runbook(tmp_path, _section("7.13", "210013", "11 passed / 0 failed（基线 1，+10）")
                     + _section("7.14", "210014", "21 passed / 0 failed（基线 1，+20）"))
    assert len(crs._runbook_suite_count_unbound(tmp_path)) == 2


def test_a_tree_without_a_runbook_is_green(tmp_path):
    _artifact(tmp_path, "210015", 1)
    assert crs._runbook_suite_count_unbound(tmp_path) == []


def test_a_later_section_does_not_carry_the_earlier_counts(tmp_path):
    _artifact(tmp_path, "210016", 10)
    _runbook(tmp_path, _section("7.15", "210016", "这一轮没有写计数。")
                     + _section("7.16", "210016", "11 passed / 0 failed（基线 1，+10）"))
    bad = crs._runbook_suite_count_unbound(tmp_path)
    assert len(bad) == 1 and "§7.16" in bad[0]

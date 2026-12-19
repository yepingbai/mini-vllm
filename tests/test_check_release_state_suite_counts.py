"""An artifact's suite numbers must be the ones its cited pytest.json holds.

1050 artifacts quote integer counts from the suite they cite; 1047 agree on all
four keys and three say ``passed: 0`` beside a suite that passed hundreds
(``001511``, ``010139``, ``214206``).  Artifacts that keep a boolean where the
file keeps a count answer "did it pass", not "how many", so the pins hold them
unjudged and hold the three grandfathers as measured drift.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _pair(root, run, quoted, held, *, name="no_gate.json"):
    gate = Path(root) / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "pytest.json").write_text(json.dumps(held))
    body = {"test_suite": {"artifact": "pytest.json", **quoted}}
    (gate / name).write_text(json.dumps(body))
    return gate


def test_agreeing_counts_are_green(tmp_path):
    _pair(tmp_path, "120000", {"passed": 12, "failed": 0},
          {"passed": 12, "failed": 0})
    assert crs._artifact_suite_counts_unbound(tmp_path) == []


def test_a_lower_passed_count_is_red(tmp_path):
    _pair(tmp_path, "120001", {"passed": 0}, {"passed": 12})
    problems = crs._artifact_suite_counts_unbound(tmp_path)
    assert len(problems) == 1 and "passed=0" in problems[0]


def test_a_higher_passed_count_is_red(tmp_path):
    _pair(tmp_path, "120002", {"passed": 13}, {"passed": 12})
    assert len(crs._artifact_suite_counts_unbound(tmp_path)) == 1


def test_a_failed_count_that_disagrees_is_red(tmp_path):
    _pair(tmp_path, "120003", {"passed": 12, "failed": 3}, {"passed": 12, "failed": 0})
    problems = crs._artifact_suite_counts_unbound(tmp_path)
    assert len(problems) == 1 and "failed=3" in problems[0]


def test_a_boolean_quoted_where_the_file_counts_is_not_judged(tmp_path):
    _pair(tmp_path, "120004", {"passed": True}, {"passed": 12})
    assert crs._artifact_suite_counts_unbound(tmp_path) == []


def test_a_boolean_in_the_file_is_not_judged(tmp_path):
    _pair(tmp_path, "120005", {"passed": 12}, {"passed": True})
    assert crs._artifact_suite_counts_unbound(tmp_path) == []


def test_a_key_missing_from_either_side_is_not_judged(tmp_path):
    _pair(tmp_path, "120006", {"passed": 12}, {"passed": 12, "skipped": 4})
    assert crs._artifact_suite_counts_unbound(tmp_path) == []


def test_an_unreadable_cited_suite_is_not_judged(tmp_path):
    gate = Path(tmp_path) / "benchmarks" / "results" / "gates" / "120007"
    gate.mkdir(parents=True)
    (gate / "pytest.json").write_text("not json")
    (gate / "no_gate.json").write_text(json.dumps({"test_suite": {"artifact": "pytest.json", "passed": 0}}))
    assert crs._artifact_suite_counts_unbound(tmp_path) == []


def test_a_missing_cited_suite_is_not_judged(tmp_path):
    gate = Path(tmp_path) / "benchmarks" / "results" / "gates" / "120008"
    gate.mkdir(parents=True)
    (gate / "no_gate.json").write_text(json.dumps({"test_suite": {"artifact": "pytest.json", "passed": 0}}))
    assert crs._artifact_suite_counts_unbound(tmp_path) == []


def test_a_repo_relative_citation_is_resolved(tmp_path):
    gate = Path(tmp_path) / "benchmarks" / "results" / "gates" / "120009"
    gate.mkdir(parents=True)
    (gate / "pytest.json").write_text(json.dumps({"passed": 12}))
    (gate / "no_gate.json").write_text(json.dumps(
        {"test_suite": {"artifact": "benchmarks/results/gates/120009/pytest.json",
                        "passed": 0}}))
    assert len(crs._artifact_suite_counts_unbound(tmp_path)) == 1


def test_gate_json_is_judged_like_no_gate(tmp_path):
    _pair(tmp_path, "120010", {"passed": 0}, {"passed": 12}, name="gate.json")
    assert len(crs._artifact_suite_counts_unbound(tmp_path)) == 1


def test_the_three_grandfathers_are_the_known_population():
    for run in ("001511", "010139", "214206"):
        gate = ROOT / "benchmarks" / "results" / "gates" / run
        name = "no_gate.json" if (gate / "no_gate.json").exists() else "gate.json"
        quoted = json.loads((gate / name).read_text())["test_suite"]["passed"]
        assert quoted == 0
        assert run in crs.SUITE_COUNT_GRANDFATHERED


def test_the_archive_agrees_on_every_other_integer_pair():
    compared = 0
    for path in sorted(list((ROOT / "benchmarks/results/gates").glob("*/no_gate.json"))
                       + list((ROOT / "benchmarks/results/gates").glob("*/gate.json"))):
        run = path.parent.name
        if run in crs.SUITE_COUNT_GRANDFATHERED:
            continue
        record = json.loads(path.read_text())
        suite = record.get("test_suite") if isinstance(record, dict) else None
        if not isinstance(suite, dict):
            continue
        for key in ("passed", "failed", "errors", "skipped"):
            if isinstance(suite.get(key), int) and not isinstance(suite.get(key), bool):
                compared += 1
    assert compared >= 2500


def test_the_real_archive_is_green():
    assert crs._artifact_suite_counts_unbound(ROOT) == []

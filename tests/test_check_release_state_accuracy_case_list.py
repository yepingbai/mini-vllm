"""The cases an accuracy block enumerates must be the sweep it reports.

A block carries the sweep twice: the list of per-case results and the tally with
the verdict summarising them.  Nothing read the list against the summary, so a
block could report twelve cases while enumerating three, or pass while one of its
own listed cases says it did not match.

Measured: 86 documents enumerate their cases, each list has exactly ``total``
entries (1032 case results), and no listed case contradicts the pass.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _doc(root, run, block, name="comparison.json"):
    folder = Path(root) / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"accuracy": block}))


def _case(case_id, exact):
    return {"id": case_id, "exact": exact}


def test_a_list_matching_its_total_is_green(tmp_path):
    _doc(tmp_path, "180000", {"total": 2, "passed": True,
                              "cases": [_case("acc-01", True), _case("acc-02", True)]})
    assert crs._accuracy_case_list_unbound(tmp_path) == []


def test_a_list_shorter_than_its_total_is_red(tmp_path):
    _doc(tmp_path, "180001", {"total": 3, "passed": True,
                              "cases": [_case("acc-01", True)]})
    bad = crs._accuracy_case_list_unbound(tmp_path)
    assert len(bad) == 1 and "enumerates 1 cases" in bad[0] and "total=3" in bad[0]


def test_a_list_longer_than_its_total_is_red(tmp_path):
    _doc(tmp_path, "180002", {"total": 1, "passed": True,
                              "cases": [_case("acc-01", True), _case("acc-02", True)]})
    assert len(crs._accuracy_case_list_unbound(tmp_path)) == 1


def test_a_pass_beside_a_mismatched_listed_case_is_red(tmp_path):
    _doc(tmp_path, "180003", {"total": 2, "passed": True,
                              "cases": [_case("acc-01", True), _case("acc-02", False)]})
    bad = crs._accuracy_case_list_unbound(tmp_path)
    assert len(bad) == 1 and "exact=false" in bad[0] and "acc-02" in bad[0]


def test_a_failure_beside_a_mismatched_case_is_not_judged(tmp_path):
    _doc(tmp_path, "180004", {"total": 2, "passed": False,
                              "cases": [_case("acc-01", True), _case("acc-02", False)]})
    assert crs._accuracy_case_list_unbound(tmp_path) == []


def test_the_text_names_the_file_it_read(tmp_path):
    _doc(tmp_path, "180005", {"total": 2, "passed": True,
                              "cases": [_case("acc-01", False)]})
    text = crs._accuracy_case_list_unbound(tmp_path)[0]
    assert "180005/comparison.json" in text


def test_a_block_without_cases_is_not_judged(tmp_path):
    _doc(tmp_path, "180006", {"total": 12, "passed": True})
    assert crs._accuracy_case_list_unbound(tmp_path) == []


def test_a_block_without_a_total_is_not_judged(tmp_path):
    _doc(tmp_path, "180007", {"passed": True, "cases": [_case("acc-01", True)]})
    assert crs._accuracy_case_list_unbound(tmp_path) == []


def test_a_cases_field_that_is_not_a_list_is_not_judged(tmp_path):
    _doc(tmp_path, "180008", {"total": 12, "passed": True, "cases": 12})
    assert crs._accuracy_case_list_unbound(tmp_path) == []


def test_a_case_entry_without_a_boolean_exact_is_not_judged(tmp_path):
    _doc(tmp_path, "180009", {"total": 1, "passed": True, "cases": [{"id": "acc-01"}]})
    assert crs._accuracy_case_list_unbound(tmp_path) == []


def test_a_case_entry_that_is_not_a_mapping_is_not_judged(tmp_path):
    _doc(tmp_path, "180010", {"total": 1, "passed": True, "cases": ["acc-01"]})
    assert crs._accuracy_case_list_unbound(tmp_path) == []


def test_a_nested_comparison_is_judged(tmp_path):
    _doc(tmp_path, "180011", {"total": 1, "passed": True,
                              "cases": [_case("acc-01", False)]},
         name="lane-b/result.json")
    bad = crs._accuracy_case_list_unbound(tmp_path)
    assert len(bad) == 1 and "lane-b/result.json" in bad[0]


def test_an_integer_total_is_compared_by_value(tmp_path):
    _doc(tmp_path, "180012", {"total": 2.0, "passed": True,
                              "cases": [_case("acc-01", True), _case("acc-02", True)]})
    assert crs._accuracy_case_list_unbound(tmp_path) == []


def test_a_block_that_is_not_a_mapping_is_not_judged(tmp_path):
    _doc(tmp_path, "180013", [2, True])
    assert crs._accuracy_case_list_unbound(tmp_path) == []


def test_an_empty_tree_is_green(tmp_path):
    assert crs._accuracy_case_list_unbound(tmp_path) == []

"""A round's filing never files one proposal id twice."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_filing_files_no_proposal_id_twice_unbound"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_release_state"] = module
    spec.loader.exec_module(module)
    return module


def _filing(tmp_path: Path, run: str, payload) -> Path:
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    text = payload if isinstance(payload, str) else json.dumps(payload)
    (gate / "proposals.json").write_text(text, encoding="utf-8")
    return tmp_path


def test_distinct_ids_are_green(checked, tmp_path):
    _filing(tmp_path, "120000", {"proposals": [{"id": "a-1"}, {"id": "a-2"}]})
    assert checked._filing_files_no_proposal_id_twice_unbound(tmp_path) == []


def test_a_repeated_id_is_reported(checked, tmp_path):
    _filing(tmp_path, "120000", {"proposals": [{"id": "a-1"}, {"id": "a-1"}]})
    findings = checked._filing_files_no_proposal_id_twice_unbound(tmp_path)
    assert len(findings) == 1
    assert "a-1" in findings[0] and "120000" in findings[0]


def test_three_copies_are_one_finding_naming_the_count(checked, tmp_path):
    _filing(tmp_path, "120000", {"proposals": [{"id": "a-1"}] * 3})
    findings = checked._filing_files_no_proposal_id_twice_unbound(tmp_path)
    assert len(findings) == 1 and "3 times" in findings[0]


def test_padding_is_tolerated_the_way_the_writers_strip_it(checked, tmp_path):
    _filing(tmp_path, "120000", {"proposals": [{"id": " a-1 "}, {"id": "a-1"}]})
    assert len(checked._filing_files_no_proposal_id_twice_unbound(tmp_path)) == 1


def test_two_ids_that_differ_only_in_case_are_distinct(checked, tmp_path):
    _filing(tmp_path, "120000", {"proposals": [{"id": "A-1"}, {"id": "a-1"}]})
    assert checked._filing_files_no_proposal_id_twice_unbound(tmp_path) == []


def test_each_directory_is_judged_on_its_own(checked, tmp_path):
    _filing(tmp_path, "120000", {"proposals": [{"id": "a-1"}]})
    _filing(tmp_path, "130000", {"proposals": [{"id": "a-1"}]})
    assert checked._filing_files_no_proposal_id_twice_unbound(tmp_path) == []


def test_an_entry_without_an_id_is_not_judged(checked, tmp_path):
    _filing(tmp_path, "120000", {"proposals": [{"title": "x"}, {"title": "y"}]})
    assert checked._filing_files_no_proposal_id_twice_unbound(tmp_path) == []


def test_a_blank_id_is_not_judged(checked, tmp_path):
    _filing(tmp_path, "120000", {"proposals": [{"id": "  "}, {"id": "  "}]})
    assert checked._filing_files_no_proposal_id_twice_unbound(tmp_path) == []


def test_a_non_string_id_is_not_judged(checked, tmp_path):
    _filing(tmp_path, "120000", {"proposals": [{"id": 1}, {"id": 1}]})
    assert checked._filing_files_no_proposal_id_twice_unbound(tmp_path) == []


def test_a_filing_without_a_list_is_not_judged(checked, tmp_path):
    _filing(tmp_path, "120000", {"proposals": {"a-1": 2}})
    assert checked._filing_files_no_proposal_id_twice_unbound(tmp_path) == []


def test_a_whole_list_document_is_read_the_way_the_older_shape_wrote_it(checked, tmp_path):
    _filing(tmp_path, "120000", [{"id": "a-1"}, {"id": "a-1"}])
    assert checked._filing_files_no_proposal_id_twice_unbound(tmp_path) == []


def test_an_unreadable_filing_is_not_judged(checked, tmp_path):
    _filing(tmp_path, "120000", "{not json")
    assert checked._filing_files_no_proposal_id_twice_unbound(tmp_path) == []


def test_a_tree_without_gates_is_not_reported(checked, tmp_path):
    assert checked._filing_files_no_proposal_id_twice_unbound(tmp_path) == []

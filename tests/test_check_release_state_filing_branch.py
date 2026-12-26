"""A filing's branch must denote the round the filing sits under."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_filing_branch_names_the_round_that_filed_it_unbound"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_release_state"] = module
    spec.loader.exec_module(module)
    return module


def _round(root: Path, run: str, branch) -> Path:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(json.dumps({"branch": branch}), encoding="utf-8")
    return root


def test_a_branch_naming_its_own_round_is_green(checked, tmp_path):
    _round(tmp_path, "202533", "bench-dev-improved-202533-agent1")
    assert checked._filing_branch_names_the_round_that_filed_it_unbound(tmp_path) == []


def test_a_branch_with_the_retry_suffix_last_is_green(checked, tmp_path):
    _round(tmp_path, "143001-r2", "bench-dev-improved-143001-agent1-r2")
    assert checked._filing_branch_names_the_round_that_filed_it_unbound(tmp_path) == []


def test_padding_around_the_branch_is_ignored(checked, tmp_path):
    _round(tmp_path, "202533", "  bench-dev-improved-202533-agent1  ")
    assert checked._filing_branch_names_the_round_that_filed_it_unbound(tmp_path) == []


def test_another_rounds_branch_is_reported(checked, tmp_path):
    _round(tmp_path, "202533", "bench-dev-improved-193045-agent1")
    findings = checked._filing_branch_names_the_round_that_filed_it_unbound(tmp_path)
    assert len(findings) == 1
    assert "202533" in findings[0]
    assert "193045" in findings[0]


def test_the_filing_is_named_in_the_finding(checked, tmp_path):
    _round(tmp_path, "202533", "bench-dev-improved-193045-agent1")
    findings = checked._filing_branch_names_the_round_that_filed_it_unbound(tmp_path)
    assert "gates/202533/proposals.json" in findings[0]


def test_a_bare_round_name_is_not_a_branch(checked, tmp_path):
    _round(tmp_path, "202533", "side-line")
    findings = checked._filing_branch_names_the_round_that_filed_it_unbound(tmp_path)
    assert len(findings) == 1


def test_each_filing_is_reported_once(checked, tmp_path):
    _round(tmp_path, "202533", "bench-dev-improved-193045-agent1")
    _round(tmp_path, "202600", "bench-dev-improved-193045-agent1")
    findings = checked._filing_branch_names_the_round_that_filed_it_unbound(tmp_path)
    assert len(findings) == 2
    assert "202533" in findings[0]
    assert "202600" in findings[1]


def test_a_filing_without_a_branch_is_not_judged(checked, tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "202533"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(json.dumps({"cycle": "202533"}), encoding="utf-8")
    assert checked._filing_branch_names_the_round_that_filed_it_unbound(tmp_path) == []


def test_a_blank_branch_is_not_judged(checked, tmp_path):
    _round(tmp_path, "202533", "   ")
    assert checked._filing_branch_names_the_round_that_filed_it_unbound(tmp_path) == []


def test_a_branch_that_is_not_a_string_is_not_judged(checked, tmp_path):
    _round(tmp_path, "202533", 202533)
    assert checked._filing_branch_names_the_round_that_filed_it_unbound(tmp_path) == []


def test_a_null_branch_is_not_judged(checked, tmp_path):
    _round(tmp_path, "202533", None)
    assert checked._filing_branch_names_the_round_that_filed_it_unbound(tmp_path) == []


def test_a_filing_that_is_not_an_object_is_not_judged(checked, tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "202533"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(json.dumps(["202533"]), encoding="utf-8")
    assert checked._filing_branch_names_the_round_that_filed_it_unbound(tmp_path) == []


def test_the_real_archive_still_passes(checked):
    assert checked._filing_branch_names_the_round_that_filed_it_unbound(ROOT) == []

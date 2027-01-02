"""Tests for the arm that reads whether a proposal file files a proposal.

``gates/<run>/proposals.json`` is the lane record of a round.  It was written in
two shapes -- an object carrying a ``proposals`` list and a bare list -- and the
arm under test reads one relation over both: a file that carries a proposal list
carries at least one proposal.  It does not judge the ids, the lanes, the order
or the decision that follows.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parent.parent
CHECKER = ROOT / "scripts" / "check_release_state.py"


def _load_checker() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_release_state_proposal_file", CHECKER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


crs = _load_checker()
arm = getattr(crs, "_a_proposal_file_files_at_least_one_proposal" + "_unbound")


def _write(root: Path, run: str, doc: object) -> Path:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(json.dumps(doc), encoding="utf-8")
    return root


def test_the_real_tree_is_silent() -> None:
    assert arm(ROOT) == []


def test_a_tree_without_gate_directories_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_object_shape_with_one_proposal_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "111111", {"proposals": [{"id": "111111-p1"}]})
    assert arm(tmp_path) == []


def test_a_bare_list_with_one_proposal_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "111111", [{"id": "111111-p1"}])
    assert arm(tmp_path) == []


def test_an_empty_list_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "111111", [])
    found = arm(tmp_path)
    assert len(found) == 1
    assert "gates/111111/proposals.json" in found[0]


def test_an_empty_object_list_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "222222", {"proposals": []})
    found = arm(tmp_path)
    assert len(found) == 1
    assert "gates/222222/proposals.json" in found[0]


def test_the_finding_says_the_record_files_nothing(tmp_path: Path) -> None:
    _write(tmp_path, "333333", [])
    found = arm(tmp_path)
    assert "files no proposal" in found[0]


def test_the_finding_names_the_run(tmp_path: Path) -> None:
    _write(tmp_path, "444444", {"proposals": []})
    assert "gates/444444/" in arm(tmp_path)[0]


def test_an_object_without_a_proposals_key_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "555555", {"filed_at": "2026-01-01T00:00:00+0800"})
    assert arm(tmp_path) == []


def test_an_object_whose_proposals_is_not_a_list_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "666666", {"proposals": "none"})
    assert arm(tmp_path) == []


def test_a_scalar_document_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "777777", 7)
    assert arm(tmp_path) == []


def test_an_unreadable_file_is_not_reported(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "888888"
    gate.mkdir(parents=True)
    (gate / "proposals.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_two_empty_files_are_both_reported(tmp_path: Path) -> None:
    _write(tmp_path, "121212", [])
    _write(tmp_path, "131313", {"proposals": []})
    found = arm(tmp_path)
    assert len(found) == 2


def test_one_empty_beside_one_filled_file_reports_only_the_empty(tmp_path: Path) -> None:
    _write(tmp_path, "141414", [{"id": "141414-p1"}])
    _write(tmp_path, "151515", [])
    found = arm(tmp_path)
    assert len(found) == 1
    assert "gates/151515/" in found[0]


def test_findings_are_ordered_by_run(tmp_path: Path) -> None:
    _write(tmp_path, "171717", [])
    _write(tmp_path, "161616", [])
    found = arm(tmp_path)
    assert "gates/161616/" in found[0]
    assert "gates/171717/" in found[1]


def test_a_proposal_file_in_a_deeper_directory_is_not_read(tmp_path: Path) -> None:
    deep = tmp_path / "benchmarks" / "results" / "gates" / "181818" / "nested"
    deep.mkdir(parents=True)
    (deep / "proposals.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_arm_reads_a_file_by_its_directory_name(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "191919"
    gate.mkdir(parents=True)
    (gate / "proposals.json").write_text("[]", encoding="utf-8")
    assert "gates/191919/proposals.json" in arm(tmp_path)[0]


def test_the_arm_does_not_read_the_decision_beside_it(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "202020"
    gate.mkdir(parents=True)
    (gate / "proposals.json").write_text(json.dumps([]), encoding="utf-8")
    (gate / "proposals_decision.json").write_text(json.dumps({"filed": []}), encoding="utf-8")
    assert len(arm(tmp_path)) == 1

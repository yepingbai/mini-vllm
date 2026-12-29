"""Tests for the arm that reads whether a proposal's ``binds`` is a count.

``gates/<run>/proposals.json`` prices each candidate over a census: ``binds`` is
how many records were read and ``breaks`` how many of them failed.  The arm
under test reads one relation over both file shapes: a proposal that states
``binds`` states a non-negative whole number.  It does not judge ``breaks``
against ``binds``, the ids, the lanes or the order of anything.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parent.parent
CHECKER = ROOT / "scripts" / "check_release_state.py"


def _load_checker() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_release_state_proposal_binds", CHECKER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


crs = _load_checker()
arm = getattr(crs, "_a_proposal_binds_is_a_whole_number_it_read" + "_unbound")


def _write(root: Path, run: str, doc: object) -> Path:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(json.dumps(doc), encoding="utf-8")
    return root


def test_the_real_tree_is_silent() -> None:
    assert arm(ROOT) == []


def test_a_tree_without_gate_directories_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_count_of_zero_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "111111", {"proposals": [{"id": "111111-p1", "binds": 0}]})
    assert arm(tmp_path) == []


def test_a_positive_count_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "111111", [{"id": "111111-p1", "binds": 1378}])
    assert arm(tmp_path) == []


def test_a_negative_count_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "222222", {"proposals": [{"id": "222222-p1", "binds": -3}]})
    found = arm(tmp_path)
    assert len(found) == 1
    assert "gates/222222/proposals.json" in found[0]


def test_a_string_count_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "333333", {"proposals": [{"id": "333333-p1", "binds": "1378"}]})
    assert len(arm(tmp_path)) == 1


def test_a_fraction_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "444444", [{"id": "444444-p1", "binds": 1.5}])
    assert len(arm(tmp_path)) == 1


def test_a_boolean_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "555555", {"proposals": [{"id": "555555-p1", "binds": True}]})
    assert len(arm(tmp_path)) == 1


def test_a_null_count_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "666666", {"proposals": [{"id": "666666-p1", "binds": None}]})
    assert len(arm(tmp_path)) == 1


def test_a_proposal_without_binds_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "777777", {"proposals": [{"id": "777777-p1", "title": "a rule"}]})
    assert arm(tmp_path) == []


def test_the_finding_quotes_the_value_it_read(tmp_path: Path) -> None:
    _write(tmp_path, "888888", [{"id": "888888-p1", "binds": -1}])
    assert "-1" in arm(tmp_path)[0]


def test_the_finding_names_the_proposal(tmp_path: Path) -> None:
    _write(tmp_path, "121212", [{"id": "121212-p7", "binds": "many"}])
    assert "121212-p7" in arm(tmp_path)[0]


def test_an_entry_without_an_id_is_labelled_by_its_place(tmp_path: Path) -> None:
    _write(tmp_path, "131313", [{"binds": -2}])
    assert "#1" in arm(tmp_path)[0]


def test_two_bad_proposals_are_both_reported(tmp_path: Path) -> None:
    _write(tmp_path, "141414", [{"id": "a", "binds": -1}, {"id": "b", "binds": "x"}])
    assert len(arm(tmp_path)) == 2


def test_a_good_proposal_beside_a_bad_one_is_not_reported(tmp_path: Path) -> None:
    _write(tmp_path, "151515", [{"id": "a", "binds": 10}, {"id": "b", "binds": -1}])
    found = arm(tmp_path)
    assert len(found) == 1
    assert '"b"' in found[0] or "b prices" in found[0]


def test_a_scalar_proposal_entry_is_skipped(tmp_path: Path) -> None:
    _write(tmp_path, "161616", ["161616-lane1-name"])
    assert arm(tmp_path) == []


def test_an_unreadable_file_is_not_reported(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "171717"
    gate.mkdir(parents=True)
    (gate / "proposals.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_findings_are_ordered_by_run(tmp_path: Path) -> None:
    _write(tmp_path, "191919", [{"id": "b", "binds": -1}])
    _write(tmp_path, "181818", [{"id": "a", "binds": -1}])
    found = arm(tmp_path)
    assert "gates/181818/" in found[0]
    assert "gates/191919/" in found[1]

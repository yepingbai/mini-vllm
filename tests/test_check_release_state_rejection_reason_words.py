"""Tests for the arm that reads the reasons filed with rejected proposals.

``gates/<run>/proposals_decision.json`` records every proposal the round did not
approve with an ``id`` and a ``reason``.  The arm under test reads one relation:
a rejection that states ``reason`` states a reason with words in it.  It does not
judge membership, order, uniqueness or the approved side.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parent.parent
CHECKER = ROOT / "scripts" / "check_release_state.py"


def _load_checker() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_release_state_rejection_reason", CHECKER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


crs = _load_checker()
arm = getattr(crs, "_a_rejected_proposal_files_a_reason_in_words" + "_unbound")


def _write(root: Path, run: str, doc: object) -> Path:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals_decision.json").write_text(json.dumps(doc), encoding="utf-8")
    return root


def test_the_real_tree_is_silent() -> None:
    assert arm(ROOT) == []


def test_a_tree_with_no_gate_directories_is_not_a_finding(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_decision_without_rejections_is_not_a_finding(tmp_path: Path) -> None:
    _write(tmp_path, "100000", {"rejected": []})
    assert arm(tmp_path) == []


def test_a_reason_with_words_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "100000", {"rejected": [{"id": "100000-p2", "reason": "already read"}]})
    assert arm(tmp_path) == []


def test_an_empty_reason_is_a_finding(tmp_path: Path) -> None:
    _write(tmp_path, "100000", {"rejected": [{"id": "100000-p2", "reason": ""}]})
    findings = arm(tmp_path)
    assert len(findings) == 1
    assert "100000-p2" in findings[0]


def test_a_whitespace_only_reason_is_a_finding(tmp_path: Path) -> None:
    _write(tmp_path, "100000", {"rejected": [{"id": "100000-p3", "reason": "   \n\t "}]})
    assert len(arm(tmp_path)) == 1


def test_the_finding_names_the_gate_directory(tmp_path: Path) -> None:
    _write(tmp_path, "100000", {"rejected": [{"id": "100000-p2", "reason": ""}]})
    assert "gates/100000/" in arm(tmp_path)[0]


def test_a_rejection_without_a_reason_is_not_judged(tmp_path: Path) -> None:
    _write(tmp_path, "100000", {"rejected": [{"id": "100000-p2"}]})
    assert arm(tmp_path) == []


def test_a_rejection_with_a_non_string_reason_is_not_judged(tmp_path: Path) -> None:
    _write(tmp_path, "100000", {"rejected": [{"id": "100000-p2", "reason": 3}]})
    assert arm(tmp_path) == []


def test_an_unreadable_decision_file_is_skipped(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "100000"
    gate.mkdir(parents=True)
    (gate / "proposals_decision.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_decision_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    _write(tmp_path, "100000", [1, 2, 3])
    assert arm(tmp_path) == []


def test_a_rejected_field_that_is_not_a_list_is_skipped(tmp_path: Path) -> None:
    _write(tmp_path, "100000", {"rejected": "nope"})
    assert arm(tmp_path) == []


def test_a_rejection_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    _write(tmp_path, "100000", {"rejected": ["nope"]})
    assert arm(tmp_path) == []


def test_only_the_empty_reason_is_reported(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "100000",
        {
            "rejected": [
                {"id": "100000-p2", "reason": "already read"},
                {"id": "100000-p3", "reason": ""},
            ]
        },
    )
    findings = arm(tmp_path)
    assert len(findings) == 1
    assert "100000-p3" in findings[0]


def test_two_empty_reasons_give_two_findings(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "100000",
        {"rejected": [{"id": "100000-p2", "reason": ""}, {"id": "100000-p3", "reason": ""}]},
    )
    assert len(arm(tmp_path)) == 2


def test_every_gate_directory_is_read(tmp_path: Path) -> None:
    _write(tmp_path, "100000", {"rejected": [{"id": "100000-p2", "reason": ""}]})
    _write(tmp_path, "100001", {"rejected": [{"id": "100001-p3", "reason": ""}]})
    findings = arm(tmp_path)
    assert len(findings) == 2
    assert any("gates/100000/" in f for f in findings)
    assert any("gates/100001/" in f for f in findings)


def test_a_rejection_with_a_missing_id_is_still_reported(tmp_path: Path) -> None:
    _write(tmp_path, "100000", {"rejected": [{"reason": ""}]})
    findings = arm(tmp_path)
    assert len(findings) == 1
    assert "?" in findings[0]


def test_the_finding_does_not_claim_the_proposal_was_approved(tmp_path: Path) -> None:
    _write(tmp_path, "100000", {"rejected": [{"id": "100000-p2", "reason": ""}]})
    assert "approved" not in arm(tmp_path)[0].lower()

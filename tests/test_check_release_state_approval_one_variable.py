"""The approval block must repeat the round's one-variable claim.

A receipt states the discipline twice: ``one_variable`` at the top is the
round's own claim, and ``approval.one_variable`` is that claim as the TL signed
it.  Arms that read the discipline read one of the two, so a stanza edited on
one side only still reads as a disciplined round.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_release_state"] = module
    spec.loader.exec_module(module)
    return module


checker = _load_checker()
ARM = checker._approval_repeats_the_one_variable_claim_unbound


def _tree(tmp_path: Path, receipts: dict) -> Path:
    """Write ``{dirname: {filename: payload}}`` under a fake gates directory."""
    gates = tmp_path / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    for dirname, files in receipts.items():
        target = gates / dirname
        target.mkdir()
        for filename, payload in files.items():
            text = payload if isinstance(payload, str) else json.dumps(payload)
            (target / filename).write_text(text, encoding="utf-8")
    return tmp_path


def _receipt(**overrides) -> dict:
    doc = {"one_variable": True, "approval": {"one_variable": True, "approved_by": "tl"}}
    doc.update(overrides)
    return doc


def test_true_claim_signed_true_is_green(tmp_path):
    root = _tree(tmp_path, {"000001": {"no_gate.json": _receipt()}})
    assert ARM(root) == []


def test_false_claim_signed_false_is_green(tmp_path):
    doc = _receipt(one_variable=False, approval={"one_variable": False, "approved_by": "tl"})
    root = _tree(tmp_path, {"000002": {"no_gate.json": doc}})
    assert ARM(root) == []


def test_claim_not_signed_is_reported(tmp_path):
    doc = _receipt(approval={"one_variable": False, "approved_by": "tl"})
    root = _tree(tmp_path, {"000003": {"no_gate.json": doc}})
    bad = ARM(root)
    assert len(bad) == 1
    assert "one_variable=True" in bad[0]
    assert "one_variable=False" in bad[0]


def test_signed_claim_not_stated_is_reported(tmp_path):
    doc = _receipt(one_variable=False, approval={"one_variable": True, "approved_by": "tl"})
    root = _tree(tmp_path, {"000004": {"no_gate.json": doc}})
    bad = ARM(root)
    assert len(bad) == 1
    assert "gates/000004/no_gate.json" in bad[0]


def test_gate_json_is_read_too(tmp_path):
    doc = _receipt(approval={"one_variable": False, "approved_by": "tl"})
    root = _tree(tmp_path, {"000005": {"gate.json": doc}})
    bad = ARM(root)
    assert len(bad) == 1
    assert "gates/000005/gate.json" in bad[0]


def test_missing_approval_is_not_judged(tmp_path):
    root = _tree(tmp_path, {"000006": {"no_gate.json": {"one_variable": True}}})
    assert ARM(root) == []


def test_approval_that_is_not_an_object_is_not_judged(tmp_path):
    root = _tree(tmp_path, {"000007": {"no_gate.json": {"one_variable": True, "approval": "tl"}}})
    assert ARM(root) == []


def test_absent_stated_claim_is_not_judged(tmp_path):
    doc = {"approval": {"one_variable": False, "approved_by": "tl"}}
    root = _tree(tmp_path, {"000008": {"no_gate.json": doc}})
    assert ARM(root) == []


def test_absent_signed_claim_is_not_judged(tmp_path):
    root = _tree(tmp_path, {"000009": {"no_gate.json": {"one_variable": True, "approval": {"approved_by": "tl"}}}})
    assert ARM(root) == []


def test_only_booleans_are_judged(tmp_path):
    doc = {"one_variable": "true", "approval": {"one_variable": True, "approved_by": "tl"}}
    root = _tree(tmp_path, {"000010": {"no_gate.json": doc}})
    assert ARM(root) == []


def test_unreadable_or_non_object_records_are_skipped(tmp_path):
    root = _tree(
        tmp_path,
        {
            "000011": {"no_gate.json": [{"one_variable": True}]},
            "000012": {"no_gate.json": "{not json"},
        },
    )
    assert ARM(root) == []


def test_missing_gates_directory_is_green(tmp_path):
    assert ARM(tmp_path) == []


def test_the_real_archive_still_passes():
    assert ARM(ROOT) == []

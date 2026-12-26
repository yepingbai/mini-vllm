"""A receipt's approval cannot be signed before the proposals it signs.

``proposals.json`` files the round's proposals at ``filed_at``; the receipt's
``approval.at`` is the TL's signature.  Arms that read the stamp read only the
stamp, so a signature copied in from an earlier round still reads as signed.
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
ARM = checker._approval_follows_the_proposals_it_signed_unbound

EARLY = "2026-12-24T20:00:00+08:00"
LATE = "2026-12-24T20:26:08+08:00"


def _tree(tmp_path: Path, receipts: dict) -> Path:
    gates = tmp_path / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    for dirname, files in receipts.items():
        target = gates / dirname
        target.mkdir()
        for filename, payload in files.items():
            text = payload if isinstance(payload, str) else json.dumps(payload)
            (target / filename).write_text(text, encoding="utf-8")
    return tmp_path


def _round(**overrides) -> dict:
    files = {
        "proposals.json": {"filed_at": EARLY, "proposals": []},
        "no_gate.json": {"approval": {"at": LATE, "approved_by": "tl"}},
    }
    files.update(overrides)
    return files


def test_approval_after_filing_is_green(tmp_path):
    root = _tree(tmp_path, {"000001": _round()})
    assert ARM(root) == []


def test_simultaneous_clocks_are_green(tmp_path):
    root = _tree(tmp_path, {"000002": _round(**{"no_gate.json": {"approval": {"at": EARLY}}})})
    assert ARM(root) == []


def test_approval_before_filing_is_reported(tmp_path):
    root = _tree(
        tmp_path,
        {
            "000003": {
                "proposals.json": {"filed_at": LATE},
                "no_gate.json": {"approval": {"at": EARLY}},
            }
        },
    )
    bad = ARM(root)
    assert len(bad) == 1
    assert "gates/000003/no_gate.json" in bad[0]
    assert "before the proposals it signs" in bad[0]


def test_gate_json_is_read_too(tmp_path):
    root = _tree(
        tmp_path,
        {
            "000004": {
                "proposals.json": {"filed_at": LATE},
                "gate.json": {"approval": {"at": EARLY}},
            }
        },
    )
    bad = ARM(root)
    assert len(bad) == 1
    assert "gates/000004/gate.json" in bad[0]


def test_missing_proposals_file_is_not_judged(tmp_path):
    root = _tree(tmp_path, {"000005": {"no_gate.json": {"approval": {"at": EARLY}}}})
    assert ARM(root) == []


def test_absent_approval_or_absent_at_is_not_judged(tmp_path):
    root = _tree(
        tmp_path,
        {
            "000006": _round(**{"no_gate.json": {"decision": "rejected"}}),
            "000007": _round(**{"no_gate.json": {"approval": {"approved_by": "tl"}}}),
        },
    )
    assert ARM(root) == []


def test_filing_without_filed_at_is_not_judged(tmp_path):
    root = _tree(tmp_path, {"000008": _round(**{"proposals.json": {"proposals": []}})})
    assert ARM(root) == []


def test_unparseable_clock_is_not_judged(tmp_path):
    root = _tree(tmp_path, {"000009": _round(**{"no_gate.json": {"approval": {"at": "yesterday"}}})})
    assert ARM(root) == []


def test_clock_without_offset_is_not_judged(tmp_path):
    root = _tree(tmp_path, {"000010": _round(**{"no_gate.json": {"approval": {"at": "2026-12-24T20:26:08"}}})})
    assert ARM(root) == []


def test_non_object_receipt_is_skipped(tmp_path):
    root = _tree(tmp_path, {"000011": _round(**{"no_gate.json": [{"approval": {"at": LATE}}]})})
    assert ARM(root) == []


def test_unreadable_record_is_skipped(tmp_path):
    root = _tree(tmp_path, {"000012": _round(**{"proposals.json": "{not json"})})
    assert ARM(root) == []


def test_missing_gates_directory_is_green(tmp_path):
    assert ARM(tmp_path) == []


def test_the_real_archive_still_passes():
    assert ARM(ROOT) == []

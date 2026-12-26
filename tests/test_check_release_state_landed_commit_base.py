"""A decision's landed commit must descend from the base the round claims.

``proposals_decision.json`` records ``base_sha`` (where the round began) and
``approved.landed.commit`` (what it built).  A landed sha taken from another
line of history still reads as a construction on that base, so the round names
a parentage it does not have.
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
ARM = checker._landed_commit_builds_on_the_base_the_round_claims_unbound

BASE = "b" * 40
LANDED = "a" * 40
OTHER = "c" * 40


def _fake_git(known: dict, ancestors: set):
    """Stand in for ``git`` in the checker: resolve commits and test ancestry."""

    def fake(root, *args):
        if args[:3] == ("rev-parse", "--verify", "--quiet"):
            ref = args[3]
            sha = ref.replace("^{commit}", "")
            if sha in known:
                return 0, known[sha] + "\n"
            return 1, ""
        if args[:2] == ("merge-base", "--is-ancestor"):
            return (0, "") if (args[2], args[3]) in ancestors else (1, "")
        return 1, ""

    return fake


def _tree(tmp_path: Path, decisions: dict) -> Path:
    gates = tmp_path / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    for dirname, payload in decisions.items():
        target = gates / dirname
        target.mkdir()
        text = payload if isinstance(payload, str) else json.dumps(payload)
        (target / "proposals_decision.json").write_text(text, encoding="utf-8")
    return tmp_path


def _decision(commit: str = LANDED, base: str = BASE) -> dict:
    return {
        "base_sha": base,
        "approved": {"id": "000001-p1", "landed": {"commit": commit, "files": []}},
    }


def _known(monkeypatch, known=None, ancestors=None):
    monkeypatch.setattr(
        checker,
        "git",
        _fake_git(
            known or {BASE: BASE, LANDED: LANDED, OTHER: OTHER},
            ancestors if ancestors is not None else {(BASE, LANDED)},
        ),
    )


def test_landed_commit_descending_from_base_is_green(tmp_path, monkeypatch):
    _known(monkeypatch)
    root = _tree(tmp_path, {"000001": _decision()})
    assert ARM(root) == []


def test_landed_commit_equal_to_base_is_green(tmp_path, monkeypatch):
    _known(monkeypatch, ancestors={(BASE, BASE)})
    root = _tree(tmp_path, {"000002": _decision(commit=BASE)})
    assert ARM(root) == []


def test_landed_commit_from_another_line_is_reported(tmp_path, monkeypatch):
    _known(monkeypatch, ancestors=set())
    root = _tree(tmp_path, {"000003": _decision(commit=OTHER)})
    bad = ARM(root)
    assert len(bad) == 1
    assert "gates/000003/proposals_decision.json" in bad[0]
    assert "does not descend from" in bad[0]


def test_unresolvable_landed_commit_is_not_judged(tmp_path, monkeypatch):
    _known(monkeypatch, known={BASE: BASE})
    root = _tree(tmp_path, {"000004": _decision(commit=OTHER)})
    assert ARM(root) == []


def test_unresolvable_base_is_not_judged(tmp_path, monkeypatch):
    _known(monkeypatch, known={LANDED: LANDED})
    root = _tree(tmp_path, {"000005": _decision()})
    assert ARM(root) == []


def test_decision_without_approved_block_is_not_judged(tmp_path, monkeypatch):
    _known(monkeypatch)
    root = _tree(tmp_path, {"000006": {"base_sha": BASE}})
    assert ARM(root) == []


def test_approved_without_landed_record_is_not_judged(tmp_path, monkeypatch):
    _known(monkeypatch)
    root = _tree(tmp_path, {"000007": {"base_sha": BASE, "approved": {"id": "000007-p1"}}})
    assert ARM(root) == []


def test_landed_record_without_commit_is_not_judged(tmp_path, monkeypatch):
    _known(monkeypatch)
    root = _tree(tmp_path, {"000008": {"base_sha": BASE, "approved": {"landed": {"files": []}}}})
    assert ARM(root) == []


def test_decision_without_base_sha_is_not_judged(tmp_path, monkeypatch):
    _known(monkeypatch)
    root = _tree(tmp_path, {"000009": {"approved": {"landed": {"commit": OTHER}}}})
    assert ARM(root) == []


def test_only_the_round_that_missed_its_base_is_reported(tmp_path, monkeypatch):
    _known(monkeypatch, ancestors={(BASE, LANDED), (BASE, BASE)})
    root = _tree(
        tmp_path,
        {
            "000010": _decision(),
            "000011": _decision(commit=OTHER),
            "000012": _decision(commit=BASE),
        },
    )
    bad = ARM(root)
    assert len(bad) == 1
    assert "gates/000011/" in bad[0]


def test_unreadable_or_non_object_decision_is_skipped(tmp_path, monkeypatch):
    _known(monkeypatch, ancestors=set())
    root = _tree(
        tmp_path,
        {"000013": "{not json", "000014": [_decision()]},
    )
    assert ARM(root) == []


def test_missing_gates_directory_is_green(tmp_path, monkeypatch):
    _known(monkeypatch)
    assert ARM(tmp_path) == []


def test_the_real_archive_still_passes():
    assert ARM(ROOT) == []

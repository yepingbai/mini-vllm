"""The artifact's verdict and the row's verdict for the same run were never compared.

``gates/<run>/no_gate.json`` (and ``gate.json``) carries ``decision``; the ledger
row carries another.  Every artifact arm read the receipt half of the file and
every ledger arm read the row, so the two verdicts were never put side by side.
They use different vocabularies -- gate outcome vs cycle outcome -- and overlap
only where a disagreement would be self-contradiction: ``passed`` beside a row
that is not accepted, ``rejected`` beside an accepted row.  The rest of the
cross-tab (33 ``rejected`` beside ``timeout``, 3 beside ``inconclusive``, 16 with
a prose suffix) is a vocabulary difference and is pinned as such.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _case(root, run, *, artifact_decision, row_decision=None, gate="no_gate.json"):
    gate_dir = Path(root) / "benchmarks" / "results" / "gates" / run
    gate_dir.mkdir(parents=True, exist_ok=True)
    body = {"decision": artifact_decision} if artifact_decision is not _MISSING else {}
    (gate_dir / gate).write_text(json.dumps(body))
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{run}.json").write_text(json.dumps({"run_id": run, "decision": row_decision}))


_MISSING = object()


def _check(root):
    entries = {}
    for path in sorted((Path(root) / "benchmarks" / "ledger").glob("*.json")):
        entries[path.stem] = json.loads(path.read_text())
    return crs._artifact_verdict_unbound(root, entries)


def test_rejected_beside_rejected_is_green(tmp_path):
    _case(tmp_path, "120000", artifact_decision="rejected", row_decision="rejected")
    assert _check(tmp_path) == []


def test_passed_beside_accepted_is_green(tmp_path):
    _case(tmp_path, "120001", artifact_decision="passed", row_decision="accepted")
    assert _check(tmp_path) == []


def test_passed_beside_rejected_is_red(tmp_path):
    _case(tmp_path, "120002", artifact_decision="passed", row_decision="rejected")
    problems = _check(tmp_path)
    assert len(problems) == 1 and "says passed" in problems[0]


def test_rejected_beside_accepted_is_red(tmp_path):
    _case(tmp_path, "120003", artifact_decision="rejected", row_decision="accepted")
    problems = _check(tmp_path)
    assert len(problems) == 1 and "says rejected" in problems[0]


def test_rejected_beside_timeout_is_the_vocabulary_difference(tmp_path):
    _case(tmp_path, "120004", artifact_decision="rejected", row_decision="timeout")
    assert _check(tmp_path) == []


def test_rejected_beside_inconclusive_is_the_vocabulary_difference(tmp_path):
    _case(tmp_path, "120005", artifact_decision="rejected", row_decision="inconclusive")
    assert _check(tmp_path) == []


def test_a_prose_suffix_is_read_by_its_head_word(tmp_path):
    _case(tmp_path, "120006",
          artifact_decision="rejected (gate-inert tooling landing, no gate burned)",
          row_decision="rejected")
    assert _check(tmp_path) == []
    _case(tmp_path, "120007",
          artifact_decision="rejected (gate-inert tooling landing, no gate burned)",
          row_decision="accepted")
    problems = _check(tmp_path)
    assert len(problems) == 1 and "says rejected" in problems[0]


def test_an_unreadable_verdict_is_red(tmp_path):
    _case(tmp_path, "120008", artifact_decision="maybe", row_decision="rejected")
    problems = _check(tmp_path)
    assert len(problems) == 1 and "neither passed nor rejected" in problems[0]


def test_a_missing_verdict_is_not_judged(tmp_path):
    _case(tmp_path, "120009", artifact_decision=_MISSING, row_decision="rejected")
    assert _check(tmp_path) == []


def test_an_artifact_with_no_row_is_not_judged(tmp_path):
    gate_dir = Path(tmp_path) / "benchmarks" / "results" / "gates" / "120010"
    gate_dir.mkdir(parents=True)
    (gate_dir / "no_gate.json").write_text(json.dumps({"decision": "passed"}))
    assert _check(tmp_path) == []


def test_gate_json_is_read_as_well_as_no_gate_json(tmp_path):
    _case(tmp_path, "120011", artifact_decision="passed", row_decision="rejected",
          gate="gate.json")
    problems = _check(tmp_path)
    assert len(problems) == 1 and "120011" in problems[0]


def test_the_real_archive_does_not_contradict_itself():
    entries = {}
    for path in sorted((ROOT / "benchmarks" / "ledger").glob("*.json")):
        entries[path.stem] = json.loads(path.read_text())
    assert crs._artifact_verdict_unbound(ROOT, entries) == []


def test_the_reader_actually_compared_the_two_vocabularies():
    """A reader that skipped every artifact would pass the test above."""
    gates = ROOT / "benchmarks" / "results" / "gates"
    passed, rejected, prose = 0, 0, 0
    for path in sorted(list(gates.glob("*/no_gate.json")) + list(gates.glob("*/gate.json"))):
        verdict = json.loads(path.read_text()).get("decision")
        if not isinstance(verdict, str):
            continue
        head = verdict.strip().split(" ")[0].strip("(),;:")
        if head == "passed":
            passed += 1
        elif head == "rejected":
            rejected += 1
            prose += 1 if " " in verdict.strip() else 0
    assert passed == 2 and rejected > 1200 and prose == 16

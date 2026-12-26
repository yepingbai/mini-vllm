"""Tests for the verdict-echo reader in ``check_release_state``.

The arm judged here is ``_artifact_verdict_repeats_its_decision_unbound``: the
``verdict`` word a round quotes must be the ``decision`` word it files.
"""

import json
import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_checker():
    spec = spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = module_from_spec(spec)
    sys.modules["check_release_state"] = module
    spec.loader.exec_module(module)
    return module


checker = _load_checker()


def _round(root, name="123456", filename="no_gate.json", payload=None, text=None):
    directory = Path(root) / "benchmarks" / "results" / "gates" / name
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / filename
    if text is not None:
        target.write_text(text, encoding="utf-8")
    else:
        target.write_text(json.dumps(payload if payload is not None else {}), encoding="utf-8")
    return directory


def test_repeated_verdict_passes(tmp_path):
    _round(tmp_path, payload={"decision": "rejected", "verdict": "rejected"})
    assert checker._artifact_verdict_repeats_its_decision_unbound(tmp_path) == []


def test_accepted_echo_passes(tmp_path):
    _round(tmp_path, payload={"decision": "accepted", "verdict": "accepted"})
    assert checker._artifact_verdict_repeats_its_decision_unbound(tmp_path) == []


def test_surrounding_whitespace_is_trimmed(tmp_path):
    _round(tmp_path, payload={"decision": " rejected ", "verdict": "rejected"})
    assert checker._artifact_verdict_repeats_its_decision_unbound(tmp_path) == []


def test_differing_verdict_is_reported(tmp_path):
    _round(tmp_path, name="140000", payload={"decision": "rejected", "verdict": "accepted"})
    assert checker._artifact_verdict_repeats_its_decision_unbound(tmp_path) == [
        "gates/140000/no_gate.json files decision 'rejected' but quotes verdict "
        "'accepted': the two words describe one round"
    ]


def test_reported_message_names_the_artifact(tmp_path):
    _round(tmp_path, name="141500", payload={"decision": "accepted", "verdict": "rejected"})
    bad = checker._artifact_verdict_repeats_its_decision_unbound(tmp_path)
    assert len(bad) == 1 and "gates/141500/no_gate.json" in bad[0]


def test_gate_artifact_is_read_too(tmp_path):
    _round(tmp_path, name="142500", filename="gate.json",
           payload={"decision": "accepted", "verdict": "rejected"})
    bad = checker._artifact_verdict_repeats_its_decision_unbound(tmp_path)
    assert len(bad) == 1 and "gates/142500/gate.json" in bad[0]


def test_missing_verdict_is_not_judged(tmp_path):
    _round(tmp_path, payload={"decision": "rejected"})
    assert checker._artifact_verdict_repeats_its_decision_unbound(tmp_path) == []


def test_missing_decision_is_not_judged(tmp_path):
    _round(tmp_path, payload={"verdict": "rejected"})
    assert checker._artifact_verdict_repeats_its_decision_unbound(tmp_path) == []


def test_non_string_decision_is_not_judged(tmp_path):
    _round(tmp_path, payload={"decision": None, "verdict": "rejected"})
    assert checker._artifact_verdict_repeats_its_decision_unbound(tmp_path) == []


def test_non_string_verdict_is_not_judged(tmp_path):
    _round(tmp_path, payload={"decision": "rejected", "verdict": True})
    assert checker._artifact_verdict_repeats_its_decision_unbound(tmp_path) == []


def test_other_filenames_are_not_judged(tmp_path):
    _round(tmp_path, name="143500", filename="notes.json",
           payload={"decision": "rejected", "verdict": "accepted"})
    assert checker._artifact_verdict_repeats_its_decision_unbound(tmp_path) == []


def test_non_mapping_record_is_not_judged(tmp_path):
    _round(tmp_path, text="[1, 2]")
    assert checker._artifact_verdict_repeats_its_decision_unbound(tmp_path) == []


def test_the_real_archive_still_passes():
    assert checker._artifact_verdict_repeats_its_decision_unbound(ROOT) == []

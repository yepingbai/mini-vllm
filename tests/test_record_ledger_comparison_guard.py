"""Pin the last parse before a ledger row is written to one legible refusal.

``record_ledger.py`` copies ``--comparison`` verbatim into an append-only row,
and it used to read that file with a bare
``json.loads(Path(args.comparison).read_text())``: the one unguarded parse in
the writer.  Two shapes were reported as tracebacks that name nothing the
caller can act on:

* a truncated/corrupt comparison exited 1 with 16 stderr lines whose last line
  was ``json.decoder.JSONDecodeError: Unterminated string ...`` -- the path
  appeared **nowhere** in the output (measured on ``gates/041002/comparison.json``
  truncated to 120 bytes);
* a comparison whose top level was a JSON list exited 1 with
  ``AttributeError: 'list' object has no attribute 'get'`` raised in
  ``accuracy_identity_mismatches`` (:216), i.e. a type confusion three frames
  away from the read that allowed it.

``load_comparison`` refuses exactly those two shapes with a single line naming
the absolute path.  Everything else stays where it was: identity checks, the
G0-G6 gates, and the atomic write are unchanged, and a parseable object with
missing or wrong-typed fields is still judged field by field by the gates
(tested below so the guard cannot grow into a second, quieter rule set).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import record_ledger

ROOT = Path(__file__).resolve().parent.parent
RECORD = ROOT / "scripts" / "record_ledger.py"


def _refusal(path):
    """Call the guarded read and return the one-line refusal it raised."""
    with pytest.raises(SystemExit) as excinfo:
        record_ledger.load_comparison(path)
    message = str(excinfo.value)
    assert message.startswith("error: "), message
    assert "\n" not in message, f"refusal must be one line, got {message!r}"
    assert str(Path(path).resolve()) in message, message
    return message


def test_truncated_json_is_refused_with_the_path(tmp_path):
    broken = tmp_path / "trunc.json"
    broken.write_text('{"kind": "gate_comparison", "passed": tr', encoding="utf-8")
    message = _refusal(broken)
    assert "cannot read comparison" in message
    assert "Expecting value" in message or "JSONDecodeError" not in message


def test_empty_file_is_refused_with_the_path(tmp_path):
    empty = tmp_path / "empty.json"
    empty.write_text("", encoding="utf-8")
    assert "cannot read comparison" in _refusal(empty)


def test_top_level_list_is_refused_as_a_type(tmp_path):
    listed = tmp_path / "list.json"
    listed.write_text("[1, 2, 3]\n", encoding="utf-8")
    message = _refusal(listed)
    assert message.endswith("is list, not a JSON object"), message


@pytest.mark.parametrize(
    "payload,type_name",
    [("null\n", "NoneType"), ('"a string"\n', "str"), ("7\n", "int")],
)
def test_top_level_scalars_are_refused_as_a_type(tmp_path, payload, type_name):
    scalar = tmp_path / f"{type_name}.json"
    scalar.write_text(payload, encoding="utf-8")
    assert _refusal(scalar).endswith(f"is {type_name}, not a JSON object")


def test_missing_file_names_the_path(tmp_path):
    missing = tmp_path / "absent.json"
    message = _refusal(missing)
    assert "cannot read comparison" in message
    assert "No such file" in message or "Errno" in message


def test_directory_instead_of_file_is_refused(tmp_path):
    directory = tmp_path / "a_directory.json"
    directory.mkdir()
    assert "cannot read comparison" in _refusal(directory)


def test_invalid_utf8_is_refused(tmp_path):
    binary = tmp_path / "binary.json"
    binary.write_bytes(b"\xff\xfe\x00{\x00}\x00")
    assert "cannot read comparison" in _refusal(binary)


def test_a_valid_object_round_trips_unchanged(tmp_path):
    good = tmp_path / "comparison.json"
    payload = {"kind": "gate_comparison", "passed": False, "nested": {"a": [1, 2]}}
    good.write_text(json.dumps(payload), encoding="utf-8")
    assert record_ledger.load_comparison(good) == payload


def test_a_parseable_object_is_not_rejected_for_missing_fields(tmp_path):
    """The guard must not become a second, quieter set of field rules."""
    sparse = tmp_path / "sparse.json"
    sparse.write_text("{}\n", encoding="utf-8")
    assert record_ledger.load_comparison(sparse) == {}


def test_cli_reports_the_refusal_as_one_line(tmp_path):
    """End to end: the guard is wired into ``main``, not just importable."""
    broken = tmp_path / "trunc.json"
    broken.write_text('{"kind": "gate_comparison"', encoding="utf-8")
    result = subprocess.run(
        [
            sys.executable,
            str(RECORD),
            "--comparison",
            str(broken),
            "--run-id",
            "020039",
            "--branch",
            "bench-dev-improved-020039-agent1",
            "--decision",
            "rejected",
            "--reason",
            "guard",
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1, result.stderr
    lines = result.stderr.strip().splitlines()
    assert len(lines) == 1, result.stderr
    assert lines[0].startswith("error: cannot read comparison ")
    assert str(broken.resolve()) in lines[0]
    assert result.stdout == ""


# --------------------------------------------------------------------------- #
# The writer half of the row-shape rule (CYCLE_RUNBOOK 7.539-7.540)
#
# The report readers type-test a hand-authorable field before dereferencing it.
# The recorder had one place that did not: ``accuracy = comparison.get("accuracy")
# or {}`` survived a truthy non-mapping (``"12/12 exact"``, a list, a number) and
# then died on ``accuracy.get("passed")`` with a 16-line AttributeError naming
# neither ``--comparison`` nor ``accuracy``.  ``accuracy_gate`` (:337) and
# ``accuracy_identity_mismatches`` (:224) already read the field the guarded way,
# so the row literal was the one site disagreeing with them.
#
# Same claim as the reader rule, same trigger (a hand-editable comparison), same
# idiom, no verdict or number changed for a well-formed payload.  Measured:
# three real archived comparisons produce byte-identical rows before and after.
# --------------------------------------------------------------------------- #

_TRUTHY_NON_MAPPING = ["12/12 exact", ["12/12 exact"], 12, True]


def _record_cli(tmp_path, payload):
    """Run the real CLI against ``payload`` and return (result, row-or-None)."""
    comparison = tmp_path / "comparison.json"
    comparison.write_text(json.dumps(payload), encoding="utf-8")
    out_dir = tmp_path / "ledger"
    out_dir.mkdir(exist_ok=True)
    result = subprocess.run(
        [
            sys.executable,
            str(RECORD),
            "--comparison", str(comparison),
            "--out-dir", str(out_dir),
            "--run-id", "999001",
            "--branch", "bench-dev-improved-999001-agent1",
            "--decision", "rejected",
            "--reason", "shape",
        ],
        cwd=str(ROOT), capture_output=True, text=True,
    )
    row_path = out_dir / "999001.json"
    row = json.loads(row_path.read_text(encoding="utf-8")) if row_path.exists() else None
    return result, row


@pytest.mark.parametrize("bad", _TRUTHY_NON_MAPPING)
def test_a_truthy_non_mapping_accuracy_does_not_kill_the_recorder(tmp_path, bad):
    """The row must still be written, with no accuracy verdict claimed.

    ``accuracy_gate`` already refuses a non-mapping (``:337``), so the recorder's
    only correct reading is "no verdict": the row keeps the fact that something
    was recorded and says nothing it cannot back.
    """
    result, row = _record_cli(
        tmp_path, {"kind": "gate_comparison", "passed": True, "accuracy": bad}
    )

    assert result.returncode == 0, result.stderr[-800:]
    assert "Traceback" not in result.stderr
    assert row is not None, "the recorder wrote no row"
    assert row["accuracy"] == dict.fromkeys(
        ["passed", "exact", "total", "token_agreement", "mode", "git_commit",
         "model_sha256", "golden_sha256", "invalid_token_ids"], None
    ), f"accuracy={bad!r} was recorded as a verdict: {row['accuracy']}"
    assert row["gates"]["G2_accuracy"] is False


def test_a_falsy_accuracy_still_writes_a_null_block(tmp_path):
    """The shapes ``or {}`` already covered must keep working (no regression)."""
    result, row = _record_cli(
        tmp_path, {"kind": "gate_comparison", "passed": True, "accuracy": None}
    )
    assert result.returncode == 0, result.stderr[-800:]
    assert row["accuracy"]["passed"] is None
    assert row["gates"]["G2_accuracy"] is False


def test_a_mapping_accuracy_is_recorded_unchanged(tmp_path):
    """The real shape must be untouched -- the guard is a type test, not a drop."""
    accuracy = {"passed": True, "exact": 12, "total": 12, "mode": "exact",
                "git_commit": "a" * 40, "model_sha256": "b" * 64,
                "golden_sha256": "c" * 64, "token_agreement": 1.0,
                "invalid_token_ids": []}
    result, row = _record_cli(
        tmp_path, {"kind": "gate_comparison", "passed": True, "accuracy": accuracy}
    )
    assert result.returncode == 0, result.stderr[-800:]
    assert row["accuracy"] == accuracy
    assert row["gates"]["G2_accuracy"] is True


# --------------------------------------------------------------------------- #
# ``failure_reasons`` is a list[str] written only by ``run_gate.decide``
#
# A hand edit that drops the brackets -- ``"accuracy_failed"`` instead of
# ``["accuracy_failed"]`` -- used to be read as a sequence of *characters*: both
# gate readers matched every letter and therefore saw no reason at all, so a
# payload that a one-element list correctly fails certified **green**.  Measured
# on the pristine tree: ``["accuracy_failed"]`` -> G2 False, ``"accuracy_failed"``
# -> G2 **True**; the same flip is reachable for G4 through
# ``rounds_incomplete:``/CV sentinels.
#
# The rule is the house one, with the direction this field forces: a shape that
# is not the shape it is written in carries nothing, and because this field is a
# gate's only failure witness, "nothing" must mean *cannot certify* -- so the
# readers fail closed on an unreadable reasons field instead of reading it as an
# empty one.  ``None``/absent stays ``[]``: 17 archived rows have no reasons at
# all and must keep working.
# --------------------------------------------------------------------------- #

_PASSING_ACCURACY = {
    "passed": True, "exact": 12, "total": 12, "mode": "exact",
    "token_agreement": 1.0, "invalid_token_ids": [],
    "git_commit": "a" * 40, "model_sha256": "b" * 64, "golden_sha256": "c" * 64,
}


def _clean_gate_comparison(**overrides):
    payload = {"kind": "gate_comparison", "passed": True,
               "accuracy": dict(_PASSING_ACCURACY),
               "metrics": {"decode_b8": {
                   "baseline": {"primary_tok_s_cv": 0.01, "ttft_cv": 0.01},
                   "candidate": {"primary_tok_s_cv": 0.01, "ttft_cv": 0.01}}}}
    payload.update(overrides)
    return payload


def test_a_clean_comparison_passes_both_readers():
    """The baseline the two flips below are measured against."""
    payload = _clean_gate_comparison()
    assert record_ledger.reproducibility(payload) is True
    assert record_ledger.accuracy_gate(payload) is True


@pytest.mark.parametrize("shape", ["accuracy_failed", ["accuracy_failed"]])
def test_g2_fails_for_both_the_list_and_the_bare_string(shape):
    """The bug this pins: the string form used to certify a failed accuracy."""
    payload = _clean_gate_comparison(failure_reasons=shape)
    assert record_ledger.accuracy_gate(payload) is False


@pytest.mark.parametrize("shape", ["rounds_incomplete: 2/4", ["rounds_incomplete: 2/4"]])
def test_g4_fails_for_both_the_list_and_the_bare_string(shape):
    payload = _clean_gate_comparison(failure_reasons=shape)
    assert record_ledger.reproducibility(payload) is False


@pytest.mark.parametrize("shape", [{}, {"accuracy_failed": 1}, 12, True])
def test_an_unreadable_reasons_field_carries_nothing_and_cannot_certify(shape):
    """``081148.json`` on disk really carries a dict: this shape occurs."""
    payload = _clean_gate_comparison(failure_reasons=shape)
    assert record_ledger.accuracy_gate(payload) is False
    assert record_ledger.reproducibility(payload) is False


@pytest.mark.parametrize("payload_shape", ["absent", "none", "empty"])
def test_a_row_with_no_reasons_still_passes(payload_shape):
    """17 archived rows carry no reasons at all -- they must not be retro-failed."""
    payload = _clean_gate_comparison()
    if payload_shape == "none":
        payload["failure_reasons"] = None
    elif payload_shape == "empty":
        payload["failure_reasons"] = []
    assert record_ledger.accuracy_gate(payload) is True
    assert record_ledger.reproducibility(payload) is True


def test_a_non_string_inside_the_list_is_skipped_as_before():
    """The element-wise ``isinstance`` skip is older than this guard and stays."""
    payload = _clean_gate_comparison(failure_reasons=[12, None])
    assert record_ledger.accuracy_gate(payload) is True
    assert record_ledger.reproducibility(payload) is True


# --------------------------------------------------------------------------- #
# The same rule at the writer: the row may not record a shape the readers
# cannot read back
#
# ``:929`` extended ``comparison["failure_reasons"]`` with ``list(x) + unbound``.
# Measured on 790ca485, with ``unbound`` non-empty (the only path that rewrites):
# a bare string became **sixteen** entries, fifteen of them single characters; a
# dict became its keys with the values silently lost; an int raised
# ``TypeError: 'int' object is not iterable`` from inside the concatenation.  With
# ``unbound`` empty nothing rewrote the field and ``:1025`` copied the raw value
# verbatim -- a row whose ``failure_reasons`` is the string ``"accuracy_failed"``.
# The row is append-only, so none of those can be repaired after the fact.
# --------------------------------------------------------------------------- #

_UNBOUND_CANDIDATE = {"sha": "d" * 40, "branch": "bench-dev-improved-999001-agent1"}


def _unbound_gate_comparison(**overrides):
    """A payload whose accuracy block names another run, so :929 fires."""
    payload = _clean_gate_comparison()
    payload["candidate"] = dict(_UNBOUND_CANDIDATE)
    payload.update(overrides)
    return payload


def test_the_healthy_list_is_extended_with_the_unbound_reason(tmp_path):
    """The behaviour :929 exists for must survive the guard."""
    payload = _unbound_gate_comparison(failure_reasons=["accuracy_failed"])
    assert record_ledger.accuracy_identity_mismatches(payload) == ["accuracy_unbound:git_commit"]
    result, row = _record_cli(tmp_path, payload)
    assert result.returncode == 0, result.stderr[-800:]
    assert row["failure_reasons"] == ["accuracy_failed", "accuracy_unbound:git_commit"]
    assert row["gates"]["G2_accuracy"] is False


@pytest.mark.parametrize("shape", ["accuracy_failed", {"accuracy_failed": 1}, 12, True])
def test_a_non_list_reasons_field_is_refused_with_one_legible_line(tmp_path, shape):
    """Refused, not shredded and not copied: the row could never be repaired."""
    result, row = _record_cli(tmp_path, _unbound_gate_comparison(failure_reasons=shape))
    assert result.returncode != 0
    assert "Traceback" not in result.stderr, result.stderr[-800:]
    assert "failure_reasons must be a list of strings" in result.stderr
    assert row is None, f"a row was written for {shape!r}: {row and row.get('failure_reasons')}"


def test_a_bare_string_with_no_unbound_is_refused_too(tmp_path):
    """Without the rewrite the raw value was copied verbatim at :1025."""
    result, row = _record_cli(tmp_path, _clean_gate_comparison(failure_reasons="accuracy_failed"))
    assert result.returncode != 0
    assert "failure_reasons must be a list of strings" in result.stderr
    assert row is None


def test_an_absent_reasons_field_records_an_empty_list(tmp_path):
    """17 archived rows carry no reasons; the writer must keep accepting them."""
    result, row = _record_cli(tmp_path, _clean_gate_comparison())
    assert result.returncode == 0, result.stderr[-800:]
    assert row["failure_reasons"] == []
    assert row["gates"]["G2_accuracy"] is True

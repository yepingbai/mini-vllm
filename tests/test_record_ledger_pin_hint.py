"""A G4=false row must hand the operator the exact ``MEASURED_UNSTABLE`` append.

``tests/test_gate_registry.py:265`` asserts ``unstable == list(MEASURED_UNSTABLE)``
over the registry's chronological rows, so the unpacked pin is *order-sensitive*
and a new member belongs at the END of the tuple.  The pin is edited after the
suite runs: ``prelease_publish.py`` rebuilds ``gate_registry.json``, so a cycle
that lands a ``structural_g4 is False`` row reds the *next* cycle's suite until
a human appends the id -- 191509, 225740 and 075232 each spent a cycle on that.

``scripts/record_ledger.py`` now prints the literal and its position when the
row it just wrote derives ``structural_g4 is False``, and ``--dry-run`` shows
the same hint without writing.  The pin stays a literal and the assert stays
order-sensitive: the tool only *describes* the edit a human still makes, so the
guard keeps its power.  These tests pin the description, not the pin.
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
RECORD = ROOT / "scripts" / "record_ledger.py"
PIN = ROOT / "tests" / "test_gate_registry.py"

from scripts import gate_registry as reg  # noqa: E402
from scripts import record_ledger as rl  # noqa: E402

#: A comparison that passes G2/G3 and the CV guards: ``reproducibility`` True.
CLEAN = {
    "kind": "gate_comparison",
    "passed": True,
    "perf_index": 1.02,
    "config": {"min_perf_index": 1.0, "max_cv": 0.08},
    "provenance": {"argv": ["run_gate.py"], "gate_script_sha256": "0" * 64},
    "rounds": 4,
    "model": "models/tiny.gguf",
    "model_sha256": "a" * 64,
    "candidate": {"sha": "b" * 40, "ref": "bench"},
    "baseline": {},
    "metrics": {
        "decode_b8": {
            "baseline": {"primary_tok_s_cv": 0.01, "ttft_cv": 0.02},
            "candidate": {"primary_tok_s_cv": 0.02, "ttft_cv": 0.03},
        }
    },
    "accuracy": {"passed": True, "exact": 12, "total": 12, "mode": "exact"},
    "failure_reasons": [],
    "duration_s": 1.5,
}

#: The live shape: 191509/225740/075232 were refused by a CV guard on a gate
#: that did emit ``metrics``, so the row is measured and G4 is false.
CV_REJECTED = {
    **CLEAN,
    "passed": False,
    "perf_index": 0.9952,
    "failure_reasons": [
        "decode_b8.baseline.ttft_cv=0.089>0.080",
        "decode_b1.candidate.ttft_cv=0.082>0.080",
    ],
}

#: ``kind == "gate_comparison"`` with no metrics: reproducibility is False but
#: the registry can only call this a contradiction, never measured_unstable.
NO_METRICS = {
    "kind": "gate_comparison",
    "passed": False,
    "failure_reasons": ["no metrics emitted"],
    "candidate": None,
    "accuracy": None,
}

NO_GATE = {
    "kind": "no_gate",
    "passed": False,
    "failure_reasons": ["tooling-only change; no timed path touched"],
    "candidate": None,
    "accuracy": None,
}


def _comparison(tmp_path: Path, payload: dict) -> Path:
    path = tmp_path / "comparison.json"
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def _argv(tmp_path: Path, run_id: str, payload: dict, extra=()) -> list[str]:
    return [
        str(RECORD),
        "--comparison", str(_comparison(tmp_path, payload)),
        "--out-dir", str(tmp_path / "ledger"),
        "--run-id", run_id,
        "--branch", "bench-dev",
        "--decision", "rejected",
        "--reason", "synthetic",
        *extra,
    ]


def _run(tmp_path: Path, run_id: str, payload: dict, extra=()) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, *_argv(tmp_path, run_id, payload, extra)],
        cwd=str(ROOT), capture_output=True, text=True,
    )


def _pin_lines(entry: dict, pin_path: Path = PIN) -> list[str]:
    return rl.pin_hint(entry, pin_path=pin_path)


# --------------------------------------------------------------------------- #
# The row that joins the pin: exact literal, exact position
# --------------------------------------------------------------------------- #


def test_a_cv_rejected_row_prints_the_exact_pin_literal(tmp_path):
    proc = _run(tmp_path, "999002", CV_REJECTED)
    assert proc.returncode == 0, proc.stderr
    lines = proc.stdout.splitlines()
    # The legacy line stays first, so an operator (or a parser) still sees the
    # write before the advice.
    assert lines[0] == f"wrote {tmp_path / 'ledger' / '999002.json'}"
    hint = "\n".join(lines[1:])
    assert '    "999002",' in hint          # the literal, indented as in the tuple
    assert "END of the MEASURED_UNSTABLE tuple" in hint
    assert "tests/test_gate_registry.py:" in hint


def test_the_cited_position_is_the_closing_paren_of_the_pin(tmp_path):
    entry = {
        "run_id": "999002",
        "kind": "gate_comparison",
        "metrics": CV_REJECTED["metrics"],
        "failure_reasons": CV_REJECTED["failure_reasons"],
    }
    hint = "\n".join(_pin_lines(entry))
    # The location is spelled with the absolute path; the prose may also cite a
    # bare ``tests/test_gate_registry.py:<assert>`` line, which is not this one.
    assert str(PIN) + ":" in hint
    cited = int(hint.split(str(PIN) + ":")[1].split(",")[0])
    pin = PIN.read_text(encoding="utf-8").splitlines()
    assert pin[cited - 1].strip() == ")"
    # ...and the line above it is the current last member, which is why an
    # append (not a sorted insert) is the right edit.
    assert pin[cited - 2].strip() == '"075232",'


def test_the_literal_really_appends_cleanly_at_the_cited_line(tmp_path):
    """Prove the reported text parses once pasted where the hint says."""
    fake_pin = tmp_path / "pin.py"
    fake_pin.write_text(
        'MEASURED_UNSTABLE = (\n    "010008",\n    "075232",\n)\n',
        encoding="utf-8",
    )
    entry = {"run_id": "999007", "kind": "gate_comparison",
             "metrics": CV_REJECTED["metrics"],
             "failure_reasons": CV_REJECTED["failure_reasons"]}
    hint = "\n".join(_pin_lines(entry, pin_path=fake_pin))
    assert '    "999007",' in hint
    cited = int(hint.split(str(fake_pin) + ":")[1].split(",")[0])
    lines = fake_pin.read_text(encoding="utf-8").splitlines()
    assert lines[cited - 1].strip() == ")"
    lines.insert(cited - 1, '    "999007",')
    namespace: dict = {}
    exec(compile("\n".join(lines), str(fake_pin), "exec"), namespace)
    assert namespace["MEASURED_UNSTABLE"] == ("010008", "075232", "999007")


# --------------------------------------------------------------------------- #
# Silence where the pin is not touched
# --------------------------------------------------------------------------- #


def test_a_clean_row_prints_no_pin_hint(tmp_path):
    proc = _run(tmp_path, "999003", CLEAN)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == f"wrote {tmp_path / 'ledger' / '999003.json'}"


def test_a_no_gate_row_prints_no_pin_hint(tmp_path):
    proc = _run(tmp_path, "999005", NO_GATE)
    assert proc.returncode == 0, proc.stderr
    assert "pin:" not in proc.stdout
    assert "MEASURED_UNSTABLE" not in proc.stdout


def test_a_gate_without_metrics_warns_instead_of_pointing_at_the_pin(tmp_path):
    proc = _run(tmp_path, "999006", NO_METRICS)
    assert proc.returncode == 0, proc.stderr
    assert "not measured" in proc.stdout
    assert "contradiction" in proc.stdout
    assert '    "999006",' not in proc.stdout   # do not hand over a wrong edit


# --------------------------------------------------------------------------- #
# --dry-run: the hint without the row
# --------------------------------------------------------------------------- #


def test_dry_run_shows_the_hint_and_writes_nothing(tmp_path):
    proc = _run(tmp_path, "999004", CV_REJECTED, extra=("--dry-run",))
    assert proc.returncode == 0, proc.stderr
    assert "dry-run: would write" in proc.stdout
    assert '    "999004",' in proc.stdout
    assert not (tmp_path / "ledger").exists()   # not even the directory
    assert not (tmp_path / "ledger" / "999004.json").exists()


def test_dry_run_on_a_clean_row_is_silent_about_the_pin(tmp_path):
    proc = _run(tmp_path, "999008", CLEAN, extra=("--dry-run",))
    assert proc.returncode == 0, proc.stderr
    assert "dry-run: would write" in proc.stdout
    assert "pin:" not in proc.stdout
    assert not (tmp_path / "ledger").exists()


# --------------------------------------------------------------------------- #
# The hint is the registry's own derivation, not a second opinion
# --------------------------------------------------------------------------- #


def test_the_hint_fires_exactly_when_the_registry_says_measured_unstable(tmp_path):
    proc = _run(tmp_path, "999002", CV_REJECTED)
    assert proc.returncode == 0, proc.stderr
    registry = reg.build_registry(
        ledger_dir=tmp_path / "ledger", gates_dir=tmp_path / "gates")
    row = next(r for r in registry["entries"] if r["run_id"] == "999002")
    assert row["structural_g4"] is False
    assert row["status"] == "measured_unstable"
    assert "999002" in [r["run_id"] for r in registry["entries"]
                        if r["structural_g4"] is False]
    # ...and every such row is exactly what the writer hints about.
    written = json.loads((tmp_path / "ledger" / "999002.json").read_text())
    assert _pin_lines(written) != []


def test_the_hint_is_silent_for_a_row_the_registry_calls_measured_clean(tmp_path):
    proc = _run(tmp_path, "999003", CLEAN)
    assert proc.returncode == 0, proc.stderr
    registry = reg.build_registry(
        ledger_dir=tmp_path / "ledger", gates_dir=tmp_path / "gates")
    row = next(r for r in registry["entries"] if r["run_id"] == "999003")
    assert row["status"] == "measured_clean"
    written = json.loads((tmp_path / "ledger" / "999003.json").read_text())
    assert _pin_lines(written) == []


# --------------------------------------------------------------------------- #
# Position: the END is only correct for a row that sorts last
# --------------------------------------------------------------------------- #


def _entry(run_id: str, created_at: str | None = None) -> dict:
    entry = {
        "run_id": run_id,
        "kind": "gate_comparison",
        "metrics": CV_REJECTED["metrics"],
        "failure_reasons": CV_REJECTED["failure_reasons"],
    }
    if created_at is not None:
        entry["created_at"] = created_at
    return entry


def test_a_backfilled_row_is_told_to_insert_where_it_sorts():
    """``2026-11-30`` predates every member, so END would red the suite."""
    hint = "\n".join(_pin_lines(_entry("999410", "2026-11-30T00:00:00+0800")))
    assert 'pin: insert `    "999410",` at the START of the MEASURED_UNSTABLE literal' in hint
    assert "at the END of the MEASURED_UNSTABLE tuple" not in hint
    # ...and it names the member it must precede, so the edit is unambiguous
    # even though the literal writes several members per line.
    assert '"010008"' in hint


def test_the_append_is_only_called_correct_when_the_order_was_proved():
    proved = "\n".join(_pin_lines(_entry("999411", "2027-01-01T00:00:00+0800")))
    assert "END of the MEASURED_UNSTABLE tuple" in proved
    assert "sorts after the last member's" in proved
    # No created_at -- the shape a hand-made comparison produces -- must not
    # claim a position the tool could not prove.
    unproved = "\n".join(_pin_lines(_entry("999412")))
    assert "END of the MEASURED_UNSTABLE tuple" in unproved
    assert "sorts after the last member's" not in unproved


def test_a_nested_bracket_does_not_move_the_cited_closing_line(tmp_path):
    """The cited line must be the literal's closer, not a nested ``)``.

    A member grouped as ``("010008", "075232"),`` puts a closer on its own line
    before the tuple's own.  Taking that line would tell the operator to paste
    the new id there, and pasting it next to ``"075232"`` inside the group makes
    Python concatenate the two literals -- the id is silently corrupted and the
    row is never pinned.  Depth counting also has to ignore the literal's
    editorial comments, which carry unbalanced ``(``/``)`` and stray quotes.
    """
    fake_pin = tmp_path / "pin.py"
    fake_pin.write_text(
        'MEASURED_UNSTABLE = (\n'
        '    "010008",\n'
        '    # the "(unclosed" marker, (docs/X and (artifacts are prose\n'
        '    # nor must this ")" close one\n'
        '    # and the lone " quote must not start a string\n'
        '    (\n'
        '        "075232",\n'
        '    )\n'
        ')\n',
        encoding="utf-8",
    )
    assert rl.pin_close_line(fake_pin) == 9
    # Grouped members are not positions this tool may name: refuse outright
    # rather than count the group's ids as two extra members.
    assert rl.pin_members(fake_pin) == []


def test_the_cited_assertion_line_is_read_not_hardcoded(tmp_path):
    """The provenance must cite where the assertion *is*, not where it was.

    ``assert unstable == list(MEASURED_UNSTABLE)`` sits below the tuple, so every
    appended member pushes it down; a frozen ``:265`` would cite an unrelated
    line of the module the hint tells the operator to edit -- the same rot the
    closing-line lookup exists to avoid.
    """
    fake_pin = tmp_path / "pin.py"
    fake_pin.write_text(
        'MEASURED_UNSTABLE = (\n'
        '    "010008",\n'
        '    "075232",\n'
        ')\n'
        '\n'
        '\n'
        'def test_recorded_false_entries_are_real_measured_failures(registry):\n'
        '    unstable = [row["run_id"] for row in registry["entries"]]\n'
        '    assert unstable == list(MEASURED_UNSTABLE)\n',
        encoding="utf-8",
    )
    assert rl.pin_assert_line(fake_pin) == 9
    entry = {"run_id": "999008", "kind": "gate_comparison",
             "metrics": CV_REJECTED["metrics"],
             "failure_reasons": CV_REJECTED["failure_reasons"]}
    hint = "\n".join(_pin_lines(entry, pin_path=fake_pin))
    assert "tests/test_gate_registry.py:9 " in hint
    # The tuple's own closer is cited too, and on its own line -- two different
    # numbers, so a single hardcoded pair could not satisfy both.
    assert str(fake_pin) + ":4" in hint
    # An unreadable/absent assertion must not be cited at all rather than be
    # cited wrongly.
    bare = tmp_path / "bare.py"
    bare.write_text('MEASURED_UNSTABLE = (\n    "010008",\n)\n', encoding="utf-8")
    assert rl.pin_assert_line(bare) is None
    bare_hint = "\n".join(_pin_lines(entry, pin_path=bare))
    assert "tests/test_gate_registry.py " in bare_hint
    assert "tests/test_gate_registry.py:" not in bare_hint

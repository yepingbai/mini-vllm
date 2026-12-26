"""A gate directory without a ledger row must block publication.

``prelease_publish`` derives the registry, the trend, the dashboard and any
frozen ``versions/vNNN`` bundle *from the ledger*.  A directory under
``benchmarks/results/gates/`` that holds a finished gate record but has no
``benchmarks/ledger/<id>.json`` is therefore evidence for a cycle that does not
exist: it is invisible to ``gate_registry`` (which iterates the ledger) and is
silently dropped from every published artifact.

``unrecorded_run`` already refused this for the ``--run-id`` *argument*.  These
tests pin the on-disk half, including the three shapes that must NOT fire --
an empty directory, a run still in flight, and calibration output nested under
``aa_calibration/`` -- because a false refusal blocks a legitimate publish.
"""

from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import prelease_publish as pp  # noqa: E402


def _marker(pid=None, host=None, created_at=None, ttl_s=1800):
    """A marker shaped like the one ``run_gate`` writes, alive by default."""
    return json.dumps({
        "pid": os.getpid() if pid is None else pid,
        "host": platform.node() if host is None else host,
        "run_id": "999001",
        "record": "comparison.json",
        "created_at": created_at or time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "ttl_s": ttl_s,
    })


def _dead_pid():
    """A pid that certainly ran and certainly exited."""
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    return proc.pid


def _archive(tmp_path, monkeypatch, cycles: dict[str, tuple[str, ...]], *, in_flight=()):
    """Build <tmp>/{gates,ledger} and point the module at both."""
    gates, ledger = tmp_path / "gates", tmp_path / "ledger"
    gates.mkdir()
    ledger.mkdir()
    for name, records in cycles.items():
        (gates / name).mkdir()
        for record in records:
            (gates / name / record).write_text("{}")
    for name in in_flight:
        (gates / name / pp.IN_FLIGHT).write_text(_marker())
    for name in cycles:
        if name in in_flight:
            continue
        (ledger / f"{name}.json").write_text('{"run_id": "%s"}' % name)
    monkeypatch.setattr(pp, "GATES", gates)
    monkeypatch.setattr(pp, "LEDGER", ledger)
    return gates


# 1 -- positive control: a recorded cycle is published normally.
def test_a_recorded_gate_dir_does_not_block(tmp_path, monkeypatch):
    _archive(tmp_path, monkeypatch, {"999001": ("comparison.json",)})
    assert pp.unrecorded_gate_dir() is None


# 2 -- the refusal itself, and the message that names the fix.
def test_an_unrecorded_gate_dir_blocks_and_names_record_ledger(tmp_path, monkeypatch, capsys):
    gates = _archive(tmp_path, monkeypatch, {"999001": ("comparison.json",)})
    (gates.parent / "ledger" / "999001.json").unlink()
    assert pp.unrecorded_gate_dir() == "999001"

    monkeypatch.setattr(pp, "git", lambda *a, **k: "prerelease")
    monkeypatch.setattr(sys, "argv", ["prelease_publish.py", "--run-id", "999001"])
    monkeypatch.setattr(pp, "py", lambda *a, **k: pytest.fail("publish must not write"))
    assert pp.main() == 1
    out = capsys.readouterr().out
    assert "benchmarks/results/gates/999001" in out
    assert "benchmarks/ledger/999001.json" in out
    assert "record_ledger.py" in out


# 3 -- a running gate holds comparison.json AND in_flight.json; it must not fire.
def test_a_gate_still_in_flight_does_not_block(tmp_path, monkeypatch):
    _archive(tmp_path, monkeypatch, {"999001": ("comparison.json",)}, in_flight=("999001",))
    # No ledger row exists for it (a gate that is still running cannot have one).
    assert pp.unrecorded_gate_dir() is None


# 4 -- empty dirs, raw.json-only dirs, nested calibration and re-gates.
def test_non_evidence_dirs_are_skipped(tmp_path, monkeypatch):
    gates = _archive(
        tmp_path,
        monkeypatch,
        {
            "999001": (),  # empty: git cannot even track it
            "999002": ("raw.json",),  # a gate that never finished
            "999003": ("no_gate.json",),  # a genuine record, recorded below
            "aa_calibration": ("summary.json",),
            "102001-r2": ("no_gate.json",),  # a re-gate, and it IS recorded
        },
    )
    (gates / "aa_calibration" / "gate_aa3").mkdir()
    (gates / "aa_calibration" / "gate_aa3" / "comparison.json").write_text("{}")
    assert pp.unrecorded_gate_dir() is None


# 5 -- the timestamp form run_gate falls back to must fire too, or the guard
#      is fail-open for every unnamed gate.
def test_a_timestamp_run_dir_is_covered(tmp_path, monkeypatch):
    gates = _archive(tmp_path, monkeypatch, {"20261203-101500": ("comparison.json",)})
    (gates.parent / "ledger" / "20261203-101500.json").unlink()
    assert pp.unrecorded_gate_dir() == "20261203-101500"


# 6 -- ordering: the refusal sits before every write, so a refused publish
#      leaves nothing behind (same contract as test_prelease_refusal_before_commit).
def test_the_refusal_precedes_every_write(tmp_path, monkeypatch):
    gates = _archive(tmp_path, monkeypatch, {"999001": ("comparison.json",)})
    (gates.parent / "ledger" / "999001.json").unlink()

    def boom(*_a, **_k):
        raise AssertionError("a refused publish wrote something")

    monkeypatch.setattr(pp, "git", lambda *a, **k: "prerelease")
    monkeypatch.setattr(pp, "py", boom)
    monkeypatch.setattr(pp, "run", boom)
    monkeypatch.setattr(pp, "version_snapshot", SimpleNamespace())
    monkeypatch.setattr(pp, "gate_registry", SimpleNamespace())
    monkeypatch.setattr(sys, "argv", ["prelease_publish.py", "--run-id", "999001", "--commit"])
    assert pp.main() == 1

# 1b -- a marker is not permanent: a dead runner must not hide a finished record.
def test_a_dead_runner_does_not_hide_a_finished_record(tmp_path, monkeypatch):
    gates = _archive(tmp_path, monkeypatch, {"999001": ("comparison.json",)}, in_flight=("999001",))
    (gates / "999001" / pp.IN_FLIGHT).write_text(_marker(pid=_dead_pid()))
    assert pp.unrecorded_gate_dir() == "999001"


def test_a_truncated_marker_is_not_a_live_gate(tmp_path, monkeypatch):
    gates = _archive(tmp_path, monkeypatch, {"999001": ("comparison.json",)}, in_flight=("999001",))
    (gates / "999001" / pp.IN_FLIGHT).write_text('{"pid": 12, "created_at": "2026-')
    assert pp.unrecorded_gate_dir() == "999001"


def test_a_marker_without_created_at_is_not_live(tmp_path, monkeypatch):
    # ``run_gate`` always stamps created_at; without it in_flight_state would
    # fall back to mtime and call a checkout-fresh marker live for half an hour.
    gates = _archive(tmp_path, monkeypatch, {"999001": ("comparison.json",)}, in_flight=("999001",))
    (gates / "999001" / pp.IN_FLIGHT).write_text(json.dumps({"pid": os.getpid(), "host": platform.node()}))
    assert pp.unrecorded_gate_dir() == "999001"


def test_a_marker_past_its_own_ttl_is_not_live(tmp_path, monkeypatch):
    gates = _archive(tmp_path, monkeypatch, {"999001": ("comparison.json",)}, in_flight=("999001",))
    old = time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(time.time() - 3 * 3600))
    (gates / "999001" / pp.IN_FLIGHT).write_text(_marker(created_at=old, ttl_s=60))
    assert pp.unrecorded_gate_dir() == "999001"


def test_a_live_marker_does_not_block_a_recorded_cycle(tmp_path, monkeypatch):
    _archive(tmp_path, monkeypatch, {"999001": ("comparison.json",)}, in_flight=("999001",))
    assert pp.unrecorded_gate_dir() is None


# 7 -- a re-gate directory is named ``<id>-rN`` and carries a row under that same
#      name, so an unrecorded one is the same fail-open as an unrecorded plain id.
def test_an_unrecorded_regate_dir_blocks(tmp_path, monkeypatch):
    gates = _archive(tmp_path, monkeypatch, {"102001-r2": ("no_gate.json",)})
    (gates.parent / "ledger" / "102001-r2.json").unlink()
    assert pp.unrecorded_gate_dir() == "102001-r2"


# 8 -- the in-flight exemption must survive the widened shape, or a running
#      re-gate turns a legitimate publish into a refusal.
def test_a_regate_dir_in_flight_does_not_block(tmp_path, monkeypatch):
    _archive(tmp_path, monkeypatch, {"102001-r2": ("no_gate.json",)}, in_flight=("102001-r2",))
    assert pp.unrecorded_gate_dir() is None

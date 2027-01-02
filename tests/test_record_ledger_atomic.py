"""Pin the ledger row write to "complete row or no row", never a prefix.

``record_ledger.py`` used to publish a row with ``out.write_text(...)``: the
final path is truncated first and then filled in place, so a crash, SIGKILL,
ENOSPC or a full disk between those two moments leaves a truncated
``benchmarks/ledger/<run_id>.json``.  Since 053951 every reader refuses exactly
that file (``scripts/ledger_integrity.py``), which turned one interrupted write
into a blocked pipeline that only a human could repair: the fix that made the
corruption loud did not stop the writer from producing it.

``_write_entry`` stages the bytes in a temporary file in the same directory,
flushes + fsyncs it, and publishes it under the final name with ``os.link``:
``link`` is atomic *and* fails when the name is taken, so the append-only rule
("a re-record must never overwrite a different row of the same run id") holds
even against a concurrent recorder, not just against the pre-existing
``out.exists()`` check.  ``os.replace`` would be atomic but would clobber.

These tests are the crash-injection contract: each one fails on the unpatched
writer, and together they leave the CLI and the ledger bytes untouched.
"""

from __future__ import annotations

import errno
import json
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import ledger_integrity as li
from scripts import record_ledger

ROOT = Path(__file__).resolve().parent.parent
RECORD = ROOT / "scripts" / "record_ledger.py"

COMPARISON = {
    "kind": "gate_comparison",
    "passed": True,
    "perf_index": 1.02,
    "config": {"min_perf_index": 1.0, "max_cv": 0.08},
    "provenance": {"argv": ["run_gate.py"], "gate_script_sha256": "0" * 64},
    "rounds": 3,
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


def _compare(tmp_path: Path) -> Path:
    """A synthetic comparison the accepted path accepts (no model, no git)."""
    path = tmp_path / "comparison.json"
    path.write_text(json.dumps(COMPARISON, indent=2), encoding="utf-8")
    return path


def _argv(tmp_path: Path, run_id: str = "999001") -> list[str]:
    return [
        str(RECORD),
        "--comparison", str(_compare(tmp_path)),
        "--out-dir", str(tmp_path / "ledger"),
        "--run-id", run_id,
        "--branch", "bench-dev",
        "--proposal-id", "proposal-" + run_id,
        "--agent", "agent1",
        "--tl-approval", "APPROVED:proposal-" + run_id,
        # G5 wants ``SIGNED:<proposal_id>``, not the bare token (033606).  The
        # bare-``SIGNED`` case that used to ride through this accepted path now
        # lives in ``test_ledger_signoff_prefix.py`` as a refusal.
        "--tl-signoff", "SIGNED:proposal-" + run_id,
        "--decision", "accepted",
        "--reason", "synthetic",
    ]


def _record(tmp_path: Path, monkeypatch, run_id: str = "999001") -> Path:
    monkeypatch.setattr(sys, "argv", _argv(tmp_path, run_id))
    record_ledger.main()
    return tmp_path / "ledger" / f"{run_id}.json"


def _ledger_files(tmp_path: Path) -> list[str]:
    return sorted(p.name for p in (tmp_path / "ledger").iterdir()) if (tmp_path / "ledger").is_dir() else []


# --------------------------------------------------------------------------- #
# crash injection: the post-crash tree must be the pre-write tree
# --------------------------------------------------------------------------- #


def test_crash_mid_write_leaves_no_row_and_no_partial_json(tmp_path, monkeypatch):
    """ENOSPC after N bytes: today's code leaves a truncated row, the fix none."""
    ledger = tmp_path / "ledger"
    real_open = open

    def _is_row_write(file) -> bool:
        """The final name (pre-patch) or the staged name (post-patch)."""
        try:
            name = Path(file).name
        except TypeError:  # a file descriptor
            return False
        if name == "999001.json":
            return True
        return name.startswith(".999001.json.") and name.endswith(".tmp")

    class _Half:
        """Writes a prefix of the payload, then dies like a full disk."""

        def __init__(self, handle, limit):
            self._handle = handle
            self._left = limit

        def write(self, data):
            if self._left <= 0:
                raise OSError(errno.ENOSPC, "No space left on device")
            chunk = data[: self._left]
            self._left -= len(chunk)
            self._handle.write(chunk)
            self._handle.flush()
            raise OSError(errno.ENOSPC, "No space left on device")

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self._handle.close()
            return False

        def __getattr__(self, name):
            return getattr(self._handle, name)

    def hooked_open(file, *args, **kwargs):
        handle = real_open(file, *args, **kwargs)
        return _Half(handle, 200) if _is_row_write(file) else handle

    monkeypatch.setattr("builtins.open", hooked_open)

    with pytest.raises(OSError) as caught:
        monkeypatch.setattr(sys, "argv", _argv(tmp_path))
        record_ledger.main()
    assert caught.value.errno == errno.ENOSPC

    assert _ledger_files(tmp_path) == [], "a crashed write must leave no file at the final name"
    assert not (ledger / "999001.json").exists()
    assert list(ledger.glob("*")) == [], "the staged temp file must be unlinked"


def test_crash_after_the_bytes_are_written_but_before_publish_leaves_no_row(tmp_path, monkeypatch):
    """The fsync/rename window: full bytes on disk, nothing published."""
    monkeypatch.setattr(record_ledger.os, "fsync", lambda fd: (_ for _ in ()).throw(OSError(5, "EIO")))

    with pytest.raises(OSError):
        monkeypatch.setattr(sys, "argv", _argv(tmp_path))
        record_ledger.main()

    assert _ledger_files(tmp_path) == []
    assert list((tmp_path / "ledger").glob("*")) == []


def test_a_crash_does_not_disturb_the_rows_already_recorded(tmp_path, monkeypatch):
    ledger = tmp_path / "ledger"
    ledger.mkdir()
    existing = ledger / "999000.json"
    existing.write_text('{"run_id": "999000", "decision": "accepted"}\n', encoding="utf-8")
    before = existing.read_bytes()

    monkeypatch.setattr(record_ledger.os, "fsync", lambda fd: (_ for _ in ()).throw(OSError(5, "EIO")))
    with pytest.raises(OSError):
        monkeypatch.setattr(sys, "argv", _argv(tmp_path))
        record_ledger.main()

    assert existing.read_bytes() == before
    assert _ledger_files(tmp_path) == ["999000.json"]
    # And the archive is still readable whole: no half row for 053951's gate.
    assert [e["run_id"] for e in li.load_entries(ledger)] == ["999000"]


# --------------------------------------------------------------------------- #
# the success path is unchanged, byte for byte
# --------------------------------------------------------------------------- #


def test_a_successful_record_is_the_legacy_serialization(tmp_path, monkeypatch):
    """Same JSON bytes ``out.write_text(json.dumps(...))`` produced, plus \n."""
    monkeypatch.setattr(record_ledger.time, "strftime", lambda fmt: "2026-12-01T06:00:00+0800")
    out = _record(tmp_path, monkeypatch)

    text = out.read_text(encoding="utf-8")
    entry = json.loads(text)
    # Key order, indent and ensure_ascii are the pre-patch contract: a re-dump
    # of the decoded row must reproduce the file exactly.
    assert text == json.dumps(entry, indent=2, ensure_ascii=False) + "\n"
    assert text.endswith("}\n")
    assert entry["schema_version"] == 1
    assert entry["run_id"] == "999001"
    assert entry["decision"] == "accepted"
    assert [p.name for p in out.parent.iterdir()] == ["999001.json"]
    assert li.load_entries(out.parent)[0]["run_id"] == "999001"


def test_the_cli_contract_is_unchanged(tmp_path):
    """``python scripts/record_ledger.py`` still exits 0 and prints ``wrote``."""
    proc = subprocess.run(
        [sys.executable, *_argv(tmp_path)],
        cwd=str(ROOT), capture_output=True, text=True,
    )
    assert proc.returncode == 0, proc.stderr
    out = tmp_path / "ledger" / "999001.json"
    assert out.is_file()
    assert proc.stdout.strip() == f"wrote {out}"
    assert sorted(p.name for p in out.parent.iterdir()) == ["999001.json"]


# --------------------------------------------------------------------------- #
# append-only: a re-record is refused, never silently overwritten
# --------------------------------------------------------------------------- #


def test_re_recording_an_existing_run_id_still_refuses(tmp_path, monkeypatch):
    out = _record(tmp_path, monkeypatch)
    before = out.read_bytes()

    with pytest.raises(SystemExit) as caught:
        monkeypatch.setattr(sys, "argv", _argv(tmp_path))
        record_ledger.main()
    assert "already exists; ledger entries are immutable" in str(caught.value)
    assert out.read_bytes() == before


def test_publish_refuses_a_target_that_appeared_after_the_exists_check(tmp_path, monkeypatch):
    """``os.link`` closes the check-then-write race; ``os.replace`` would clobber."""
    ledger = tmp_path / "ledger"
    ledger.mkdir()
    out = ledger / "999001.json"
    # Someone else recorded this run id between our exists() check and our write.
    out.write_text('{"run_id": "999001", "decision": "rejected"}\n', encoding="utf-8")
    first = out.read_bytes()

    with pytest.raises(SystemExit) as caught:
        record_ledger._write_entry(out, '{"run_id": "999001", "decision": "accepted"}\n')

    assert "already exists; ledger entries are immutable" in str(caught.value)
    assert out.read_bytes() == first, "the append-only row must not be overwritten"
    assert [p.name for p in ledger.glob("*")] == ["999001.json"]


def test_a_stray_staged_file_is_invisible_to_every_reader(tmp_path):
    """A SIGKILL can leave the temp behind; it must never look like a row."""
    ledger = tmp_path / "ledger"
    ledger.mkdir()
    staged = ledger / ".999001.json.1234.deadbeef.tmp"
    staged.write_text('{"run_id": "9990', encoding="utf-8")
    assert staged.suffix == ".tmp"
    assert li.load_entries(ledger) == []


# --------------------------------------------------------------------------- #
# the citation must belong to the cycle the row names
# --------------------------------------------------------------------------- #

def test_recording_another_cycles_comparison_is_refused(tmp_path, monkeypatch):
    """--run-id 160658 with gates/172002's comparison measures another cycle.

    The row would be legal in every other respect (the comparison passes and the
    accepted path accepts it), and no reader could detect the substitution
    afterwards, so the writer is the only place the identity can be checked.
    """
    foreign = ROOT / "benchmarks" / "results" / "gates" / "172002" / "comparison.json"
    monkeypatch.setattr(sys, "argv", [
        str(RECORD),
        "--comparison", str(foreign),
        "--out-dir", str(tmp_path / "ledger"),
        "--run-id", "160658",
        # The branch the comparison itself timed (143245): a bare placeholder
        # would now trip the writer's branch-binding rule and mask the run-id
        # refusal this test pins.
        "--branch", "bench-dev-improved-172002-agent1",
        "--decision", "rejected",
        "--reason", "synthetic",
    ])
    with pytest.raises(SystemExit) as exc:
        record_ledger.main()
    assert "gates/172002/" in str(exc.value)
    assert "160658" in str(exc.value)
    assert _ledger_files(tmp_path) == []


def test_the_rows_own_comparison_is_accepted(tmp_path, monkeypatch):
    """Green guard: the same file recorded under its own cycle id goes through."""
    own = ROOT / "benchmarks" / "results" / "gates" / "172002" / "comparison.json"
    monkeypatch.setattr(sys, "argv", [
        str(RECORD),
        "--comparison", str(own),
        "--out-dir", str(tmp_path / "ledger"),
        "--run-id", "172002",
        # Its own branch, so this green guard stays green for the reason it was
        # written for (own-cycle id) after 143245 bound --branch to the payload.
        "--branch", "bench-dev-improved-172002-agent1",
        "--decision", "rejected",
        "--reason", "synthetic",
    ])
    record_ledger.main()
    assert _ledger_files(tmp_path) == ["172002.json"]

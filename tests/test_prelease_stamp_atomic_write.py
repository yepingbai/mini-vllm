"""The gate record is *rewritten*, so its write has to be atomic.

``stamp_run_tree`` (``scripts/prelease_publish.py``) is the one place this tool
edits a file it did not just render: the archived ``gates/<run>/pytest.json``.
It used to publish the new text with ``path.write_text``, which truncates in
place first; a crash, SIGKILL or ENOSPC between the truncate and the end of the
write left a truncated record.  That is the worst shape a piece of evidence can
fail in:

* nothing rebuilds ``gates/<run>/pytest.json`` -- the cycle stages it by hand
  (``gen_artifacts.py``), the tool only stamps the ``published`` block onto it;
* the next publish of the same run dies at ``:1270-1274`` because
  ``stamp_run_tree`` refuses a record it cannot parse, so the run is bricked
  until a human repairs git;
* ``git add -A benchmarks`` would sweep the half-file into the publish commit,
  because ``benchmarks/results/`` is a derived root (``is_derived_artifact``).

These tests pin the three properties the fix buys: the destination is either
the old bytes or the new bytes (never a prefix), a failed write leaves no
temporary file behind, and the success path is byte-identical to what
``write_text`` would have produced.  Every test is L1 -- a temp directory and
monkeypatches, no publish run, no subprocess, no repository state.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from scripts import prelease_publish as pp


def _temporaries(directory: Path) -> list[str]:
    return sorted(p.name for p in directory.iterdir() if p.name.endswith(".tmp"))


def test_atomic_write_replaces_content_and_leaves_no_temp(tmp_path: Path) -> None:
    target = tmp_path / "pytest.json"
    target.write_text('{"old": true}\n', encoding="utf-8")
    os.chmod(target, 0o640)

    pp._write_text_atomic(target, '{"new": true}\n')

    assert target.read_text(encoding="utf-8") == '{"new": true}\n'
    assert _temporaries(tmp_path) == []
    assert target.stat().st_mode & 0o777 == 0o640, "the 0600 of a mkstemp file must not leak"


def test_atomic_write_creates_a_world_readable_file_when_absent(tmp_path: Path) -> None:
    target = tmp_path / "output.txt"

    pp._write_text_atomic(target, "hello\n")

    assert target.read_text(encoding="utf-8") == "hello\n"
    assert target.stat().st_mode & 0o777 == 0o644
    assert _temporaries(tmp_path) == []


def test_failed_replace_keeps_the_old_bytes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "pytest.json"
    original = '{"note": "hand written", "tests": {"passed": 4702}}\n'
    target.write_text(original, encoding="utf-8")

    def boom(src, dst):  # noqa: ANN001 - signature mirrors os.replace
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        pp._write_text_atomic(target, '{"note": "new"}\n')

    # The record is still the complete old document, not a prefix of the new one.
    assert target.read_text(encoding="utf-8") == original
    assert json.loads(target.read_text(encoding="utf-8"))["tests"]["passed"] == 4702
    assert _temporaries(tmp_path) == [], "a leftover .tmp would be swept by git add -A"


def test_failed_fsync_keeps_the_old_bytes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "pytest.json"
    original = '{"published": {"head": "deadbeef"}}\n'
    target.write_text(original, encoding="utf-8")

    def boom(fd):  # noqa: ANN001 - signature mirrors os.fsync
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(os, "fsync", boom)
    with pytest.raises(OSError):
        pp._write_text_atomic(target, '{"published": {"head": "cafebabe"}}\n')

    assert target.read_text(encoding="utf-8") == original
    assert _temporaries(tmp_path) == []


def _stamp():
    return {
        "head": "0" * 40,
        "run_head": "0" * 40,
        "contract": pp.RUN_TREE_CONTRACT,
    }


def test_stamp_run_tree_publishes_the_whole_record(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    gates = tmp_path / "gates"
    record = gates / "052914" / "pytest.json"
    record.parent.mkdir(parents=True)
    record.write_text('{\n  "note": "hand written"\n}\n', encoding="utf-8")
    monkeypatch.setattr(pp, "run_tree_stamp", lambda head=None: (_stamp(), None))

    changed, why = pp.stamp_run_tree("052914", gates_dir=gates)

    assert why is None
    assert "head" in changed and "contract" in changed
    written = json.loads(record.read_text(encoding="utf-8"))
    assert written["published"]["head"] == "0" * 40
    assert written["note"] == "hand written", "the stamp may only add what it can derive from git"
    assert _temporaries(record.parent) == []


def test_stamp_run_tree_leaves_a_parseable_record_when_the_write_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gates = tmp_path / "gates"
    record = gates / "052914" / "pytest.json"
    record.parent.mkdir(parents=True)
    original = '{\n  "note": "hand written"\n}\n'
    record.write_text(original, encoding="utf-8")
    monkeypatch.setattr(pp, "run_tree_stamp", lambda head=None: (_stamp(), None))

    def boom(src, dst):  # noqa: ANN001 - signature mirrors os.replace
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        pp.stamp_run_tree("052914", gates_dir=gates)

    # This is the whole point: the file the next publish must parse is intact.
    assert record.read_text(encoding="utf-8") == original
    assert "published" not in json.loads(record.read_text(encoding="utf-8"))
    assert _temporaries(record.parent) == []


def test_a_crash_while_publishing_never_leaves_a_partial_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The invariant, stated so that it fails on *either* publisher.

    The old code truncated with ``Path.write_text`` and the new one stages with
    a temp file, so a test that only breaks ``os.replace`` says nothing about
    the old tree.  Both calls are therefore forced to fail the way a crash
    fails, and the assertion is about what survives on disk: whatever is there
    afterwards must still be a complete JSON document.
    """
    gates = tmp_path / "gates"
    record = gates / "052914" / "pytest.json"
    record.parent.mkdir(parents=True)
    original = '{\n  "note": "hand written"\n}\n'
    record.write_text(original, encoding="utf-8")
    monkeypatch.setattr(pp, "run_tree_stamp", lambda head=None: (_stamp(), None))

    def torn_write(self, data, **kwargs):  # noqa: ANN001 - mirrors Path.write_text
        with open(self, "w", encoding="utf-8") as handle:
            handle.write(data[: len(data) // 2])
        raise OSError(28, "No space left on device")

    def torn_replace(src, dst):  # noqa: ANN001 - mirrors os.replace
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Path, "write_text", torn_write)
    monkeypatch.setattr(os, "replace", torn_replace)
    with pytest.raises(OSError):
        pp.stamp_run_tree("052914", gates_dir=gates)

    surviving = record.read_text(encoding="utf-8")
    assert json.loads(surviving)["note"] == "hand written", (
        "a crash mid-publish left a truncated record: %r" % (surviving,)
    )
    assert _temporaries(record.parent) == []


def test_stamp_run_tree_is_still_idempotent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    gates = tmp_path / "gates"
    record = gates / "052914" / "pytest.json"
    record.parent.mkdir(parents=True)
    record.write_text('{\n  "note": "hand written"\n}\n', encoding="utf-8")
    monkeypatch.setattr(pp, "run_tree_stamp", lambda head=None: (_stamp(), None))

    pp.stamp_run_tree("052914", gates_dir=gates)
    first = record.read_text(encoding="utf-8")

    changed, why = pp.stamp_run_tree("052914", gates_dir=gates)

    assert (changed, why) == ([], None), "a retry must not rewrite (and re-dirty) the tree"
    assert record.read_text(encoding="utf-8") == first
    assert _temporaries(record.parent) == []

"""`--refresh-dashboards` must never leave a frozen board as a truncated prefix.

`version_snapshot.py:729` rewrote every frozen bundle's `dashboard.html` with a
bare `Path.write_text`.  That opens the file with mode `"w"`, which truncates the
target *before* the first new byte is written, so an interruption between `open`
and the final flush (ENOSPC, SIGKILL/OOM, power loss) turns an immutable
`versions/vNNN/dashboard.html` into a 0..N byte prefix of the new page.

The bundle is frozen evidence -- its own `README.md` says `内容不可回改`, and the
files under `benchmarks/results/versions` are git-tracked, so `git add -A`
commits the torn board.  Nothing repairs it afterwards: `prelease_publish` runs
`--latest` *without* `--refresh-dashboards`, that flag has no caller in any
script or CI, and `check_evidence` A98 -- the only reader comparing a board with
its manifest -- grades the drift a `WARN` while `main()` fails only on `ERROR`,
so the archive still prints `RESULT: PASS` with a 64-byte board.

Every other immutable artifact in this repo already refuses that shape
(`record_ledger.py:41`, `prelease_publish.py:545`, and `build_bundle`'s own
staging + `os.rename`).  The refresh path was the last in-place rewriter.

The fault is injected at `io.open` rather than `os.write`: Python file objects
are C-level, so a patched `os.write` never fires for them.  The proxy writes
`limit` characters and then raises `OSError(ENOSPC)` -- a torn write, with no
real crash and no real full disk.

Python 3.11's `NamedTemporaryFile` calls `io.open(<directory>, mode,
opener=...)`, so a staging write is recognisable by the `opener` keyword rather
than by the path it is opened with; the publish is recognised at `os.replace`.
"""

from __future__ import annotations

import errno
import io
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import version_snapshot as snap  # noqa: E402

ACCEPTED_ROW = ROOT / "benchmarks" / "ledger" / "172002.json"
MARKER = "<!-- stale marker: this board must be replaced as a whole -->"


class _Torn:
    """A file proxy that writes :attr:`limit` characters and then hits ENOSPC."""

    def __init__(self, handle, limit: int) -> None:
        self._handle = handle
        self._written = 0
        self._limit = limit

    def write(self, text: str) -> int:
        room = max(0, self._limit - self._written)
        if room:
            self._handle.write(text[:room])
            self._written += min(room, len(text))
        raise OSError(errno.ENOSPC, "No space left on device")

    def __enter__(self):
        self._handle.__enter__()
        return self

    def __exit__(self, *exc):
        return self._handle.__exit__(*exc)

    def __getattr__(self, name):
        return getattr(self._handle, name)


class _Fault:
    """Patch `io.open`, recording writable opens and tearing the next board write.

    A write is "the board's" if it is either an in-place open of the board path
    itself (today's shape) or a staged temp-file open (`opener=...`, the shape a
    same-directory rename needs).  Either way it is the refresh's publish of the
    frozen board, and either way the first one is the one that gets torn.
    """

    def __init__(self, board: Path, limit: int = 64, tear: bool = True) -> None:
        self.board = str(board.resolve())
        self.limit = limit
        self.tear = tear
        self.written: list[str] = []
        self.fired_on: str | None = None

    def _opened_path(self, file) -> str | None:
        """Resolve an `io.open` path argument (a raw fd cannot be resolved here)."""
        if isinstance(file, int):
            try:
                return os.readlink(f"/proc/self/fd/{file}")
            except OSError:  # pragma: no cover - a closed/reused descriptor
                return None
        try:
            return str(Path(file).resolve())
        except (TypeError, ValueError):  # pragma: no cover - exotic path-like
            return None

    def __call__(self, file, mode="r", *args, **kwargs):
        handle = self._real(file, mode, *args, **kwargs)
        if "w" in mode or "a" in mode or "x" in mode:
            seen = self._opened_path(file)
            if seen is not None:
                self.written.append(seen)
            if self.tear and self.fired_on is None:
                if seen == self.board:
                    self.fired_on = "in-place"
                elif kwargs.get("opener") is not None:
                    self.fired_on = "staged"
                else:
                    return handle
                return _Torn(handle, self.limit)
        return handle

    def __enter__(self):
        self._real = io.open
        io.open = self
        return self

    def __exit__(self, *exc):
        io.open = self._real
        return False


def _row(run_id: str = "900001", created_at: str = "2026-12-01T00:00:00+0800") -> dict:
    row = json.loads(ACCEPTED_ROW.read_text())
    row.update({"run_id": run_id, "created_at": created_at})
    return row


def _built(tmp_path: Path, run_id: str = "900001") -> tuple[Path, Path, str]:
    """One frozen bundle on a tmp archive, with a marker so refresh has work to do."""
    ledger = tmp_path / "ledger"
    ledger.mkdir()
    (ledger / f"{run_id}.json").write_text(json.dumps(_row(run_id)), encoding="utf-8")
    versions = tmp_path / "versions"
    versions.mkdir()
    result = snap.snapshot(ledger_dir=ledger, versions_dir=versions, latest_only=True)
    version = result["created"][0]["version"]
    board = versions / version / "dashboard.html"
    # The refresh re-renders the board from the ledger, so an untouched bundle
    # refreshes to identical bytes and never opens the file for writing at all.
    board.write_text(board.read_text(encoding="utf-8") + MARKER, encoding="utf-8")
    return ledger, versions, version


def _refresh(ledger: Path, versions: Path) -> dict:
    return snap.snapshot(
        ledger_dir=ledger, versions_dir=versions, latest_only=False, refresh_dashboards=True)


def test_torn_refresh_leaves_the_frozen_board_intact(tmp_path):
    """RED today: the board is truncated to a prefix instead of surviving."""
    ledger, versions, version = _built(tmp_path)
    board = versions / version / "dashboard.html"
    frozen = board.read_bytes()
    assert MARKER.encode() in frozen

    fault = _Fault(board)
    with fault, pytest.raises(OSError) as raised:
        _refresh(ledger, versions)
    assert raised.value.errno == errno.ENOSPC
    # The mechanism really did hit the board's publish path -- otherwise this
    # would be a vacuous pass that says nothing about the truncated-write defect.
    assert fault.fired_on is not None, fault.written

    after = board.read_bytes()
    assert after == frozen, (
        f"a torn refresh ({fault.fired_on} write) left the immutable board as "
        f"{len(after)} bytes of a {len(frozen)}-byte frozen page; it must be the "
        "old bytes or the new ones, never a prefix")


def test_refresh_publishes_through_a_temporary_name(tmp_path, monkeypatch):
    """RED today: the board itself is opened for writing, so it can be truncated."""
    ledger, versions, version = _built(tmp_path)
    bundle = (versions / version).resolve()
    board = bundle / "dashboard.html"

    replaced: list[tuple[Path, Path]] = []
    real_replace = os.replace

    def _recording_replace(src, dst, *args, **kwargs):
        replaced.append((Path(src), Path(dst)))
        return real_replace(src, dst, *args, **kwargs)

    monkeypatch.setattr(os, "replace", _recording_replace)
    with _Fault(board, tear=False) as fault:  # record only, no fault armed
        result = _refresh(ledger, versions)
    assert result["refreshed"] == 1, result

    assert str(board) not in fault.written, (
        "the refresh rewrote a frozen board in place; the bytes must be staged in "
        f"a same-directory temp file first, opened {fault.written}")

    at_board = [pair for pair in replaced if pair[1].resolve() == board]
    assert len(at_board) == 1, f"board must be published exactly once, got {replaced}"
    src, dst = at_board[0]
    assert src.parent.resolve() == bundle, f"staging file left its filesystem: {src}"
    assert src.name.startswith(".dashboard.html.") and src.name.endswith(".tmp"), (
        f"unexpected staging name {src.name}")
    assert not list(bundle.glob(".dashboard.html.*.tmp")), "staging temp file was not cleaned up"


def test_refresh_success_path_is_byte_identical(tmp_path):
    """Green before and after: the fix must not change a single published byte."""
    ledger, versions, version = _built(tmp_path)
    board = versions / version / "dashboard.html"

    result = _refresh(ledger, versions)
    assert result["refreshed"] == 1, result
    first = board.read_bytes()
    assert MARKER.encode() not in first, "the refresh must replace the stale board"
    assert board.stat().st_mode & 0o777 == 0o644, oct(board.stat().st_mode & 0o777)

    result = _refresh(ledger, versions)
    assert result["refreshed"] == 1, result
    assert board.read_bytes() == first, "a second refresh must be byte-idempotent"
    manifest = json.loads((versions / version / "manifest.json").read_text())
    assert manifest["snapshot_at"] in first.decode("utf-8")
    assert not list((versions / version).glob(".dashboard.html.*.tmp"))


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__]))

"""The publish *writer* must not commit a tree with an incomplete archive.

``unfrozen_bundles()`` -- the in-process re-derivation of which accepted cycles
have no ``versions/vNNN`` bundle -- used to run only inside ``--check``.  The
writing branch just called ``version_snapshot.py --latest``, which freezes at
most the newest pending cycle, so an older accepted row whose bundle was absent
was never frozen, ``unfrozen`` stayed the empty list seeded at step 1, and the
refusal below it was structurally unreachable.  ``--commit`` then committed (and
``--push`` pushed) a tree with ``accepted=10, versions=9`` and exit 0, and
``check_release_state.py`` rejected that same tree only afterwards -- after the
irreversible publish.

These tests drive the writing path with the git and subprocess layers stubbed,
so the archive they reason about is the tmp fixture, not this checkout.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import prelease_publish as pp  # noqa: E402
from scripts import version_snapshot as vs  # noqa: E402

NEWEST = "999002"
OLDEST = "999001"


class _Recorder:
    def __init__(self) -> None:
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, *argv: str, check: bool = True) -> str:
        self.calls.append(tuple(argv))
        if argv[:2] == ("rev-parse", "--abbrev-ref"):
            return "prerelease"
        if argv[:2] == ("status", "--porcelain"):
            return "M benchmarks/results/dashboard/index.html"
        return ""

    @property
    def writes(self) -> list[tuple[str, ...]]:
        return [call for call in self.calls if call[0] in ("add", "commit", "push")]


def _row(run_id: str) -> dict:
    return {
        "schema_version": 1,
        "run_id": run_id,
        "created_at": "2026-12-02T09:00:00+0800",
        "branch": f"bench-dev-improved-{run_id}-agent1",
        "decision": "accepted",
        "perf_index": 1.052,
        "accuracy": {"passed": True, "exact": 8, "total": 8},
        "gates": {
            "G0_scope": True, "G1_tests": True, "G2_accuracy": True,
            "G3_performance": True, "G4_reproducibility": True,
            "G5_review": True, "G6_merge": False,
        },
        "metrics": {
            "decode_b1": {"baseline": {"primary_tok_s": 100.0},
                          "candidate": {"primary_tok_s": 105.2}, "ratio_tok_s": 1.052},
            "decode_b8": {"baseline": {"primary_tok_s": 400.0},
                          "candidate": {"primary_tok_s": 420.8}, "ratio_tok_s": 1.052},
            "prefill_512": {"baseline": {"ttft_p50_ms": 100.0},
                            "candidate": {"ttft_p50_ms": 95.06},
                            "ratio_ttft_base_over_candidate": 1.052},
        },
        "failure_reasons": [],
    }


def _freeze(versions: Path, version: str, run_id: str) -> None:
    directory = versions / version
    directory.mkdir()
    (directory / "manifest.json").write_text(
        json.dumps({"schema_version": 1, "version": version, "run_id": run_id}) + "\n"
    )
    for name in vs.BUNDLE_FILES:
        if name != "manifest.json":
            (directory / name).write_text("")


@pytest.fixture()
def archive(tmp_path, monkeypatch):
    ledger = tmp_path / "benchmarks/ledger"
    ledger.mkdir(parents=True)
    for run_id in (OLDEST, NEWEST):
        (ledger / f"{run_id}.json").write_text(json.dumps(_row(run_id)) + "\n", encoding="utf-8")
    versions = tmp_path / "benchmarks/results/versions"
    versions.mkdir(parents=True)
    _freeze(versions, "v001", OLDEST)
    _freeze(versions, "v002", NEWEST)
    monkeypatch.setattr(pp, "LEDGER", ledger)
    monkeypatch.setattr(pp, "VERSIONS", versions)
    monkeypatch.setattr(pp, "ledger_history_violations", lambda: [])
    monkeypatch.setattr(pp, "py", lambda *a, **k: None)
    monkeypatch.setattr(
        pp, "run", lambda *a, **k: SimpleNamespace(stdout="", stderr="", returncode=0)
    )
    return ledger, versions


def _drive(monkeypatch, run_id: str = NEWEST) -> tuple[int, _Recorder]:
    recorder = _Recorder()
    monkeypatch.setattr(pp, "git", recorder)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "prelease_publish.py",
            "--run-id", run_id,
            "--commit",
            "--no-registry",
            "--no-trend",
            "--no-dashboard",
        ],
    )
    return pp.main(), recorder


def test_the_writer_refuses_an_older_accepted_cycle_that_was_never_frozen(archive, monkeypatch, capsys):
    """--commit must not publish accepted=2, versions=1."""
    _, versions = archive
    # Simulate --latest having frozen only the newest cycle: the older bundle is
    # gone, exactly what an interrupted snapshot leaves behind.
    for path in sorted(versions.glob("v001/*")):
        path.unlink()
    (versions / "v001").rmdir()

    rc, recorder = _drive(monkeypatch)

    out = capsys.readouterr().out
    assert rc == 1, f"the writing path published with a missing bundle: {out}"
    assert OLDEST in out
    assert recorder.writes == [], f"refused run still wrote: {recorder.writes}"


def test_the_writer_still_publishes_a_complete_archive(archive, monkeypatch):
    """Control: no over-refusal when every accepted cycle is frozen."""
    rc, recorder = _drive(monkeypatch)
    assert rc == 0
    assert [call[0] for call in recorder.writes] == ["add", "commit"]

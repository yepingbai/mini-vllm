"""``--check`` must fail when the version layer is not publishable.

``prelease_publish.py`` documents ``--check`` as "verify only, write nothing" and
it returns 1 for every stale derived artifact (dashboard, live boards, registry,
``PERF_TREND.md``/figs).  Step 1 of the same tool *writes* the frozen
``versions/vNNN`` bundle, but in ``--check`` mode its subprocess result was only
printed: a nonzero exit ("refusing to write; nothing was changed") and a pending
"would create vNNN" line both left ``--check`` at exit 0 with the green
"dashboard: up to date" line -- the same prose-behind-exit-0 shape
``unrecorded_run`` closed for a missing ledger row.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import prelease_publish as pp  # noqa: E402
from scripts import version_snapshot as vs  # noqa: E402

RUN_ID = "999001"


def _row(run_id: str = RUN_ID) -> dict:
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


@pytest.fixture()
def archive(tmp_path, monkeypatch):
    """A throwaway archive: one accepted row, an empty versions/ layer."""
    ledger = tmp_path / "benchmarks/ledger"
    ledger.mkdir(parents=True)
    (ledger / f"{RUN_ID}.json").write_text(json.dumps(_row()) + "\n", encoding="utf-8")
    versions = tmp_path / "benchmarks/results/versions"
    versions.mkdir(parents=True)
    monkeypatch.setattr(pp, "LEDGER", ledger)
    monkeypatch.setattr(pp, "VERSIONS", versions)
    # Isolate from this checkout's git state: the append-only guard is pinned by
    # its own tests, and a dirty archive copy must not decide these cases.
    monkeypatch.setattr(pp, "ledger_history_violations", lambda: [])
    monkeypatch.setattr(
        sys, "argv",
        ["prelease_publish.py", "--check", "--no-registry", "--no-dashboard"],
    )
    return ledger, versions


def _freeze(versions: Path, version: str = "v001", run_id: str = RUN_ID) -> None:
    directory = versions / version
    directory.mkdir()
    (directory / "manifest.json").write_text(
        json.dumps({"schema_version": 1, "version": version, "run_id": run_id}) + "\n"
    )
    for name in vs.BUNDLE_FILES:
        if name != "manifest.json":
            (directory / name).write_text("")


def test_check_fails_when_an_accepted_cycle_has_no_bundle(archive, capsys):
    """A pending ``versions/vNNN`` is a derived artifact that is not published."""
    assert pp.main() == 1
    out = capsys.readouterr().out
    assert "versions/v001" in out
    assert "stale" in out.lower()


def test_check_fails_when_the_version_archive_is_refused(archive):
    """An incomplete bundle makes step 1 exit 1; that must not be a green check."""
    _, versions = archive
    (versions / "v001").mkdir()  # no manifest.json: version_snapshot refuses it
    assert pp.main() == 1


def test_check_passes_when_every_accepted_cycle_is_frozen(archive, capsys):
    """Positive control: a fully published archive stays exit 0."""
    _, versions = archive
    _freeze(versions)
    assert pp.main() == 0
    assert "stale" not in capsys.readouterr().out.lower()


def test_check_passes_on_an_archive_with_no_accepted_cycle(tmp_path, monkeypatch, archive):
    """Nothing accepted, nothing to freeze: still exit 0."""
    ledger, versions = archive
    (ledger / f"{RUN_ID}.json").unlink()
    assert pp.main() == 0
    assert not any(versions.iterdir())


def test_check_never_creates_the_bundle_or_the_index(archive):
    """``--check`` writes nothing: no vNNN, no versions/index.json."""
    _, versions = archive
    before = sorted(p.name for p in versions.rglob("*"))
    pp.main()
    assert sorted(p.name for p in versions.rglob("*")) == before
    assert not (versions / "index.json").exists()

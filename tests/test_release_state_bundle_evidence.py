"""The verifier must read the bundle, not only its ``cumulative``.

``check_release_state.py`` is the one tool that joins ``benchmarks/ledger`` to
``benchmarks/results/versions``, and it used to compare a single number per
bundle.  Everything else a ``vNNN`` permanently claims -- the headline
``perf_index`` quoted by the dashboard, the live board and the version cards,
the ``decision``, the ``accuracy`` sweep, and ``ledger.jsonl`` (documented as a
byte-for-byte copy of the raw row) -- was unread, so the archive could be edited
after the fact, or a *committed* ledger rewrite could leave the two copies
disagreeing, and the release check still printed ``ok: true`` with exit 0.

Every test here is a throwaway git repo built by the fixture in
``tests/test_release_state.py``: a bundle edited in place is exactly the state
that used to be certified, so proving it on the real archive would only prove
that today's files happen to agree.
"""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from tests.test_release_state import ACCEPTED, PERF, make_repo, run, _git, _write


def _bundle(repo, version: str):
    return repo / f"benchmarks/results/versions/{version}"


def test_consistent_bundle_still_passes(tmp_path):
    # Zero-red guard: the same fixture the existing suite calls consistent must
    # stay green now that the frozen copy is actually read.
    code, report = run(make_repo(tmp_path))
    assert code == 0, report["problems"]
    assert report["ok"] is True


def test_rewritten_frozen_ledger_copy_fails(tmp_path):
    repo = make_repo(tmp_path)
    frozen = _bundle(repo, "v001") / "ledger.jsonl"
    row = json.loads(frozen.read_text())
    row["perf_index"] = 1.35
    frozen.write_text(json.dumps(row, indent=1) + "\n")
    code, report = run(repo)
    assert code == 1, report
    assert any("ledger.jsonl is not a byte copy" in p for p in report["problems"]), report["problems"]


def test_committed_ledger_rewrite_is_caught_by_the_frozen_copy(tmp_path):
    """The rewrite ``ledger_history_violations()`` cannot see (it diffs HEAD).

    A row rewritten before the cycle's own ``git add -A`` is committed, so the
    worktree matches HEAD and the append-only guard is empty; the bundle still
    holds the bytes it froze, which is the only surviving witness.
    """
    repo = make_repo(tmp_path)
    entry = json.loads((repo / "benchmarks/ledger/081008.json").read_text())
    # A rewrite the chain/ratio re-derivation cannot see: provenance plus the
    # baseline CV the gate recorded.
    entry["notes"] = "rewritten and committed after the bundle was frozen"
    entry["metrics"]["decode_b1"]["baseline"]["primary_tok_s_cv"] = 0.02
    _write(repo / "benchmarks/ledger/081008.json", entry)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "cycle 081008: evidence")
    # Committed, so the append-only worktree diff is empty.
    assert _git(repo, "status", "--porcelain", "--", "benchmarks/ledger") == ""
    code, report = run(repo)
    assert code == 1, report
    assert any("ledger.jsonl is not a byte copy" in p for p in report["problems"]), report["problems"]


def test_rewritten_manifest_perf_index_fails(tmp_path):
    repo = make_repo(tmp_path)
    path = _bundle(repo, "v001") / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["perf_index"] = 1.35
    path.write_text(json.dumps(manifest, indent=1) + "\n")
    code, report = run(repo)
    assert code == 1, report
    assert any("manifest perf_index" in p for p in report["problems"]), report["problems"]


def test_rewritten_manifest_accuracy_fails(tmp_path):
    repo = make_repo(tmp_path)
    path = _bundle(repo, "v001") / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["accuracy"] = "11/12"
    path.write_text(json.dumps(manifest, indent=1) + "\n")
    code, report = run(repo)
    assert code == 1, report
    assert any("manifest accuracy" in p for p in report["problems"]), report["problems"]


def test_bundle_without_its_frozen_row_fails(tmp_path):
    repo = make_repo(tmp_path)
    (_bundle(repo, "v001") / "ledger.jsonl").unlink()
    code, report = run(repo)
    assert code == 1, report
    assert any("no ledger.jsonl frozen" in p for p in report["problems"]), report["problems"]


def test_manifest_fields_absent_in_legacy_bundles_are_not_retroactively_invalid(tmp_path):
    # ``perf_index``/``decision``/``accuracy`` are compared only when present:
    # a bundle written before a field existed must not become a red archive.
    repo = make_repo(tmp_path)
    path = _bundle(repo, "v001") / "manifest.json"
    manifest = json.loads(path.read_text())
    for key in ("perf_index", "decision", "accuracy"):
        manifest.pop(key, None)
    path.write_text(json.dumps(manifest, indent=1) + "\n")
    code, report = run(repo)
    assert code == 0, report["problems"]

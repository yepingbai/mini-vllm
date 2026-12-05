"""A version bundle that cannot be read must stop the publish, not be replaced.

``versions/vNNN`` is the one derived artifact with no append-only ledger and no
``--check`` behind it: it is written once and then left alone.  The catalogue
reader used to ``continue`` over a ``manifest.json`` it could not parse, and the
allocator only knew about the manifests that *did* parse, so a single unreadable
manifest (or a directory left manifest-less by the interrupted write
``build_bundle`` deliberately performs first) made the next accepted cycle reuse
that number: its ``ledger.jsonl`` was overwritten with another run's evidence and
``index.json`` was rebuilt without the original version.  Exit code was 0 in both
cases, so ``prelease_publish.py`` ran straight on and the cycle's ``git add -A``
committed it.

These tests pin the closed behaviour:

* an unreadable / malformed / mislabelled / duplicated manifest is a refusal;
* a ``vNNN`` directory with no manifest is a refusal, never a number to reuse;
* no refusal writes anything (a refused run leaves the previous bundle intact);
* a healthy catalogue still mints the *next* number, so the archive stays
  byte-identical when nothing is wrong.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import version_snapshot as snap  # noqa: E402

ACCEPTED_ROW = ROOT / "benchmarks" / "ledger" / "172002.json"


def _row(run_id: str = "900001", created_at: str = "2026-12-01T00:00:00+0800") -> dict:
    row = json.loads(ACCEPTED_ROW.read_text())
    row.update({"run_id": run_id, "created_at": created_at})
    return row


def _ledger_dir(tmp_path: Path, *run_ids: str) -> Path:
    ledger = tmp_path / "ledger"
    ledger.mkdir()
    for offset, run_id in enumerate(run_ids):
        (ledger / f"{run_id}.json").write_text(json.dumps(_row(run_id, f"2026-12-01T0{offset}:00:00+0800")))
    return ledger


def _bundle(versions: Path, version: str, run_id: str, *, manifest: dict | None = None) -> Path:
    """A complete-looking bundle: evidence down first, then the manifest."""
    directory = versions / version
    directory.mkdir(parents=True)
    (directory / "ledger.jsonl").write_text(json.dumps(_row(run_id)))
    # build_bundle writes every BUNDLE_FILES entry; a fixture used to fill in
    # only the two files the manifest reader looked at, which is exactly the
    # partial bundle _existing() must now refuse.
    for name in ("metrics.csv", "trend.json", "dashboard.html", "README.md"):
        (directory / name).write_text("")
    if manifest is not False:
        payload = manifest or {
            "schema_version": 1,
            "version": version,
            "run_id": run_id,
            "created_at": "2026-12-01T00:00:00+0800",
        }
        (directory / "manifest.json").write_text(json.dumps(payload))
    return directory


def _snapshot(tmp_path: Path, ledger: Path, versions: Path) -> dict:
    return snap.snapshot(ledger_dir=ledger, versions_dir=versions, latest_only=False)


def _fingerprint(versions: Path) -> dict[str, str]:
    return {
        str(path.relative_to(versions)): path.read_bytes().hex()
        for path in sorted(versions.rglob("*"))
        if path.is_file()
    }


# --------------------------------------------------------------------------- #
# an unreadable catalogue is a refusal
# --------------------------------------------------------------------------- #


def test_unreadable_manifest_is_refused_instead_of_skipped(tmp_path):
    ledger = _ledger_dir(tmp_path, "900001", "900002")
    versions = tmp_path / "versions"
    _bundle(versions, "v001", "900001")
    broken = _bundle(versions, "v002", "900002")
    (broken / "manifest.json").write_text('{"version": "v002", "run_id": "9000')

    before = _fingerprint(versions)
    with pytest.raises(snap.BundleError) as excinfo:
        _snapshot(tmp_path, ledger, versions)
    message = str(excinfo.value)
    assert "unreadable" in message
    assert "v002" in message
    assert str(broken / "manifest.json") in message  # the refusal names the path
    assert _fingerprint(versions) == before  # nothing written, nothing overwritten
    assert not (versions / "v003").exists()


def test_manifest_without_version_or_run_id_is_refused(tmp_path):
    ledger = _ledger_dir(tmp_path, "900001")
    versions = tmp_path / "versions"
    _bundle(versions, "v001", "900001", manifest={"schema_version": 1})

    with pytest.raises(snap.BundleError) as excinfo:
        _snapshot(tmp_path, ledger, versions)
    assert "no version/run_id" in str(excinfo.value)


def test_manifest_version_must_match_its_directory(tmp_path):
    ledger = _ledger_dir(tmp_path, "900001")
    versions = tmp_path / "versions"
    _bundle(versions, "v001", "900001", manifest={"schema_version": 1, "version": "v007", "run_id": "900001"})

    with pytest.raises(snap.BundleError) as excinfo:
        _snapshot(tmp_path, ledger, versions)
    assert "declares version 'v007'" in str(excinfo.value)


def test_one_run_cannot_be_claimed_by_two_bundles(tmp_path):
    ledger = _ledger_dir(tmp_path, "900001")
    versions = tmp_path / "versions"
    _bundle(versions, "v001", "900001")
    _bundle(versions, "v002", "900001")

    with pytest.raises(snap.BundleError) as excinfo:
        _snapshot(tmp_path, ledger, versions)
    assert "duplicate run" in str(excinfo.value)


def test_two_directories_cannot_claim_the_same_version(tmp_path):
    """``v009`` declaring ``version: v001`` would shadow v001 in the catalogue."""
    ledger = _ledger_dir(tmp_path, "900001", "900002")
    versions = tmp_path / "versions"
    _bundle(versions, "v001", "900001")
    _bundle(versions, "v009", "900002", manifest={"schema_version": 1, "version": "v001", "run_id": "900002"})

    before = _fingerprint(versions)
    with pytest.raises(snap.BundleError) as excinfo:
        _snapshot(tmp_path, ledger, versions)
    message = str(excinfo.value)
    assert "duplicate version 'v001'" in message
    assert "v009" in message and "v001" in message
    assert _fingerprint(versions) == before
    assert not (versions / "v002").exists()


def test_directory_without_manifest_is_refused_never_reused(tmp_path):
    """``build_bundle`` writes ``ledger.jsonl`` first; an interrupted run leaves
    exactly this state.  Reusing the number would put another cycle's evidence
    into the immutable directory."""
    ledger = _ledger_dir(tmp_path, "900001", "900002")
    versions = tmp_path / "versions"
    _bundle(versions, "v001", "900001")
    orphan = _bundle(versions, "v002", "900002", manifest=False)

    before = _fingerprint(versions)
    with pytest.raises(snap.BundleError) as excinfo:
        _snapshot(tmp_path, ledger, versions)
    assert "v002" in str(excinfo.value)
    assert "no manifest.json" in str(excinfo.value)
    assert "holds" in str(excinfo.value) or "hold" in str(excinfo.value)
    assert _fingerprint(versions) == before
    assert (orphan / "ledger.jsonl").exists()


def test_incomplete_bundle_is_refused_instead_of_catalogued(tmp_path):
    """A vNNN whose manifest parses but whose declared files are gone is not complete.

    ``build_bundle`` writes ``manifest.json`` before ``metrics.csv`` /
    ``trend.json`` / ``README.md`` / ``dashboard.html``, so a crash after the
    manifest (or a deleted/corrupt artifact) leaves a directory that
    ``_existing`` used to accept as a finished snapshot: ``--backfill`` printed
    "8 个快照已是最新" and the next accepted cycle was minted beside it, exit 0,
    while ``manifest["files"]`` named a file the directory did not hold.
    """
    ledger = _ledger_dir(tmp_path, "900001", "900002")
    versions = tmp_path / "versions"
    broken = _bundle(versions, "v001", "900001")
    (broken / "metrics.csv").unlink()

    before = _fingerprint(versions)
    with pytest.raises(snap.BundleError) as excinfo:
        _snapshot(tmp_path, ledger, versions)
    message = str(excinfo.value)
    assert "incomplete" in message
    assert "metrics.csv" in message
    assert str(broken / "manifest.json") in message  # the refusal names the bundle
    assert _fingerprint(versions) == before  # nothing written, no next version
    assert not (versions / "v002").exists()

    proc = subprocess.run(
        [
            sys.executable,
            "scripts/version_snapshot.py",
            "--backfill",
            "--ledger-dir",
            str(ledger),
            "--versions-dir",
            str(versions),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "metrics.csv" in proc.stderr
    assert not (versions / "v002").exists()


def test_refusal_leaves_the_committed_index_untouched(tmp_path):
    """The refusal happens before ``update_index``, so the catalogue on disk is
    still the one that describes the bundles that exist."""
    ledger = _ledger_dir(tmp_path, "900001", "900002")
    versions = tmp_path / "versions"
    _bundle(versions, "v001", "900001")
    _bundle(versions, "v002", "900002", manifest=False)
    index = {"schema_version": 1, "count": 1, "latest": "v001", "versions": [{"version": "v001", "run_id": "900001"}]}
    (versions / "index.json").write_text(json.dumps(index))

    with pytest.raises(snap.BundleError):
        _snapshot(tmp_path, ledger, versions)
    assert json.loads((versions / "index.json").read_text()) == index


def test_refusal_reaches_the_command_line_as_exit_1(tmp_path):
    ledger = _ledger_dir(tmp_path, "900001", "900002")
    versions = tmp_path / "versions"
    _bundle(versions, "v001", "900001")
    _bundle(versions, "v002", "900002", manifest=False)

    proc = subprocess.run(
        [
            sys.executable,
            "scripts/version_snapshot.py",
            "--backfill",
            "--ledger-dir",
            str(ledger),
            "--versions-dir",
            str(versions),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "version_snapshot:" in proc.stderr
    assert str(versions / "v002" / "manifest.json") in proc.stderr
    assert not (versions / "v003").exists()


# --------------------------------------------------------------------------- #
# nothing changes when the catalogue is healthy
# --------------------------------------------------------------------------- #


def test_healthy_catalogue_still_mints_the_next_number(tmp_path):
    ledger = _ledger_dir(tmp_path, "900001", "900002")
    versions = tmp_path / "versions"
    _bundle(versions, "v001", "900001")

    result = _snapshot(tmp_path, ledger, versions)

    assert [item["version"] for item in result["created"]] == ["v002"]
    manifest = json.loads((versions / "v002" / "manifest.json").read_text())
    assert manifest["run_id"] == "900002"
    assert manifest["version"] == "v002"
    assert manifest["files"] == list(snap.BUNDLE_FILES)
    for name in snap.BUNDLE_FILES:
        assert (versions / "v002" / name).exists()
    index = json.loads((versions / "index.json").read_text())
    assert [entry["version"] for entry in index["versions"]] == ["v001", "v002"]
    assert _snapshot(tmp_path, ledger, versions)["created"] == []  # idempotent


def test_archive_catalogue_reads_every_committed_bundle():
    """The real archive is complete: no manifest is skipped and no version is
    re-minted, which is what keeps a clean tree byte-identical."""
    existing = snap._existing(snap.VERSIONS)
    directories = {path.name for path in snap._bundle_dirs(snap.VERSIONS)}
    assert set(manifest["version"] for manifest in existing.values()) == directories
    # The next number is one past the catalogue, not a pinned literal: the
    # archive mints v010 when the ninth row lands, and this test must not be the
    # thing that has to be edited for it.
    assert snap._next_version({manifest["version"] for manifest in existing.values()}) == (
        "v%03d" % (len(directories) + 1)
    )

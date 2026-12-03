"""A13 must compare a bundle's declared inventory with what it actually holds.

``manifest["files"]`` restates ``version_snapshot.BUNDLE_FILES`` -- the six
artifacts every vNNN ships -- and nothing compared it with the directory.  Only
manifest.json, ledger.jsonl and metrics.csv have readers of their own, so a
bundle could lose README.md, trend.json or dashboard.html, or declare a name
that was never written, and every arm above stayed green: the index would list a
complete-looking release whose documentation and trend payload are gone.

The declaration is compared as a set (the writer emits its own order) and the
directory must hold exactly those six names.  All eleven archived bundles pass,
so this arm adds a verdict without moving any existing one.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402

VERSIONS = ROOT / "benchmarks" / "results" / "versions"


def _bundle(tmp_path: Path, files=None) -> tuple[dict, Path]:
    """A bundle directory holding exactly ``files`` (default: all six)."""
    names = list(ce.A13_BUNDLE_FILES) if files is None else files
    d = tmp_path / "v001"
    d.mkdir()
    for name in names:
        (d / name).write_text("x")
    manifest = {"files": list(names)}
    return manifest, d


def _problems(manifest, d) -> list[str]:
    return ce._a13_bundle_files(manifest, d)


def test_a_complete_bundle_has_no_problems(tmp_path):
    manifest, d = _bundle(tmp_path)

    assert _problems(manifest, d) == []


def test_the_writers_order_is_not_a_problem(tmp_path):
    manifest, d = _bundle(tmp_path)
    manifest["files"] = list(reversed(manifest["files"]))

    assert _problems(manifest, d) == []


def test_a_bundle_missing_a_documented_file_is_named(tmp_path):
    manifest, d = _bundle(tmp_path)
    (d / "README.md").unlink()

    problems = _problems(manifest, d)

    assert any("missing" in p and "README.md" in p for p in problems), problems


def test_a_declared_name_that_is_not_a_bundle_artifact_is_named(tmp_path):
    manifest, d = _bundle(tmp_path)
    manifest["files"] = list(manifest["files"]) + ["report.pdf"]

    problems = _problems(manifest, d)

    assert any("report.pdf" in p for p in problems), problems


def test_an_undeclared_file_in_the_directory_is_named(tmp_path):
    manifest, d = _bundle(tmp_path)
    (d / "notes.txt").write_text("x")

    problems = _problems(manifest, d)

    assert any("notes.txt" in p for p in problems), problems


def test_a_dropped_declaration_is_named(tmp_path):
    manifest, d = _bundle(tmp_path)
    manifest["files"] = [x for x in manifest["files"] if x != "dashboard.html"]
    (d / "dashboard.html").unlink()

    problems = _problems(manifest, d)

    assert any("omits" in p and "dashboard.html" in p for p in problems), problems


def test_a_missing_file_list_is_a_problem(tmp_path):
    manifest, d = _bundle(tmp_path)
    manifest.pop("files")

    assert _problems(manifest, d) != []


def test_every_frozen_bundle_holds_exactly_what_it_declares():
    blamed = []
    for manifest_path in sorted(VERSIONS.glob("v*/manifest.json")):
        d = manifest_path.parent
        manifest = json.loads(manifest_path.read_text())
        if _problems(manifest, d):
            blamed.append(d.name)

    assert blamed == [], blamed

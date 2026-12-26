"""A version bundle must freeze the ledger file the cycle actually came from.

``snapshot(ledger_dir=...)`` -- and the ``--ledger-dir`` flag -- let the tool run
against any ledger tree, but the evidence copier used to glob the module default
``benchmarks/ledger``.  Two failure modes followed, both reproduced here:

* a cycle loaded from a foreign tree whose run id also exists in the default
  tree froze the *default* file while the manifest claimed the run it was told
  to snapshot, and
* a cycle with no default-tree counterpart froze a re-serialization of the
  in-memory cycle (exit 0), although ``ledger.jsonl`` is documented as the raw
  entry "byte-for-byte".

Bundles are immutable, so a wrong or invented ``ledger.jsonl`` is permanent
misattribution of the evidence that justified a merge.  These tests pin the
three properties that prevent it: the copy is the requested file, the manifest
names the requested file, and a missing file is a hard error instead of a
fabricated one.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks import make_dashboard as dash  # noqa: E402
from scripts import version_snapshot as snap  # noqa: E402

ACCEPTED_ROW = ROOT / "benchmarks" / "ledger" / "172002.json"


def _row(**overrides) -> dict:
    row = json.loads(ACCEPTED_ROW.read_text())
    row.update(overrides)
    return row


def _ledger_dir(tmp_path: Path, rows: dict[str, dict]) -> Path:
    ledger = tmp_path / "ledger"
    ledger.mkdir()
    for name, row in rows.items():
        (ledger / f"{name}.json").write_text(json.dumps(row, indent=1))
    return ledger


def _snapshot(ledger: Path, tmp_path: Path) -> dict:
    return snap.snapshot(ledger_dir=ledger, versions_dir=tmp_path / "versions", latest_only=False)


# --------------------------------------------------------------------------- #
# the copy is the file the cycle came from
# --------------------------------------------------------------------------- #


def test_bundle_copies_the_requested_ledger_not_the_default_tree(tmp_path):
    """Same run id and filename in both trees, different content: the foreign one wins."""
    foreign = _row(agent="EXTERNAL-LEDGER-MARKER")
    assert b"EXTERNAL-LEDGER-MARKER" not in ACCEPTED_ROW.read_bytes(), "fixture must differ"
    ledger = _ledger_dir(tmp_path, {"172002": foreign})
    source = ledger / "172002.json"

    result = _snapshot(ledger, tmp_path)

    assert [c["run_id"] for c in result["created"]] == ["172002"]
    frozen = tmp_path / "versions" / "v001" / "ledger.jsonl"
    assert frozen.read_bytes() == source.read_bytes(), "evidence must be the requested file"
    assert b"EXTERNAL-LEDGER-MARKER" in frozen.read_bytes()
    manifest = json.loads((tmp_path / "versions" / "v001" / "manifest.json").read_text())
    assert manifest["ledger_entry"] == str(source)
    assert manifest["ledger_entry"] != "benchmarks/ledger/172002.json"


def test_run_id_without_a_default_counterpart_is_frozen_from_its_own_file(tmp_path):
    """No default-tree file exists for this run: the old code fabricated one."""
    ledger = _ledger_dir(tmp_path, {"999536": _row(run_id="999536")})
    source = ledger / "999536.json"

    result = _snapshot(ledger, tmp_path)

    assert [c["run_id"] for c in result["created"]] == ["999536"]
    frozen = tmp_path / "versions" / "v001" / "ledger.jsonl"
    assert frozen.read_bytes() == source.read_bytes()
    manifest = json.loads((tmp_path / "versions" / "v001" / "manifest.json").read_text())
    assert manifest["ledger_entry"] == str(source)


# --------------------------------------------------------------------------- #
# a missing file is an error, not an invention
# --------------------------------------------------------------------------- #


def test_missing_evidence_fails_closed_and_writes_no_bundle(tmp_path):
    """A row whose run id does not match its filename cannot be frozen."""
    ledger = _ledger_dir(tmp_path, {"777536": _row(run_id="888536")})
    versions = tmp_path / "versions"
    versions.mkdir()

    with pytest.raises(FileNotFoundError) as caught:
        snap.snapshot(ledger_dir=ledger, versions_dir=versions, latest_only=False)

    message = str(caught.value)
    assert "888536" in message and "refusing" in message
    assert not [p for p in versions.iterdir() if p.name.startswith("v")], (
        "a failed bundle must not be left on disk as if it were frozen"
    )


def test_build_bundle_rejects_evidence_that_is_absent(tmp_path):
    """The guard sits in build_bundle, so a direct caller cannot bypass it either."""
    ledger = _ledger_dir(tmp_path, {"172002": _row()})
    cycle = next(c for c in dash.load_cycles(ledger) if c["accepted"])
    versions = tmp_path / "versions"
    versions.mkdir()

    with pytest.raises(FileNotFoundError):
        snap.build_bundle(cycle, [cycle], "v001", versions, tmp_path / "elsewhere")
    assert not (versions / "v001" / "manifest.json").exists()


# --------------------------------------------------------------------------- #
# the manifest path stays reviewable, and the binding stays exact
# --------------------------------------------------------------------------- #


def test_ledger_entry_is_repo_relative_inside_the_checkout():
    assert snap._ledger_entry("172002", dash.LEDGER) == "benchmarks/ledger/172002.json"


def test_binding_is_by_exact_stem_not_substring(tmp_path):
    """A run id that is a prefix of another must not borrow its file."""
    ledger = _ledger_dir(tmp_path, {"172002-late": _row()})

    assert snap._ledger_path("172002", ledger) is None
    assert snap._ledger_path("172002-late", ledger) == ledger / "172002-late.json"

    (ledger / "172002.json").write_text(json.dumps(_row(), indent=1))
    assert snap._ledger_path("172002", ledger) == ledger / "172002.json"


def test_every_archive_row_binds_to_its_own_filename():
    """Blast radius on the committed archive: 0 rows change, all stems are run ids."""
    paths = sorted(dash.LEDGER.glob("*.json"))
    assert paths, "the archive must be present for this to mean anything"
    for path in paths:
        run_id = str(json.loads(path.read_text()).get("run_id") or "")
        assert run_id and path.stem == run_id, f"{path.name} is not bound by stem"
        assert snap._ledger_path(run_id, dash.LEDGER) == path


# --------------------------------------------------------------------------- #
# the manifest inherits the ledger's provenance fields, not empty defaults
# --------------------------------------------------------------------------- #


def test_manifest_records_the_agent_the_ledger_row_names(tmp_path):
    """``agent`` must come from the row, not from a ``.get()`` default.

    ``snapshot`` built the manifest with ``cycle.get("agent") or ""``, but the
    flat record it is handed comes from ``make_dashboard.load_cycles``, which
    carried ``proposal_id``/``branch``/``reason`` and simply never had an
    ``agent`` key.  A cycle that recorded ``"agent": "agent1"`` therefore froze
    ``agent: ""`` into an immutable bundle -- silently, at exit 0, for every
    one of the eleven bundles shipped before this test existed.
    """
    row = _row(run_id="153003", agent="agent1")
    ledger = _ledger_dir(tmp_path, {"153003": row})

    _snapshot(ledger, tmp_path)

    manifest = json.loads((tmp_path / "versions" / "v001" / "manifest.json").read_text())
    assert manifest["agent"] == "agent1", "the manifest must not default a field the row has"
    assert manifest["proposal_id"] == row.get("proposal_id") or ""

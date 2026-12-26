"""``update_index`` rebuilds its own derived catalogue instead of dying on it.

``versions/index.json`` is *derived*: every field in it comes from the
``vNNN/manifest.json`` files that ``update_index`` already reads.  Its
incremental-write shortcut still calls ``previous.items()`` on whatever the
file parses to, guarded only by ``except json.JSONDecodeError``::

    previous = json.loads(path.read_text())
    except json.JSONDecodeError

so a syntactically valid but non-object catalogue (``[]``/``"v001"``/``null``/
``3``/``true``) raises ``AttributeError: 'list' object has no attribute
'items'``.  That is the *first* thing a writing run reaches, because
``prelease_publish.py`` step 1 spawns ``version_snapshot.py --latest`` before
its summary, and the traceback names no file.

Since the manifests are the source of truth, the repair is to rebuild: a
catalogue that is not an object carries nothing worth preserving, and the
rebuild is byte-identical to what a healthy run writes.  A file this writer
cannot even *read* is left alone: healing it would need a write it also cannot
do, and naming that read is the publish summary's job.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import version_snapshot as vs  # noqa: E402

NON_OBJECTS = [[], "v001", None, 3, True]

MANIFEST = {
    "version": "v001",
    "run_id": "062311",
    "created_at": "2026-12-12T06:23:11+0800",
    "cycle": None,
    "perf_index": 1.0,
    "cumulative": 1.0,
    "candidate_sha": "0" * 40,
    "proposal_id": "062311-lane7-index-catalogue-non-object",
    "cases": None,
}


@pytest.mark.parametrize("payload", NON_OBJECTS)
def test_a_non_object_catalogue_is_rebuilt_from_the_manifests(tmp_path, payload):
    index = tmp_path / "index.json"
    index.write_text(json.dumps(payload))

    rebuilt = vs.update_index(tmp_path, [MANIFEST])

    assert rebuilt["count"] == 1
    assert rebuilt["latest"] == "v001"
    on_disk = json.loads(index.read_text())
    assert isinstance(on_disk, dict), "the healing write must leave an object behind"
    assert on_disk["latest"] == "v001"
    assert on_disk["versions"] == rebuilt["versions"]


def test_the_rebuild_is_idempotent(tmp_path):
    """The second run finds its own output and must not dirty the tree again."""
    index = tmp_path / "index.json"
    index.write_text(json.dumps([]))

    first = vs.update_index(tmp_path, [MANIFEST])
    written = index.read_text()
    second = vs.update_index(tmp_path, [MANIFEST])

    assert second["versions"] == first["versions"]
    assert index.read_text() == written, "an unchanged catalogue must not be rewritten"


def test_a_healthy_catalogue_is_returned_without_a_write(tmp_path):
    """Unchanged behaviour for the tree we ship: equal payload -> no write at all."""
    index = tmp_path / "index.json"
    index.write_text(json.dumps({"schema_version": 1, "updated_at": "x", "none": True}))
    # Build the payload the function would derive, then let it find it on disk.
    derived = vs.update_index(tmp_path, [])
    expected = dict(derived)
    expected["updated_at"] = "2026-12-12T06:23:11+0800"
    index.write_text(json.dumps(expected))
    before = index.read_text()

    returned = vs.update_index(tmp_path, [])

    assert returned["updated_at"] == "2026-12-12T06:23:11+0800", "a matching catalogue is returned as-is"
    assert index.read_text() == before, "a matching catalogue must not be rewritten"

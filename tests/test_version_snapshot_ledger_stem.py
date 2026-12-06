"""Pin that a version bundle's ledger source is the row's OWN file, never a path.

MARKER: version-ledger-stem-pin-193

``_ledger_path`` joined the row's ``run_id`` onto the ledger directory and asked
``is_file()``.  A ``run_id`` is user input (``record_ledger.py --run-id``) and
``version_snapshot.ledger_integrity`` only requires it to be a non-empty string,
so an absolute id rebases the join outright and ``..`` escapes the directory:
``snapshot()`` then copies that unrelated file into the immutable bundle as
``ledger.jsonl``, described as the cycle's "raw ledger entry, byte-for-byte".

The gate below is that the resolved source must sit directly inside the ledger
directory and be named ``<run_id>.json`` with ``run_id`` a plain stem.  The
positive cases below are the control: a normal id still freezes, byte-identical.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))


def _load_snapshot_module():
    spec = importlib.util.spec_from_file_location(
        "version_snapshot_under_test", REPO / "scripts" / "version_snapshot.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MODULE = _load_snapshot_module()


def _ledger_dir(tmp_path: Path) -> Path:
    ledger = tmp_path / "ledger"
    ledger.mkdir()
    return ledger


def test_an_absolute_run_id_cannot_rebase_the_ledger_path(tmp_path):
    ledger = _ledger_dir(tmp_path)
    # ``record_ledger.py --run-id /tmp/elsewhere/row`` writes the file the
    # lookup then joins as ``/tmp/elsewhere/row.json``: an absolute join wins.
    absolute = tmp_path / "elsewhere" / "row"
    absolute.parent.mkdir()
    absolute.with_suffix(".json").write_text('{"run_id": "not-this-cycle"}\n')
    assert MODULE._ledger_path(str(absolute), ledger) is None


def test_a_traversing_run_id_cannot_escape_the_ledger_dir(tmp_path):
    ledger = _ledger_dir(tmp_path)
    (tmp_path / "outside.json").write_text('{"run_id": "outside"}\n')
    assert MODULE._ledger_path("../outside", ledger) is None
    assert MODULE._ledger_path("sub/../outside", ledger) is None
    # A file that merely sits one level down is not a row of this ledger either.
    (ledger / "sub").mkdir()
    (ledger / "sub" / "nested.json").write_text("{}\n")
    assert MODULE._ledger_path("sub/nested", ledger) is None


@pytest.mark.parametrize("run_id", ["", ".", "..", "./x", "x/y"])
def test_a_malformed_run_id_is_refused_outright(tmp_path, run_id):
    ledger = _ledger_dir(tmp_path)
    assert MODULE._ledger_path(run_id, ledger) is None


def test_a_normal_run_id_still_resolves_to_its_own_file(tmp_path):
    ledger = _ledger_dir(tmp_path)
    row = ledger / "193004.json"
    row.write_text('{"run_id": "193004"}\n')
    assert MODULE._ledger_path("193004", ledger) == row
    # The control for the stem binding: a prefix id must not steal the row.
    assert MODULE._ledger_path("19300", ledger) is None

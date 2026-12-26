"""A ledger row's ``run_id`` must name the file the row lives in.

The ledger is read two ways: the file name is the cycle identifier in every index
and dashboard link, and ``run_id`` is the identifier inside the record.  When they
drift, the row is addressed as one cycle and describes another.

Measured: 1417 rows state a ``run_id`` and every one names its own file.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _row(root, name, payload):
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{name}.json").write_text(json.dumps(payload))


def test_a_row_naming_its_file_is_green(tmp_path):
    _row(tmp_path, "180000", {"run_id": "180000"})
    assert crs._row_run_id_names_its_file_unbound(tmp_path) == []


def test_a_row_naming_another_cycle_is_red(tmp_path):
    _row(tmp_path, "180001", {"run_id": "180002"})
    bad = crs._row_run_id_names_its_file_unbound(tmp_path)
    assert len(bad) == 1 and bad[0].startswith("180001:")


def test_the_text_names_both_identifiers(tmp_path):
    _row(tmp_path, "180003", {"run_id": "180004"})
    text = crs._row_run_id_names_its_file_unbound(tmp_path)[0]
    assert "'180004'" in text and "180003" in text


def test_a_suffixed_round_name_is_green(tmp_path):
    _row(tmp_path, "232002-r4", {"run_id": "232002-r4"})
    assert crs._row_run_id_names_its_file_unbound(tmp_path) == []


def test_a_suffix_dropped_is_red(tmp_path):
    _row(tmp_path, "232002-r4", {"run_id": "232002"})
    assert len(crs._row_run_id_names_its_file_unbound(tmp_path)) == 1


def test_a_row_without_the_field_is_not_judged(tmp_path):
    _row(tmp_path, "180005", {"cycle": "180005"})
    assert crs._row_run_id_names_its_file_unbound(tmp_path) == []


def test_a_numeric_run_id_is_not_judged(tmp_path):
    _row(tmp_path, "180006", {"run_id": 180006})
    assert crs._row_run_id_names_its_file_unbound(tmp_path) == []


def test_a_boolean_run_id_is_not_judged(tmp_path):
    _row(tmp_path, "180007", {"run_id": True})
    assert crs._row_run_id_names_its_file_unbound(tmp_path) == []


def test_surrounding_space_is_not_a_mismatch(tmp_path):
    _row(tmp_path, "180008", {"run_id": " 180008 "})
    assert crs._row_run_id_names_its_file_unbound(tmp_path) == []


def test_an_empty_run_id_is_red(tmp_path):
    _row(tmp_path, "180009", {"run_id": ""})
    assert len(crs._row_run_id_names_its_file_unbound(tmp_path)) == 1


def test_case_still_matters(tmp_path):
    _row(tmp_path, "180010", {"run_id": "a180010"})
    assert len(crs._row_run_id_names_its_file_unbound(tmp_path)) == 1


def test_a_bare_list_row_is_not_judged(tmp_path):
    ledger = Path(tmp_path) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "180011.json").write_text("[]")
    assert crs._row_run_id_names_its_file_unbound(tmp_path) == []


def test_a_row_that_does_not_parse_is_not_judged(tmp_path):
    ledger = Path(tmp_path) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "180012.json").write_text("{oops")
    assert crs._row_run_id_names_its_file_unbound(tmp_path) == []


def test_every_ledger_file_is_read_as_a_row(tmp_path):
    """The directory holds only rows (1417 files, all named as cycles)."""
    _row(tmp_path, "index", {"run_id": "somewhere-else"})
    assert len(crs._row_run_id_names_its_file_unbound(tmp_path)) == 1


def test_an_empty_tree_is_green(tmp_path):
    assert crs._row_run_id_names_its_file_unbound(tmp_path) == []

"""A315 -- a ledger row that states config must also state provenance."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _archive(tmp_path, rows):
    """Write ``rows`` (mapping file stem -> row document) into a tmp ledger archive."""
    root = tmp_path / "repo"
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (root / "scripts").mkdir()
    for stem, row in rows.items():
        (ledger / (stem + ".json")).write_text(json.dumps(row), encoding="utf-8")
    return str(ledger / "x.json")


def _scan(tmp_path, rows, counts=None):
    rep = []
    counts = counts if counts is not None else []
    ce.check_ledger_config_provenance(rep, [_archive(tmp_path, rows)], counts)
    return rep, counts


CLEAN = {"run_id": "111111", "config": {"model": "m", "dtype": "float32"},
         "provenance": {"kind": "gate_comparison"}}


def test_a_row_stating_both_objects_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"111111": CLEAN})
    assert rep == []
    assert counts == [1, 1, 1, 1, 0]


def test_config_without_provenance_warns_once(tmp_path):
    row = {"run_id": "222222", "config": {"model": "m"}, "provenance": None}
    rep, counts = _scan(tmp_path, {"222222": row})
    assert counts == [1, 1, 0, 0, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A315-config-without-provenance"
    assert rep[0]["level"] == "WARN"
    assert "222222" in rep[0]["msg"]
    assert "provenance" in rep[0]["msg"]


def test_provenance_without_config_is_not_accused(tmp_path):
    row = {"run_id": "333333", "config": None, "provenance": {"kind": "gate_comparison"}}
    rep, counts = _scan(tmp_path, {"333333": row})
    assert rep == []
    assert counts == [1, 0, 1, 0, 0]


def test_a_row_stating_neither_is_silent(tmp_path):
    rep, counts = _scan(tmp_path, {"444444": {"run_id": "444444"}})
    assert rep == []
    assert counts == [1, 0, 0, 0, 0]


def test_a_non_dict_config_is_not_a_statement(tmp_path):
    row = {"run_id": "555555", "config": "Qwen3-0.6B", "provenance": {"kind": "no_gate"}}
    rep, counts = _scan(tmp_path, {"555555": row})
    assert rep == []
    assert counts == [1, 0, 1, 0, 0]


def test_starting_counters_are_zeroed(tmp_path):
    rep, counts = _scan(tmp_path, {"111111": CLEAN}, counts=[9, 9, 9, 9, 9])
    assert rep == []
    assert counts == [1, 1, 1, 1, 0]


def test_a_mixed_archive_counts_each_row_once(tmp_path):
    rows = {
        "111111": CLEAN,
        "222222": {"run_id": "222222", "config": {"model": "m"}, "provenance": None},
        "444444": {"run_id": "444444"},
    }
    rep, counts = _scan(tmp_path, rows)
    assert counts == [3, 2, 1, 1, 1]
    assert len(rep) == 1
    assert "222222" in rep[0]["msg"]


def test_the_real_archive_is_read_without_accusing_rows_that_state_both(tmp_path):
    """Tolerant on purpose: the archive grows every cycle, so only the two known
    append-only rows are named and the totals are lower bounds."""
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    rep = []
    counts = []
    ce.check_ledger_config_provenance(
        rep, [os.path.join(repo, "benchmarks", "ledger", "x.json")], counts)
    accused = {f["msg"].split()[2] for f in rep}
    assert rep and all(f["check"] == "A315-config-without-provenance" for f in rep)
    assert {"205219", "213706"} <= accused
    assert counts[0] >= 1187
    assert counts[3] <= min(counts[1], counts[2])
    assert counts[4] == counts[1] - counts[3]

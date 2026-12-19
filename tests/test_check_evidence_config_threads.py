"""A316 -- a ledger row whose config.threads is present must state a positive integer."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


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
    ce.check_ledger_config_threads(rep, [_archive(tmp_path, rows)], counts)
    return rep, counts


def _row(stem, **config):
    return {"run_id": stem, "config": config or None}


def test_eight_threads_is_clean_and_counted(tmp_path):
    rep, counts = _scan(tmp_path, {"111111": _row("111111", threads=8)})
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_true_is_rejected_before_the_int_test(tmp_path):
    # bool is an int subclass, so an isinstance(t, int) check alone would accept it.
    rep, counts = _scan(tmp_path, {"222222": _row("222222", threads=True)})
    assert len(rep) == 1
    assert rep[0]["check"] == "A316-config-threads-positive-int"
    assert rep[0]["level"] == "WARN"
    assert rep[0]["cycle"] == "ledger"
    assert "222222" in rep[0]["msg"]
    assert "true" in rep[0]["msg"]
    assert counts == [1, 1, 0, 1]


def test_false_is_rejected_even_though_it_is_falsy(tmp_path):
    rep, counts = _scan(tmp_path, {"333333": _row("333333", threads=False)})
    assert len(rep) == 1
    assert "false" in rep[0]["msg"]
    assert counts == [1, 1, 0, 1]


def test_zero_is_rejected(tmp_path):
    rep, counts = _scan(tmp_path, {"444444": _row("444444", threads=0)})
    assert len(rep) == 1
    assert "0" in rep[0]["msg"]
    assert counts == [1, 1, 0, 1]


def test_negative_is_rejected(tmp_path):
    rep, counts = _scan(tmp_path, {"555555": _row("555555", threads=-1)})
    assert len(rep) == 1
    assert "-1" in rep[0]["msg"]
    assert counts == [1, 1, 0, 1]


def test_a_string_digit_is_not_a_thread_count(tmp_path):
    rep, counts = _scan(tmp_path, {"666666": _row("666666", threads="8")})
    assert len(rep) == 1
    assert '"8"' in rep[0]["msg"] or "'8'" in rep[0]["msg"]
    assert counts == [1, 1, 0, 1]


def test_a_float_is_type_drift_not_a_value(tmp_path):
    rep, counts = _scan(tmp_path, {"777777": _row("777777", threads=8.0)})
    assert len(rep) == 1
    assert "8.0" in rep[0]["msg"]
    assert counts == [1, 1, 0, 1]


def test_an_absent_threads_key_is_legal(tmp_path):
    # v001-v007 rows fall back to eight threads when the field is absent; that is a separate
    # contract question (laneE), not a row that states a bad thread count.
    rep, counts = _scan(tmp_path, {"888888": _row("888888")})
    assert rep == []
    assert counts == [1, 0, 0, 0]


def test_a_row_without_a_config_object_is_silent(tmp_path):
    rep, counts = _scan(tmp_path, {"999999": {"run_id": "999999"}})
    assert rep == []
    assert counts == [1, 0, 0, 0]


def test_a_non_dict_config_is_not_a_statement(tmp_path):
    # A315's rule: a config that is not a dict states nothing, so it cannot state a bad thread
    # count either; accusing it would double-report one row across two arms.
    rep, counts = _scan(tmp_path, {"101010": {"run_id": "101010", "config": "eight"}})
    assert rep == []
    assert counts == [1, 0, 0, 0]


def test_other_positive_integers_are_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"121212": _row("121212", threads=1, model="m")})
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_stale_counters_are_zeroed(tmp_path):
    stale = [9, 9, 9, 9]
    rep, counts = _scan(tmp_path, {"131313": _row("131313", threads=8)}, stale)
    assert counts is stale
    assert counts == [1, 1, 1, 0]
    assert rep == []


def test_a_mixed_archive_counts_each_row_once(tmp_path):
    rows = {
        "141414": _row("141414", threads=8),
        "151515": _row("151515", threads=True),
        "161616": {"run_id": "161616"},
    }
    rep, counts = _scan(tmp_path, rows)
    assert counts == [3, 2, 1, 1]
    assert len(rep) == 1
    assert "151515" in rep[0]["msg"]
    assert "141414" not in rep[0]["msg"]


def test_the_real_archive_states_only_positive_integers():
    rep = []
    counts = []
    ce.check_ledger_config_threads(rep, [os.path.join(REPO, "benchmarks", "ledger", "x.json")], counts)
    assert rep == []
    assert counts[0] >= 1195
    # Every row that states threads states a good one today; the lower bound tolerates future
    # rows and the equality asserts the current archive has no exceptions to the rule.
    assert counts[1] == counts[2]
    assert counts[3] == 0

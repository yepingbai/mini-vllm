"""A *stated* thread count is judged raw: the writer refuses what the row cannot mean.

Cycle 232842 taught ``_freeze_preconditions`` to refuse a contract whose threads is
not a positive integer, and 073056's A316 taught the reader (`check_evidence.py`) to
WARN when a ledger row states ``config.threads`` as anything but a non-bool positive
int.  Both were looking at a value the writer had already laundered: ``_contract()``
ran ``_num(config["threads"])`` and then ``int(...)``, so ``"abc"``, ``""`` and
``None`` became 8, ``"8"`` and ``8.0`` became 8, and ``True`` became 1 -- all before
the positivity check saw anything.  A bundle could therefore state a thread count its
row never stated, and a version directory is never rewritten.

These tests pin the write side to the read side's predicate, and pin the two paths
that must keep working: an absent key still falls back to the literal 8 (the seven
legacy rows v001-v007 have no ``config`` at all), and every one of the 71 real rows
that states a thread count still freezes.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import version_snapshot as snap  # noqa: E402

LEDGER = ROOT / "benchmarks" / "ledger"
RECORDED = "172002"


def _row(run_id: str = RECORDED) -> dict:
    row = json.loads((LEDGER / f"{RECORDED}.json").read_text())
    row.update({"run_id": run_id})
    return row


def _row_with_config(threads, run_id: str = "999001") -> dict:
    row = {"run_id": run_id, "created_at": "2026-12-12T12:00:00+0800"}
    row["config"] = {"device": "cpu", "dtype": "float32", "threads": threads}
    return row


def _contract_for(row: dict):
    return snap._contract(row)


def _write_ledger(tmp_path: Path, *rows: dict) -> Path:
    ledger = tmp_path / "ledger"
    ledger.mkdir(exist_ok=True)
    for row in rows:
        (ledger / f"{row['run_id']}.json").write_text(json.dumps(row, indent=1))
    return ledger


def _versions(tmp_path: Path) -> list[Path]:
    base = tmp_path / "versions"
    return sorted(base.glob("v*")) if base.exists() else []


def _staging(tmp_path: Path) -> list[Path]:
    base = tmp_path / "versions"
    return sorted(base.glob(".tmp-*")) if base.exists() else []


# --------------------------------------------------------------------------- #
# a stated value that is not a positive int is refused, whatever its shape
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("raw", ["abc", "", " 8 ", "8"])
def test_a_text_thread_count_is_refused(raw):
    with pytest.raises(snap.BundleError) as excinfo:
        _contract_for(_row_with_config(raw))
    message = str(excinfo.value)
    assert f"threads={raw!r}" in message
    assert "not a positive integer" in message
    assert "999001" in message


@pytest.mark.parametrize("raw", [8.0, 0.5])
def test_a_float_thread_count_is_refused(raw):
    with pytest.raises(snap.BundleError) as excinfo:
        _contract_for(_row_with_config(raw))
    assert f"threads={raw!r}" in str(excinfo.value)


def test_a_null_thread_count_is_refused():
    with pytest.raises(snap.BundleError) as excinfo:
        _contract_for(_row_with_config(None))
    assert "threads=None" in str(excinfo.value)


@pytest.mark.parametrize("raw", [True, False])
def test_a_boolean_thread_count_is_refused_before_the_int_check(raw):
    # ``True`` is an ``int`` and ``True == 1``: a predicate that tests int-ness
    # first would accept it.  ``_num()`` used to turn ``True`` into 1, so this is
    # the path that used to freeze a count of 1 for a row that stated a boolean.
    with pytest.raises(snap.BundleError) as excinfo:
        _contract_for(_row_with_config(raw))
    assert f"threads={raw!r}" in str(excinfo.value)
    assert "not a positive integer" in str(excinfo.value)


@pytest.mark.parametrize("raw", [0, -1, -8])
def test_a_non_positive_thread_count_is_refused(raw):
    with pytest.raises(snap.BundleError) as excinfo:
        _contract_for(_row_with_config(raw))
    assert f"threads={raw!r}" in str(excinfo.value)


# --------------------------------------------------------------------------- #
# the paths that must keep working: absent, not-a-dict, and a real count
# --------------------------------------------------------------------------- #


def test_an_absent_threads_key_still_freezes_the_literal():
    row = {"run_id": "999002", "config": {"device": "cpu", "dtype": "float32"}}
    assert _contract_for(row)["threads"] == 8


def test_a_config_that_is_not_a_dict_is_not_a_statement():
    row = {"run_id": "999003", "config": "cpu,8 threads"}
    assert _contract_for(row)["threads"] == 8
    assert _contract_for({"run_id": "999004"})["threads"] == 8


def test_a_valid_count_is_copied_verbatim():
    assert _contract_for(_row_with_config(4))["threads"] == 4
    assert _contract_for(_row_with_config(8))["threads"] == 8


# --------------------------------------------------------------------------- #
# the refusal is write-free: it happens before any version directory exists
# --------------------------------------------------------------------------- #


def test_a_bad_stated_count_leaves_no_version_and_no_staging(tmp_path):
    row = _row(run_id="999005")
    row["config"] = dict(row["config"], threads="8")
    ledger = _write_ledger(tmp_path, row)

    with pytest.raises(snap.BundleError) as excinfo:
        snap.snapshot(ledger_dir=ledger, versions_dir=tmp_path / "versions")

    assert "threads='8'" in str(excinfo.value)
    assert _versions(tmp_path) == []
    assert _staging(tmp_path) == []


# --------------------------------------------------------------------------- #
# the real archive: nothing legitimate is refused, nothing legitimate changes
# --------------------------------------------------------------------------- #


def test_every_real_ledger_row_still_contracts_to_a_positive_integer():
    stating, lacking, refused = 0, 0, []
    for path in sorted(LEDGER.glob("*.json")):
        row = json.loads(path.read_text())
        config = row.get("config") if isinstance(row.get("config"), dict) else {}
        if "threads" not in config:
            lacking += 1
        else:
            stating += 1
        try:
            threads = snap._contract(row)["threads"]
        except snap.BundleError as exc:  # pragma: no cover - would fail the bound
            refused.append((path.name, str(exc)))
            continue
        assert isinstance(threads, int) and not isinstance(threads, bool), path.name
        assert threads > 0, path.name
        if "threads" in config:
            assert threads == config["threads"], path.name

    assert refused == []
    assert stating >= 71, stating
    assert stating + lacking == len(list(LEDGER.glob("*.json")))

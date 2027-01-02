"""A ledger row's notes must cite checker arms the file declares."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._a_row_notes_name_an_arm_the_checker_holds_unbound

#: A name the file declares: the arm this round grew.
REAL = "_a_metrics_square_names_the_cases_it_measures_unbound"
#: A name no round ever declared.
FAKE = "_no_such_arm_was_ever_written_unbound"
#: The name the two grandfathered arm-index rows cite.
RENAMED = "_the_arm_index_line_is_where_that_arm_is_declared_unbound"


def _ledger(tmp_path):
    path = tmp_path / "benchmarks" / "ledger"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _row(tmp_path, notes, run="223700", body=None):
    path = _ledger(tmp_path) / f"{run}.json"
    doc = body if body is not None else {"run_id": run, "notes": notes}
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def test_no_ledger_directory_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_a_row_without_notes_is_silent(tmp_path):
    _row(tmp_path, None, body={"run_id": "223700"})
    assert ARM(tmp_path) == []


def test_notes_that_are_not_text_are_silent(tmp_path):
    _row(tmp_path, [REAL, FAKE])
    assert ARM(tmp_path) == []


def test_notes_that_quote_no_arm_are_silent(tmp_path):
    _row(tmp_path, "a read-only round: nothing on the timed path moved")
    assert ARM(tmp_path) == []


def test_notes_quoting_a_declared_arm_are_silent(tmp_path):
    _row(tmp_path, f"新臂 `{REAL}`：方阵必须点名三个 case。")
    assert ARM(tmp_path) == []


def test_notes_quoting_an_undeclared_arm_are_a_break(tmp_path):
    _row(tmp_path, f"新臂 `{FAKE}`：方阵必须点名三个 case。")
    bad = ARM(tmp_path)
    assert len(bad) == 1
    assert FAKE in bad[0]


def test_a_backticked_and_a_bare_name_are_judged_alike(tmp_path):
    _row(tmp_path, f"new arm {FAKE} landed")
    assert len(ARM(tmp_path)) == 1


def test_the_message_says_the_arm_is_not_there(tmp_path):
    _row(tmp_path, f"cites `{FAKE}`")
    assert "an arm that is not there" in ARM(tmp_path)[0]


def test_the_message_names_the_run_id_it_reads(tmp_path):
    _row(tmp_path, f"cites `{FAKE}`", run="223700")
    assert ARM(tmp_path)[0].startswith("223700: ")


def test_the_message_falls_back_to_the_file_stem(tmp_path):
    _row(tmp_path, f"cites `{FAKE}`", run="223700", body={"notes": f"cites `{FAKE}`"})
    assert ARM(tmp_path)[0].startswith("223700: ")


def test_the_first_grandfathered_row_is_silent(tmp_path):
    _row(tmp_path, f"cites `{FAKE}`", run="000137")
    assert ARM(tmp_path) == []


def test_the_second_grandfathered_row_is_silent(tmp_path):
    _row(tmp_path, f"cites `{RENAMED}`", run="211650")
    assert ARM(tmp_path) == []


def test_the_third_grandfathered_row_is_silent(tmp_path):
    _row(tmp_path, f"cites `{RENAMED}`", run="214859")
    assert ARM(tmp_path) == []


def test_a_row_beside_a_grandfathered_one_is_still_judged(tmp_path):
    _row(tmp_path, f"cites `{RENAMED}`", run="211651")
    bad = ARM(tmp_path)
    assert len(bad) == 1
    assert RENAMED in bad[0]


def test_two_undeclared_arms_are_named_in_one_message(tmp_path):
    _row(tmp_path, f"cites `{FAKE}` and `{RENAMED}`")
    bad = ARM(tmp_path)
    assert len(bad) == 1
    assert FAKE in bad[0] and RENAMED in bad[0]


def test_two_broken_rows_filing_two_messages(tmp_path):
    _row(tmp_path, f"cites `{FAKE}`", run="223700")
    _row(tmp_path, f"cites `{RENAMED}`", run="223701")
    assert len(ARM(tmp_path)) == 2


def test_an_unreadable_row_is_silent(tmp_path):
    path = _ledger(tmp_path) / "223700.json"
    path.write_text("{not json", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_near_miss_suffix_is_not_an_arm_name(tmp_path):
    _row(tmp_path, "cites `_no_such_arm_unboun` and `_no_such_arm_Unbound`")
    assert ARM(tmp_path) == []


def test_several_declared_arms_are_silent(tmp_path):
    _row(tmp_path, f"cites `{REAL}` and `_a_row_notes_name_an_arm_the_checker_holds_unbound`")
    assert ARM(tmp_path) == []

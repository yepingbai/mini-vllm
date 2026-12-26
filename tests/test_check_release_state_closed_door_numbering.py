"""Tests for the arm that the veto table's rows run 1..N without a gap.

``docs/CLOSED_DOORS.md`` numbers its rows so the prose can cite one by number; a
gap or repeat re-points those citations at another door.
"""

import importlib.util
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "check_release_state.py"
ARM = "_closed_door_rows_are_numbered_without_a_gap_unbound"

HEADER = "| # | 门 | 实测 | ceiling | 证据 |\n| --- | --- | --- | --- | --- |\n"


def _module():
    spec = importlib.util.spec_from_file_location("check_release_state_closed_door_numbering", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def arm(root) -> list[str]:
    return getattr(_module(), ARM)(Path(root))


def _page(root, *numbers):
    path = Path(root) / "docs" / "CLOSED_DOORS.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    body = "".join("| %s | d | m | c | e |\n" % n for n in numbers)
    path.write_text("# t\n\n" + HEADER + body, encoding="utf-8")
    return path


def test_an_archive_with_no_page_is_left_alone(tmp_path):
    assert arm(tmp_path) == []


def test_a_table_numbered_from_one_is_not_reported(tmp_path):
    _page(tmp_path, 1, 2, 3)
    assert arm(tmp_path) == []


def test_a_single_row_is_not_reported(tmp_path):
    _page(tmp_path, 1)
    assert arm(tmp_path) == []


def test_a_page_of_no_rows_is_not_reported(tmp_path):
    path = Path(tmp_path) / "docs" / "CLOSED_DOORS.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# t\n\n" + HEADER, encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_deleted_row_is_reported(tmp_path):
    _page(tmp_path, 1, 2, 4)
    assert len(arm(tmp_path)) == 1


def test_the_deleted_row_names_both_numbers(tmp_path):
    _page(tmp_path, 1, 2, 4)
    (finding,) = arm(tmp_path)
    assert "numbers a row 4 where" in finding
    assert "makes it 3" in finding


def test_a_repeated_number_is_reported(tmp_path):
    _page(tmp_path, 1, 2, 2)
    assert len(arm(tmp_path)) == 1


def test_a_table_starting_at_zero_is_reported(tmp_path):
    _page(tmp_path, 0, 1, 2)
    assert len(arm(tmp_path)) == 3


def test_a_table_starting_at_two_is_reported(tmp_path):
    _page(tmp_path, 2, 3)
    assert len(arm(tmp_path)) == 2


def test_a_reordered_pair_is_reported(tmp_path):
    _page(tmp_path, 1, 3, 2)
    assert len(arm(tmp_path)) == 2


def test_every_row_after_a_gap_is_reported(tmp_path):
    _page(tmp_path, 1, 3, 4, 5)
    assert len(arm(tmp_path)) == 3


def test_a_header_cell_is_not_a_row(tmp_path):
    _page(tmp_path, 1, 2)
    assert arm(tmp_path) == []


def test_a_prose_line_that_starts_with_a_pipe_is_not_a_row(tmp_path):
    path = Path(tmp_path) / "docs" / "CLOSED_DOORS.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# t\n\n" + HEADER + "| 1 | d | m | c | e |\n| not a number | x |\n", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_number_without_a_cell_edge_is_not_a_row(tmp_path):
    path = Path(tmp_path) / "docs" / "CLOSED_DOORS.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# t\n\n" + HEADER + "| 1 | d | m | c | e |\n 2 rows were vetoed\n", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_committed_table_is_numbered_from_one(tmp_path):
    root = Path(__file__).resolve().parents[1]
    assert arm(root) == []


def test_the_count_beside_the_table_is_the_row_count(tmp_path):
    root = Path(__file__).resolve().parents[1]
    import re
    page = (root / "docs" / "CLOSED_DOORS.md").read_text(encoding="utf-8")
    numbers = [int(m.group(1)) for line in page.splitlines() if (m := re.match(r"^\|\s*(\d+)\s*\|", line))]
    assert numbers == list(range(1, len(numbers) + 1))


def test_the_arm_is_wired_into_the_report():
    source = MODULE_PATH.read_text(encoding="utf-8")
    assert "bad_closed_door_rows = " + ARM + "(root)" in source
    assert '"the closed-door table\'s row numbers no longer run 1..N: "' in source

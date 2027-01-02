"""Every arm-index row holds the four cells its header declares."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._the_arm_index_rows_have_the_cells_the_header_declares_unbound

HEADER = "| # | line | arm | what it reads |\n| --- | --- | --- | --- |\n"


def _page(tmp_path, rows):
    docs = tmp_path / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    (docs / "CHECKER_ARM_INDEX.md").write_text(HEADER + "\n".join(rows) + "\n", encoding="utf-8")
    return tmp_path


def _row(number, line, note):
    return f"| {number} | {line} | `_arm_{number}_unbound` | {note} |"


def test_a_tree_with_no_page_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_a_page_with_only_a_header_is_silent(tmp_path):
    assert ARM(_page(tmp_path, [])) == []


def test_a_well_formed_row_is_silent(tmp_path):
    assert ARM(_page(tmp_path, [_row(1, 10, "a note")])) == []


def test_three_well_formed_rows_are_silent(tmp_path):
    rows = [_row(1, 10, "a"), _row(2, 40, "b"), _row(3, 90, "c")]
    assert ARM(_page(tmp_path, rows)) == []


def test_a_note_carrying_a_pipe_is_a_break(tmp_path):
    root = _page(tmp_path, [_row(1, 10, "a union `A | B`")])
    assert len(ARM(root)) == 1


def test_a_union_type_in_a_note_is_one_finding(tmp_path):
    root = _page(tmp_path, [_row(1, 10, "reads `Path | None`")])
    assert len(ARM(root)) == 1


def test_the_finding_names_the_page(tmp_path):
    root = _page(tmp_path, [_row(7, 10, "x | y")])
    assert "docs/CHECKER_ARM_INDEX.md" in ARM(root)[0]


def test_the_finding_names_the_arm_number(tmp_path):
    root = _page(tmp_path, [_row(7, 10, "x | y")])
    assert "arm #7" in ARM(root)[0]


def test_the_finding_states_the_cells_it_found(tmp_path):
    root = _page(tmp_path, [_row(7, 10, "x | y")])
    assert "5 cells" in ARM(root)[0]


def test_the_finding_names_the_four_declared_cells(tmp_path):
    root = _page(tmp_path, [_row(7, 10, "x | y")])
    assert "not the 4" in ARM(root)[0]


def test_the_finding_says_the_columns_shift(tmp_path):
    root = _page(tmp_path, [_row(7, 10, "x | y")])
    assert "the columns after it shift" in ARM(root)[0]


def test_a_note_with_two_pipes_is_still_one_finding(tmp_path):
    root = _page(tmp_path, [_row(1, 10, "a | b | c")])
    assert len(ARM(root)) == 1


def test_a_row_with_a_missing_cell_is_a_break(tmp_path):
    root = _page(tmp_path, ["| 1 | 10 | `_a_unbound` |"])
    assert len(ARM(root)) == 1


def test_a_row_with_a_trailing_empty_cell_is_a_break(tmp_path):
    root = _page(tmp_path, ["| 1 | 10 | `_a_unbound` | note | extra |"])
    assert len(ARM(root)) == 1


def test_a_blank_note_is_still_four_cells(tmp_path):
    assert ARM(_page(tmp_path, [_row(1, 10, " ")])) == []


def test_the_header_and_separator_are_not_rows(tmp_path):
    assert ARM(_page(tmp_path, [])) == []


def test_a_line_not_opening_with_a_number_is_not_a_row(tmp_path):
    root = _page(tmp_path, ["some | prose | with | pipes | here"])
    assert ARM(root) == []


def test_two_broken_rows_are_two_findings(tmp_path):
    root = _page(tmp_path, [_row(1, 10, "a | b"), _row(2, 40, "c")])
    assert len(ARM(root)) == 1


def test_a_page_that_is_not_a_table_is_silent(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "CHECKER_ARM_INDEX.md").write_text("# Checker arm index\n\nno table\n", encoding="utf-8")
    assert ARM(tmp_path) == []

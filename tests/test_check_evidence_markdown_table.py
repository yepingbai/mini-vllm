"""A308 -- a markdown table body row must have as many cells as its header."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

TABLE = "| a | b |\n| --- | --- |\n"


def _repo(tmp_path, files):
    root = tmp_path / "repo"
    (root / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return str(root / "benchmarks" / "ledger" / "x.json")


def _scan(tmp_path, files):
    rep = []
    counts = []
    ce.check_markdown_table(rep, [_repo(tmp_path, files)], counts)
    return rep, counts


def test_a_well_formed_row_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"docs/a.md": TABLE + "| 1 | 2 |\n"})
    assert counts == [1, 1, 0]
    assert rep == []


def test_an_extra_cell_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"docs/a.md": TABLE + "| 1 | 2 | 3 |\n"})
    assert counts == [1, 1, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A308-markdown-table"
    assert rep[0]["level"] == "WARN"
    assert rep[0]["line"] == ":3"


def test_an_escaped_pipe_does_not_split_a_cell(tmp_path):
    rep, counts = _scan(tmp_path, {"docs/a.md": TABLE + "| q\\|k | 2 |\n"})
    assert counts == [1, 1, 0]
    assert rep == []


def test_a_missing_cell_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"docs/a.md": TABLE + "| 1 |\n"})
    assert counts == [1, 1, 1]


def test_a_fenced_table_is_not_read(tmp_path):
    body = "```\n| a | b |\n| --- | --- |\n| 1 | 2 | 3 |\n```\n"
    rep, counts = _scan(tmp_path, {"docs/a.md": body})
    assert counts == [1, 0, 0]
    assert rep == []


def test_a_tilde_fence_is_not_read(tmp_path):
    body = "~~~\n| a | b |\n| --- | --- |\n| 1 | 2 | 3 |\n~~~\n"
    rep, counts = _scan(tmp_path, {"docs/a.md": body})
    assert counts == [1, 0, 0]


def test_a_header_without_rows_reads_nothing(tmp_path):
    rep, counts = _scan(tmp_path, {"docs/a.md": TABLE})
    assert counts == [1, 0, 0]
    assert rep == []


def test_without_a_delimiter_row_there_is_no_table(tmp_path):
    body = "| a | b |\n| 1 | 2 | 3 |\n"
    rep, counts = _scan(tmp_path, {"docs/a.md": body})
    assert counts == [1, 0, 0]
    assert rep == []


def test_each_row_is_read_on_its_own(tmp_path):
    body = TABLE + "| 1 | 2 |\n| 1 | 2 | 3 |\n| 3 | 4 |\n"
    rep, counts = _scan(tmp_path, {"docs/a.md": body})
    assert counts == [1, 3, 1]
    assert len(rep) == 1


def test_a_wider_header_is_taken_from_the_header(tmp_path):
    body = "| a | b | c |\n| --- | --- | --- |\n| 1 | 2 | 3 |\n"
    rep, counts = _scan(tmp_path, {"docs/a.md": body})
    assert counts == [1, 1, 0]
    assert rep == []


def test_the_report_names_the_file_it_read(tmp_path):
    rep, _counts = _scan(tmp_path, {"docs/a.md": TABLE + "| 1 | 2 | 3 |\n"})
    assert rep[0]["path"].endswith("docs/a.md")


def test_a_non_markdown_file_is_not_read(tmp_path):
    rep, counts = _scan(tmp_path, {"docs/a.txt": TABLE + "| 1 | 2 | 3 |\n"})
    assert counts == [0, 0, 0]
    assert rep == []


def test_the_counts_are_reset_between_runs(tmp_path):
    counts = [9, 9, 9]
    rep = []
    ce.check_markdown_table(rep, [_repo(tmp_path, {"docs/a.md": TABLE + "| 1 | 2 | 3 |\n"})], counts)
    first = list(counts)
    ce.check_markdown_table(rep, [_repo(tmp_path, {"docs/b.md": TABLE + "| 1 | 2 |\n"})], counts)
    assert first == [1, 1, 1]
    assert counts == [2, 2, 1]


def test_no_ledger_root_reads_nothing(tmp_path):
    rep = []
    counts = []
    ce.check_markdown_table(rep, [str(tmp_path / "nowhere" / "x.json")], counts)
    assert counts == [0, 0, 0]
    assert rep == []

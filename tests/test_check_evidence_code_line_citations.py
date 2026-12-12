"""A116: a document that quotes file.py:NNN must quote a line that exists."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

SRC = "\n".join(f"line {i}" for i in range(1, 11)) + "\n"


def _repo(tmp_path, doc="见 `scripts/run_gate.py:5`。\n", source=SRC):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "docs").mkdir()
    (repo / "scripts").mkdir()
    (repo / "docs" / "ANALYSIS_X.md").write_text(doc, encoding="utf-8")
    (repo / "scripts" / "run_gate.py").write_text(source, encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_code_line_citations(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_citation_inside_the_file_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_citation_past_the_end_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc="见 `scripts/run_gate.py:40`。\n"))
    assert len(rep) == 1
    assert "points past the end of the file" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_a_range_is_checked_at_its_end(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc="见 `scripts/run_gate.py:9-12`。\n"))
    assert len(rep) == 1
    assert "run_gate.py:9-12" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_the_last_line_of_a_range_is_inside(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc="见 `scripts/run_gate.py:8-10`。\n"))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_bare_basename_resolves_through_the_tree(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc="见 `run_gate.py:10`。\n"))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_bare_basename_past_the_end_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc="见 `run_gate.py:11`。\n"))
    assert len(rep) == 1
    assert "run_gate.py:11" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_a_file_that_is_not_in_the_tree_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc="见 `scripts/gone.py:3`。\n"))
    assert len(rep) == 1
    assert "no file named gone.py is in the tree" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_readme_citations_are_read_too(tmp_path):
    repo = _repo(tmp_path)
    (repo / "README.md").write_text("见 `run_gate.py:11`。\n", encoding="utf-8")
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert counts == [2, 1, 1]

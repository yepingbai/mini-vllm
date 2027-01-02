"""A114: a document that points at gates/<id>/ must point at a real cycle."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

DOC = "复跑：`python benchmarks/results/gates/142005/ballot_cost.py`\n"


def _repo(tmp_path, doc=DOC, dirs=("142005",)):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "benchmarks" / "results" / "gates").mkdir(parents=True)
    (repo / "docs").mkdir()
    for name in dirs:
        (repo / "benchmarks" / "results" / "gates" / name).mkdir()
    (repo / "docs" / "ANALYSIS_X.md").write_text(doc, encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_doc_gate_ids(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_gate_id_that_resolves_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_gate_id_with_no_directory_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, dirs=()))
    assert len(rep) == 1
    assert "points a reader at gates/142005/" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_the_rerun_suffix_is_part_of_the_id(tmp_path):
    doc = "复跑：`python benchmarks/results/gates/102001-r2/pairing_analysis.py`\n"
    rep, counts = _scan(_repo(tmp_path, doc=doc, dirs=("102001-r2",)))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_rerun_suffix_still_needs_the_directory(tmp_path):
    doc = "复跑：`python benchmarks/results/gates/102001-r2/pairing_analysis.py`\n"
    rep, counts = _scan(_repo(tmp_path, doc=doc, dirs=("102001",)))
    assert len(rep) == 1
    assert counts == [1, 0, 1]


def test_a_bare_cycle_id_is_not_a_path(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc="见 `142005` 与本轮分析。\n", dirs=()))
    assert rep == []
    assert counts == [0, 0, 0]


def test_the_same_id_twice_is_one_claim(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc="gates/142005/a.py 与 gates/142005/b.py\n", dirs=()))
    assert len(rep) == 1
    assert counts == [1, 0, 1]


def test_two_ids_one_missing_counts_both(tmp_path):
    doc = "gates/142005/a.py 与 gates/999999/b.py\n"
    rep, counts = _scan(_repo(tmp_path, doc=doc))
    assert len(rep) == 1
    assert "999999" in rep[0]["msg"]
    assert counts == [2, 1, 1]


def test_a_directory_that_is_a_file_is_not_a_gate(tmp_path):
    repo = _repo(tmp_path, dirs=())
    (repo / "benchmarks" / "results" / "gates" / "142005").write_text("x", encoding="utf-8")
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert counts == [1, 0, 1]

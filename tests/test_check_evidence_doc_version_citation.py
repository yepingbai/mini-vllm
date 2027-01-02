"""A262 -- a page that cites a version must cite one the archive ships."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _repo(tmp_path, pages, shipped=("v001", "v011")):
    root = tmp_path / "repo"
    (root / "benchmarks" / "ledger").mkdir(parents=True)
    versions = root / "benchmarks" / "results" / "versions"
    versions.mkdir(parents=True)
    for name in shipped:
        (versions / name).mkdir()
    docs = root / "docs"
    docs.mkdir()
    for name, body in pages.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    return str(root / "benchmarks" / "ledger" / "x.json")


def _scan(tmp_path, pages, shipped=("v001", "v011")):
    rep = []
    counts = []
    ce.check_doc_version_citation(rep, [_repo(tmp_path, pages, shipped)], counts)
    return rep, counts


def test_counts_start_at_zero(tmp_path):
    rep, counts = _scan(tmp_path, {})
    assert counts == [0, 0, 0, 0]
    assert rep == []


def test_shipped_citation_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"README.md": "see v011 for the number\n"})
    assert counts == [1, 1, 1, 0]
    assert rep == []


def test_unshipped_citation_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"README.md": "see v999 for the number\n"})
    assert counts == [1, 1, 0, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A262-doc-version-citation"
    assert rep[0]["level"] == "WARN"


def test_page_without_citation_is_not_counted(tmp_path):
    rep, counts = _scan(tmp_path, {"README.md": "no version here\n"})
    assert counts == [0, 0, 0, 0]
    assert rep == []


def test_citation_inside_a_word_is_read(tmp_path):
    rep, counts = _scan(tmp_path, {"README.md": "snapshot(v011)\n"})
    assert counts == [1, 1, 1, 0]
    assert rep == []


def test_four_digit_run_is_not_a_citation(tmp_path):
    rep, counts = _scan(tmp_path, {"README.md": "v0112 is not a snapshot\n"})
    assert counts == [0, 0, 0, 0]
    assert rep == []


def test_docs_pages_are_read(tmp_path):
    rep, counts = _scan(tmp_path, {"docs/RESULTS.md": "as of v011\n"})
    assert counts == [1, 1, 1, 0]
    assert rep == []


def test_docs_finding_is_advisory(tmp_path):
    rep, counts = _scan(tmp_path, {"docs/RESULTS.md": "as of v900\n"})
    assert len(rep) == 1
    assert rep[0]["level"] == "WARN"


def test_benchmarks_pages_are_read(tmp_path):
    rep, counts = _scan(tmp_path, {"benchmarks/RESULTS.md": "v011 x v900\n"})
    assert counts == [1, 2, 1, 1]
    assert len(rep) == 1


def test_two_bad_citations_are_two_findings(tmp_path):
    rep, counts = _scan(tmp_path, {"README.md": "v800 and v900\n"})
    assert counts == [1, 2, 0, 2]
    assert len(rep) == 2


def test_page_counts_as_one_even_with_many_citations(tmp_path):
    rep, counts = _scan(tmp_path, {"README.md": "v001 v011 v001\n"})
    assert counts == [1, 3, 3, 0]
    assert rep == []


def test_message_names_the_page_and_snapshot(tmp_path):
    rep, counts = _scan(tmp_path, {"README.md": "see v999\n"})
    assert "README.md" in rep[0]["msg"]
    assert "v999" in rep[0]["msg"]


def test_message_points_at_the_page(tmp_path):
    rep, counts = _scan(tmp_path, {"README.md": "one\ntwo see v999\n"})
    assert rep[0]["path"].endswith("README.md")
    assert rep[0]["line"] == 2


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_doc_version_citation(rep, [str(tmp_path / "nope" / "x.json")], counts)
    assert counts == [0, 0, 0, 0]
    assert rep == []

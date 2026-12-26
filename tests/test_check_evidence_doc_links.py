"""A184: a relative link a doc page prints must resolve in the tree."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, pages=None, extra=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "docs").mkdir()
    (repo / "docs" / "OTHER.md").write_text("# other\n", encoding="utf-8")
    for name, text in (pages or {"A.md": "[b](B.md) and [o](OTHER.md)\n"}).items():
        (repo / "docs" / name).write_text(text, encoding="utf-8")
    (repo / "docs" / "B.md").write_text("[a](A.md)\n", encoding="utf-8")
    for name in extra or ():
        (repo / name).write_text("x\n", encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_doc_links(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_resolving_link_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [3, 3, 0]


def test_a_missing_target_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"A.md": "[gone](NOPE.md)\n"}))
    assert len(rep) == 1
    assert "A184-doc-link" in rep[0]["check"]
    assert "NOPE.md" in rep[0]["msg"]
    assert counts == [3, 2, 1]


def test_a_repo_relative_link_resolves(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"A.md": "[m](../benchmarks/ledger)\n"}))
    assert rep == []
    assert counts == [3, 2, 0]


def test_a_link_to_a_directory_resolves(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"A.md": "[d](.)\n"}))
    assert rep == []
    assert counts == [3, 2, 0]


def test_http_links_are_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"A.md": "[w](https://example.com/x)\n"}))
    assert rep == []
    assert counts == [3, 1, 0]


def test_anchor_only_links_are_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"A.md": "[x](#section)\n"}))
    assert rep == []
    assert counts == [3, 1, 0]


def test_a_fragment_on_a_real_file_resolves(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"A.md": "[x](B.md#part)\n"}))
    assert rep == []
    assert counts == [3, 2, 0]


def test_mail_links_are_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"A.md": "[m](mailto:a@b.c)\n"}))
    assert rep == []
    assert counts == [3, 1, 0]


def test_each_page_is_read(tmp_path):
    pages = {"A.md": "[b](B.md)\n", "C.md": "[bad](Z.md)\n"}
    rep, counts = _scan(_repo(tmp_path, pages))
    assert len(rep) == 1
    assert rep[0]["path"].endswith("C.md")
    assert counts == [4, 3, 1]


def test_the_readme_is_read_when_present(tmp_path):
    repo = _repo(tmp_path)
    (repo / "README.md").write_text("[d](docs/A.md)\n", encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [4, 4, 0]


def test_several_missing_targets_on_one_page_are_one_finding(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"A.md": "[g](G.md) [h](H.md)\n"}))
    assert len(rep) == 1
    assert counts == [3, 3, 2]


def test_a_repo_without_docs_is_still_read_via_readme(tmp_path):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "README.md").write_text("[m](MISSING.md)\n", encoding="utf-8")
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert counts == [1, 1, 1]

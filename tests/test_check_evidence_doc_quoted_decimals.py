"""A183: a long decimal in the docs must be a number the archive carries."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, pages=None, archive=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    gates = repo / "benchmarks" / "results" / "gates" / "001001"
    gates.mkdir(parents=True)
    (gates / "pytest.json").write_text(
        json.dumps(archive if archive is not None else {"perf_index": 1.0987654321}),
        encoding="utf-8")
    (repo / "docs").mkdir()
    for name, text in (pages or {"A.md": "累计 **1.0987654321** 是这一轮的数。\n"}).items():
        (repo / "docs" / name).write_text(text, encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_doc_quoted_decimals(
        rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_decimal_the_archive_carries_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_rounded_quote_of_an_archived_number_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"A.md": "本版 1.098765 的比值。\n"}))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_number_no_artifact_carries_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"A.md": "累计 **2.21309818056774**（等于 v009）。\n"}))
    assert len(rep) == 1
    assert "A183-doc-quoted-decimal" in rep[0]["check"]
    assert "2.21309818056774" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_one_page_may_carry_both_good_and_bad(tmp_path):
    page = "好的 1.0987654321，坏的 3.1415926535。\n"
    rep, counts = _scan(_repo(tmp_path, {"A.md": page}))
    assert len(rep) == 1
    assert "3.1415926535" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_short_decimals_are_not_claims(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"A.md": "版本 3.11.6 与 1.03 的门禁。\n"}))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_number_quoted_from_a_string_is_carried(tmp_path):
    archive = {"raw": "endpoint 2.0113456789 tok/s"}
    rep, counts = _scan(_repo(tmp_path, {"A.md": "端点 2.0113456789。\n"}, archive))
    assert rep == []
    assert counts == [1, 1, 0]


def test_each_doc_page_is_read(tmp_path):
    pages = {"A.md": "只有 1.1111111111。\n", "B.md": "没有数字。\n"}
    rep, counts = _scan(_repo(tmp_path, pages))
    assert len(rep) == 1
    assert counts == [2, 1, 1]


def test_the_page_with_the_number_is_the_one_reported(tmp_path):
    pages = {"A.md": "干净的 1.0987654321。\n", "B.md": "坏的 9.8765432109。\n"}
    rep, _ = _scan(_repo(tmp_path, pages))
    assert len(rep) == 1
    assert rep[0]["path"].endswith("B.md")


def test_a_number_in_a_list_is_carried(tmp_path):
    archive = {"points": [{"cumulative": 1.2345678901}]}
    rep, counts = _scan(_repo(tmp_path, {"A.md": "曲线 1.2345678901。\n"}, archive))
    assert rep == []
    assert counts == [1, 1, 0]


def test_half_ulp_tolerance_is_the_printed_digit(tmp_path):
    # 1.2345678 rounds from 1.23456784..1.23456785; 1.2345680 does not.
    archive = {"x": 1.2345678499}
    rep, counts = _scan(_repo(tmp_path, {"A.md": "a 1.2345678 b 1.2345690。\n"}, archive))
    assert len(rep) == 1
    assert "1.2345690" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_a_repo_without_results_is_skipped(tmp_path):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "docs").mkdir()
    (repo / "docs" / "A.md").write_text("1.2345678901\n", encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_empty_results_tree_is_skipped(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "gates" / "001001" / "pytest.json").unlink()
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]

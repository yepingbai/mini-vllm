"""A119: the test count README advertises must be the count the suite collects."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

PAGE = "| 测试 | 无 | {n} 个测试，含逐 token 对齐 |\n"


def _repo(tmp_path, stated=2168, collected=2168):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "README.md").write_text(PAGE.format(n=stated), encoding="utf-8")
    ce._a119_collected[str(repo)] = collected
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_readme_test_count(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_the_count_the_suite_collects_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_stale_count_is_flagged_as_an_understatement(tmp_path):
    rep, counts = _scan(_repo(tmp_path, stated=504))
    assert len(rep) == 1
    assert "understated" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_a_count_the_tree_does_not_hold_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, stated=9999))
    assert len(rep) == 1
    assert "claims tests the tree does not hold" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_the_claim_is_read_with_thousands_separators(tmp_path):
    rep, counts = _scan(_repo(tmp_path, stated="2,168", collected=2168))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_page_without_a_count_makes_no_claim(tmp_path):
    repo = _repo(tmp_path)
    (repo / "README.md").write_text("| 测试 | 无 | 很多测试 |\n", encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_uncollectable_suite_leaves_the_claim_unread(tmp_path):
    rep, counts = _scan(_repo(tmp_path, collected=None))
    assert len(rep) == 1
    assert "will not collect" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_a_tree_without_a_readme_makes_no_claim(tmp_path):
    repo = _repo(tmp_path)
    (repo / "README.md").unlink()
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_every_stated_count_is_checked(tmp_path):
    repo = _repo(tmp_path)
    (repo / "README.md").write_text(
        PAGE.format(n=2168) + "另有 99 个测试在别处。\n", encoding="utf-8")
    rep, counts = _scan(repo)
    assert counts == [2, 1, 1]
    assert len(rep) == 1


def test_the_smallest_understatement_is_still_flagged(tmp_path):
    """One test short is the boundary of the arm, not a tolerance inside it.

    Every page the arm has caught so far was off by hundreds, so nothing pinned
    the smallest legal delta: shrinking the comparison to ``stated < collected -
    1`` -- or to a percentage -- would keep both existing understatement cases
    green while letting a page be one test stale for ever.  The claim is exact,
    so the very first step below the collected count must already be reported.
    """
    rep, counts = _scan(_repo(tmp_path, stated=2167, collected=2168))
    assert len(rep) == 1
    assert "understated" in rep[0]["msg"]
    assert counts == [1, 0, 1]


SPLIT = "`tests/` 下共 {m} 个 `test_*.py`、{n} 个用例；`pytest -q` 整套视主机负载。\n"


def _repo_split(tmp_path, modules=520, cases=5318):
    """A page stating the module and case counts, with both ground truths planted."""
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "README.md").write_text(
        SPLIT.format(m=modules, n=cases), encoding="utf-8")
    ce._a119_collected[str(repo)] = (5318, 520)
    return repo


def test_the_module_and_case_counts_are_guarded_too(tmp_path):
    """The layout note states two more numbers about the same suite in one sentence.

    ``个测试`` was the only suffix the arm read, so a page could state any module
    and case count it liked beside a correct total: the same sentence, the same
    inventory, no reader.  Both numbers must be read and compared to the suite.
    """
    rep, counts = _scan(_repo_split(tmp_path, modules=999, cases=9999))
    assert len(rep) == 2
    assert counts == [2, 0, 2]


def test_a_drifted_module_count_alone_is_flagged(tmp_path):
    """The module count is its own ground truth, not a restatement of the total.

    If the arm compared every number to the case count, a page whose case count
    is right and whose module count has drifted would pass; the two numbers fall
    out of the same collection but they are not interchangeable.
    """
    rep, counts = _scan(_repo_split(tmp_path, modules=999, cases=5318))
    assert len(rep) == 1
    assert "个 test_*.py" in rep[0]["msg"]
    assert counts == [2, 1, 1]

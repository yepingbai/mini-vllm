"""A318: a slug an arm's docstring declares must be one the arm emits.

A286 reads the ids a module *mentions*; it stops at the arm prefix, so an arm
whose docstring promises ``A123-one-thing`` while its body reports
``A123-another-thing`` still resolves.  A318 closes that last gap: it compares
the slugs an arm claims under its own number with the slugs that arm actually
passes to ``add``.  A mention of a sibling's slug is a cross-reference, not a
promise this arm can keep, so it is exempt.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

REPO = Path(__file__).resolve().parents[1]

# Two arms.  The first promises A900-alpha-part and reports A900-alpha-thing
# instead, so the promise lands nowhere; it also cites a sibling's slug, which
# is a cross-reference and not alpha's claim.  The second keeps its promise.
SOURCE = '''
def check_alpha(rep, paths, fal_counts=None):
    """A900: the first thing, reported as A900-alpha-part.

    A901-sibling-rule is cited here for company.
    """
    fal_counts[:] = [0, 0]
    add(rep, "scripts", "WARN", "A900-alpha-thing", "alpha", "x", ":1")


def check_beta(rep, paths, fbt_counts=None):
    """A901: the second thing, reported as A901-beta-thing.
    """
    fbt_counts[:] = [0, 0]
    add(rep, "scripts", "WARN", "A901-beta-thing", "beta", "x", ":1")
'''


def _scan(source):
    return ce._arm_slug_reach(source)


def test_a_declared_slug_the_arm_never_emits_is_reported():
    arms, declared, emitted, unreachable = _scan(SOURCE)
    assert arms == 2
    assert declared == 2
    assert emitted == 1
    assert unreachable == [("A900", ["alpha-part"], 2)]


def test_a_sibling_slug_in_the_docstring_is_a_cross_reference():
    _, _, _, unreachable = _scan(SOURCE)
    assert [arm for arm, _, _ in unreachable] == ["A900"]


def test_a_tree_that_emits_every_slug_it_declares_is_clean():
    source = SOURCE.replace('"A900-alpha-thing"', '"A900-alpha-part"')
    _, declared, emitted, unreachable = _scan(source)
    assert unreachable == []
    assert declared == emitted == 2


def test_this_module_declares_and_emits_the_same_slugs():
    # The live rule, read off the shipped module: every slug an arm claims under
    # its own number is one that arm emits, so the arm opens with no finding.
    rep, counts = [], []
    ce.check_arm_slug_reach(rep, [str(REPO / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts[0] >= 19
    assert counts[1] == counts[2]
    assert counts[3] == 0

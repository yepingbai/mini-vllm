"""A40: a README this arm cannot read is a finding, never a silent PASS.

``check_version_readme`` guards the bundle with ``os.path.exists`` -- true for a
directory -- and then read the file under a bare ``except OSError:`` that only
bumped ``vreadme_counts[3]``.  A bundle whose ``README.md`` was replaced by a
directory therefore reported *nothing*: the audit printed
``version-readme: 0 bundle(s) ... 1 unreadable`` and ``RESULT: PASS``, exit 0.

The count is honest but the report is not: a reader cannot tell "this frozen
page agrees with its archive row" from "this page could not be opened at all".
A39's ``_unreadable`` closure settled the same question for ``trend.json`` --
a subject the arm cannot read is an ERROR, never a skip -- so A40 mirrors it.

Absence stays A13's finding (``README.md`` missing from ``A13_UNOWNED_FILES``),
which is why only the unreadable shape is claimed here.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_evidence as ce  # noqa: E402
import test_check_evidence_version_readme as t  # noqa: E402


def _versions_dir(base):
    return base / "results" / "versions" / "v001"


def _scan(base, paths):
    rep, counts = [], []
    ce.check_version_readme(rep, paths, counts)
    return rep, counts


def test_a_readme_that_cannot_be_read_is_a_finding_not_a_pass(tmp_path):
    base, paths = t._tree(tmp_path)
    rm = _versions_dir(base) / "README.md"
    rm.unlink()
    rm.mkdir()

    rep, counts = _scan(base, paths)

    assert [r["check"] for r in rep] == ["A40-version-readme-unreadable"]
    assert "README.md" in rep[0]["msg"]
    assert "cannot be read" in rep[0]["msg"]
    assert counts == [0, 0, 0, 1]


def test_a_readme_that_is_not_utf8_is_a_finding_not_a_crash(tmp_path):
    base, paths = t._tree(tmp_path)
    rm = _versions_dir(base) / "README.md"
    rm.write_bytes(b"\xff\xfe# mini-vllm v001 \x00bad")

    rep, counts = _scan(base, paths)

    assert [r["check"] for r in rep] == ["A40-version-readme-unreadable"]
    assert counts == [0, 0, 0, 1]

"""A19: the files a decision says landed must appear in the cycle's record.

``proposals_decision.json`` closes with ``approved.landed.files`` -- the
construction's own list of touched files -- and the cycle record beside it keeps
``changed_files``, the list the release check reads to prove the timed path was
not touched.  Both describe the same commit and neither is written from the
other, so a decision record could claim it landed a test file the cycle never
lists and nothing compared the two accounts of what the round changed.

A19 checks membership in one direction: every file the decision claims landed
must appear in ``changed_files``.  A decision that predates ``landed.files``
(150001 and 151003 in the archive) is counted as legacy, not accused.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402

FILES = ["scripts/check_evidence.py", "tests/test_thing.py"]


def _dir(tmp_path: Path, run_id: str = "900001", claimed=None,
         changed=None, artifact: bool = True) -> Path:
    gate = tmp_path / "benchmarks" / "results" / "gates" / run_id
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    gate.mkdir(parents=True, exist_ok=True)
    decision = {"approved": {"id": f"{run_id}-thing",
                             "landed": {"files": FILES if claimed is None else claimed}}}
    (gate / "proposals_decision.json").write_text(json.dumps(decision, indent=1))
    if artifact:
        (gate / "no_gate.json").write_text(
            json.dumps({"changed_files": FILES if changed is None else changed}, indent=1))
    return tmp_path / "benchmarks"


def _scan(tree: Path):
    rep, counts = [], []
    ce.check_landed_files(rep, [str(tree)], counts)
    return rep, counts


def test_a_decision_whose_files_are_all_listed_is_bound(tmp_path):
    tree = _dir(tmp_path)

    rep, counts = _scan(tree)

    assert [f for f in rep if f["check"].startswith("A19")] == []
    assert counts == [1, 1, 1, 0]


def test_a_claimed_test_file_the_cycle_never_lists_is_named(tmp_path):
    tree = _dir(tmp_path, changed=["scripts/check_evidence.py"])

    rep, counts = _scan(tree)

    bad = [f for f in rep if f["check"] == "A19-landed-files-unlisted"]
    assert len(bad) == 1
    assert "tests/test_thing.py" in bad[0]["msg"]
    assert counts == [1, 1, 0, 0]


def test_the_error_says_why_a_missing_entry_matters(tmp_path):
    tree = _dir(tmp_path, claimed=FILES + ["scripts/version_snapshot.py"])

    rep, _ = _scan(tree)

    bad = [f for f in rep if f["check"] == "A19-landed-files-unlisted"]
    assert len(bad) == 1
    assert "changed_files" in bad[0]["msg"]
    assert "scripts/version_snapshot.py" in bad[0]["msg"]


def test_extra_changed_files_are_not_a_defect(tmp_path):
    # changed_files legitimately carries artifacts the decision does not list.
    tree = _dir(tmp_path, changed=FILES + ["benchmarks/ledger/900001.json"])

    rep, counts = _scan(tree)

    assert [f for f in rep if f["check"].startswith("A19")] == []
    assert counts[2] == 1


def test_a_decision_predating_landed_files_is_counted_not_accused(tmp_path):
    # the 150001 / 151003 shape
    tree = _dir(tmp_path, claimed=[])
    gate = tree / "results" / "gates" / "900001"
    (gate / "proposals_decision.json").write_text(
        json.dumps({"approved": {"id": "900001-thing"}}, indent=1))

    rep, counts = _scan(tree)

    assert [f for f in rep if f["check"].startswith("A19")] == []
    assert counts == [1, 0, 0, 1]


def test_a_cycle_record_with_no_changed_file_list_cannot_bind(tmp_path):
    tree = _dir(tmp_path, changed=[])
    gate = tree / "results" / "gates" / "900001"
    (gate / "no_gate.json").write_text(json.dumps({"kind": "no_gate"}, indent=1))

    rep, counts = _scan(tree)

    assert [f for f in rep if f["check"].startswith("A19")] == []
    assert counts == [1, 0, 0, 1]


def test_a_dir_with_no_artifact_is_skipped(tmp_path):
    tree = _dir(tmp_path, artifact=False)

    rep, counts = _scan(tree)

    assert [f for f in rep if f["check"].startswith("A19")] == []
    assert counts == [1, 0, 0, 0]


def test_a_comparison_artifact_binds_the_same_way(tmp_path):
    tree = _dir(tmp_path, changed=["scripts/check_evidence.py"])
    gate = tree / "results" / "gates" / "900001"
    (gate / "no_gate.json").rename(gate / "comparison.json")

    rep, counts = _scan(tree)

    bad = [f for f in rep if f["check"] == "A19-landed-files-unlisted"]
    assert len(bad) == 1
    assert counts == [1, 1, 0, 0]

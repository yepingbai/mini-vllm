"""``errata`` is the archive's correction of record, and nothing read it.

Three ledger rows carry the field (121236, 122003, 173004-r2 -- four entries),
and neither ``check_evidence`` nor ``check_release_state`` opened it: a
correction no reader parses is a comment.  The four entries agree on a shape --
``target`` (what is corrected), ``claim`` (what was asserted), ``defect`` (why
it is wrong) as non-empty text, plus an optional truthy
``supersedes_not_rewrites`` -- and this pins that shape plus the one referential
promise the field makes: a runbook section cited by number must resolve.

The wording of ``defect`` is deliberately *not* judged.  122003's first entry
refutes its claim with a file count and a ``git show ... | grep -c`` result and
never uses the word "false"; a rule demanding that word reds a real correction,
so the pins below include that entry's shape as a green case.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _row(root, run, errata, *, decision="rejected"):
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{run}.json").write_text(
        json.dumps({"run_id": run, "decision": decision, "errata": errata}))
    return ledger / f"{run}.json"


def _runbook(root, headings):
    path = Path(root) / "docs" / "CYCLE_RUNBOOK.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(f"### {number} section" for number in headings) + "\n")
    return path


def _entry(**over):
    entry = {"target": "this row's notes string",
             "claim": "the block landed",
             "defect": "the block did not land: 12 files changed, that path absent"}
    entry.update(over)
    return entry


def test_a_well_formed_correction_is_not_a_problem(tmp_path):
    _runbook(tmp_path, ["7.1"])
    _row(tmp_path, "120000", [_entry()])
    assert crs._errata_unbound(tmp_path) == []


def test_a_row_without_errata_is_not_judged(tmp_path):
    _runbook(tmp_path, ["7.1"])
    ledger = Path(tmp_path) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "120001.json").write_text(json.dumps({"run_id": "120001"}))
    assert crs._errata_unbound(tmp_path) == []


def test_entry_missing_defect_is_red(tmp_path):
    _runbook(tmp_path, ["7.1"])
    _row(tmp_path, "120002", [{"target": "x", "claim": "y"}])
    problems = crs._errata_unbound(tmp_path)
    assert len(problems) == 1 and "['defect']" in problems[0]


def test_blank_target_is_red(tmp_path):
    _runbook(tmp_path, ["7.1"])
    _row(tmp_path, "120003", [_entry(target="   ")])
    problems = crs._errata_unbound(tmp_path)
    assert len(problems) == 1 and "'target'" in problems[0]


def test_errata_that_is_not_a_list_is_red(tmp_path):
    _runbook(tmp_path, ["7.1"])
    _row(tmp_path, "120004", {"target": "x"})
    problems = crs._errata_unbound(tmp_path)
    assert len(problems) == 1 and "not a list" in problems[0]


def test_an_entry_that_is_not_an_object_is_red(tmp_path):
    _runbook(tmp_path, ["7.1"])
    _row(tmp_path, "120005", ["the block did not land"])
    problems = crs._errata_unbound(tmp_path)
    assert len(problems) == 1 and "not an object" in problems[0]


def test_falsy_supersedes_not_rewrites_is_red(tmp_path):
    _runbook(tmp_path, ["7.1"])
    _row(tmp_path, "120006", [_entry(supersedes_not_rewrites=False)])
    problems = crs._errata_unbound(tmp_path)
    assert len(problems) == 1 and "supersedes_not_rewrites" in problems[0]


def test_either_spelling_of_the_supersedes_flag_is_accepted(tmp_path):
    _runbook(tmp_path, ["7.1"])
    _row(tmp_path, "120007", [_entry(supersedes_not_rewrites=True),
                              _entry(supersedes_not_rewrites="left intact")])
    assert crs._errata_unbound(tmp_path) == []


def test_a_cited_runbook_section_must_exist(tmp_path):
    _runbook(tmp_path, ["7.1"])
    _row(tmp_path, "120008", [_entry(target="docs/CYCLE_RUNBOOK.md section 7.446")])
    problems = crs._errata_unbound(tmp_path)
    assert len(problems) == 1 and "7.446" in problems[0]


def test_a_cited_section_resolves_in_either_numbering_scheme(tmp_path):
    path = Path(tmp_path) / "docs" / "CYCLE_RUNBOOK.md"
    path.parent.mkdir(parents=True)
    path.write_text("### 7.446 modern\n## §7.447 imported\n")
    _row(tmp_path, "120009", [_entry(target="runbook section 7.446"),
                              _entry(target="see §7.447")])
    assert crs._errata_unbound(tmp_path) == []


def test_the_archived_122003_entry_is_green_though_it_never_says_false(tmp_path):
    """The real entry refutes by evidence, not by adjective."""
    _runbook(tmp_path, ["7.1"])
    _row(tmp_path, "122003", [{
        "target": "commit e88e3a92e0b61c5c9909fa8eae52fc95705e306a",
        "claim": "commit subject 'perf(archive): post_freeze_same_sha block + ledger #231 (121236)'",
        "defect": "the commit did not touch benchmarks/results/gates/aa_calibration/"
                  "summary.json (12 files changed, that path absent); `git show HEAD:..."
                  "summary.json | grep -c post_freeze` == 0.",
        "correction": "re-created in this cycle with the 122003 draw appended as #4",
        "supersedes_not_rewrites": "the historical commit is left intact",
    }])
    assert crs._errata_unbound(tmp_path) == []
    assert "false" not in json.loads(
        (Path(tmp_path) / "benchmarks/ledger/122003.json").read_text())["errata"][0]["defect"].lower()


def test_the_real_archive_passes_the_reader():
    assert crs._errata_unbound(ROOT) == []


def test_the_reader_sees_every_archived_entry():
    """A reader that returns [] because it read nothing would pass the test above.

    The census is a floor, not an equality: ``errata`` is the archive's
    amendment channel, so a pinned total reds the very next round that corrects
    itself -- which is what happened to this test when 112445 recorded that
    110539's suite count was one short.  The floor plus the named entries keep
    the guard meaningful: a reader that inspected nothing cannot satisfy them,
    and an archived entry is never removed.
    """
    import glob
    entries = []
    for path in sorted(glob.glob(str(ROOT / "benchmarks/ledger/*.json"))):
        row = json.loads(Path(path).read_text())
        entries.extend(row.get("errata") or [])
    assert len(entries) >= 4
    targets = {e["target"] for e in entries}
    assert targets >= {"commit e88e3a92e0b61c5c9909fa8eae52fc95705e306a"}
    assert any("110539" in target for target in targets)


def test_the_census_counts_the_rounds_that_carry_errata():
    """Every row carrying errata is one the reader opened, and the floor holds."""
    import glob
    rows = [json.loads(Path(path).read_text())
            for path in sorted(glob.glob(str(ROOT / "benchmarks/ledger/*.json")))]
    carriers = [row for row in rows if row.get("errata")]
    assert len(carriers) >= 4
    assert all(isinstance(row["errata"], list) and row["errata"] for row in carriers)

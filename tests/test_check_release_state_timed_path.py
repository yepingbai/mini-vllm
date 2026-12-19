"""``timed_path_untouched`` was a claim with no reader either.

27 archived rows say the timed path was untouched; nothing compared that claim
against the same row's ``changed_files``.  The contradiction is decidable from
the row alone, so these tests pin the reader: a row that cites a file under
``check_evidence.GATE_TIMED_ROOTS`` while claiming the path was untouched is
reported, a row that makes no claim is not judged, and the two rows that already
contradict themselves in the append-only archive stay grandfathered.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _row(run_id="130444", untouched=True, changed=("docs/CYCLE_RUNBOOK.md",)):
    row = {"run_id": run_id, "changed_files": list(changed)}
    if untouched is not None:
        row["timed_path_untouched"] = untouched
    return {run_id: row}


def test_a_tooling_row_that_cites_only_docs_is_green():
    assert crs._timed_path_contradiction(_row()) == []


def test_citing_an_engine_file_while_claiming_the_path_was_untouched_is_reported():
    bad = crs._timed_path_contradiction(_row(changed=("mini_vllm/attention.py",)))
    assert len(bad) == 1
    assert "mini_vllm/attention.py" in bad[0]


def test_every_timed_root_is_judged_including_the_bare_file_entries():
    for cited in ("benchmarks/bench_gate.py", "scripts/run_gate.py",
                  "benchmarks/golden/case.json", "mini_vllm/scheduler.py"):
        assert len(crs._timed_path_contradiction(_row(changed=(cited,)))) == 1, cited


def test_a_prefix_is_not_a_match():
    """``mini_vllm_notes.md`` is not under ``mini_vllm/``."""
    assert crs._timed_path_contradiction(_row(changed=("mini_vllm_notes.md",))) == []


def test_a_row_that_makes_no_claim_is_not_judged():
    assert crs._timed_path_contradiction(_row(untouched=None)) == []
    assert crs._timed_path_contradiction(_row(untouched=False,
                                              changed=("mini_vllm/attention.py",))) == []


def test_a_row_without_changed_files_is_not_judged():
    assert crs._timed_path_contradiction({"130444": {"timed_path_untouched": True}}) == []


def test_the_two_archived_contradictions_are_grandfathered_by_run_id():
    entries = {
        "155631": {"run_id": "155631", "timed_path_untouched": True,
                   "changed_files": ["mini_vllm/server/api_server.py"]},
        "233002": {"run_id": "233002", "timed_path_untouched": True,
                   "changed_files": ["mini_vllm/utils/loader.py"]},
        "130444": {"run_id": "130444", "timed_path_untouched": True,
                   "changed_files": ["scripts/run_gate.py"]},
    }
    bad = crs._timed_path_contradiction(entries)
    assert len(bad) == 1 and bad[0].startswith("130444:")
    assert crs.TIMED_PATH_GRANDFATHERED == frozenset({"155631", "233002"})


def test_the_reader_is_wired_into_the_release_report():
    """A grandfathered set with no call site would pass every test above."""
    source = (ROOT / "scripts/check_release_state.py").read_text()
    assert "bad_timed = _timed_path_contradiction(entries)" in source
    assert "(not bad_timed," in source

"""A gate proposal file's own header must agree with the archive's row.

Measured on the intact archive: 529 round directories hold a ``proposals.json``,
223 of them a bare list with no header at all and 306 a mapping.  Among the 306
mappings, 143 state ``run_id`` and every one names its own directory, 40 state
``base_sha`` beside a row that states one and every one is the row's base, 95
state ``agent`` and the four that disagree with a row stating ``agent: ""`` are
identified by that row, not by the file.  Zero contradictions once absence is
not read as a number.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402

RUN = "010008"
ROW = {"run_id": RUN, "created_at": "2026-11-30T01:17:36+0800",
       "branch": "bench-dev-improved-010008-agent1", "proposal_id": "p-010008",
       "agent": "agent1", "decision": "accepted", "base_sha": "a" * 40}


def _tree(root, row=None, prop=None, text=None):
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    if row is not False:
        (ledger / f"{RUN}.json").write_text(json.dumps(row if row is not None else ROW))
    if prop is not False or text is not None:
        gate = Path(root) / "benchmarks" / "results" / "gates" / RUN
        gate.mkdir(parents=True, exist_ok=True)
        body = {"run_id": RUN, "base_sha": "a" * 40, "agent": "agent1"} \
            if prop is None else prop
        payload = json.dumps(body) if text is None else text
        (gate / "proposals.json").write_text(payload)


def test_the_real_archive_states_no_contradiction():
    assert crs._proposals_header_unbound(ROOT) == []


def test_an_agreeing_header_passes(tmp_path):
    _tree(tmp_path)
    assert crs._proposals_header_unbound(tmp_path) == []


def test_a_header_naming_another_run_is_a_contradiction(tmp_path):
    _tree(tmp_path, prop={"run_id": "999999", "base_sha": "a" * 40, "agent": "agent1"})
    bad = crs._proposals_header_unbound(tmp_path)
    assert len(bad) == 1 and "999999" in bad[0]


def test_another_base_is_a_contradiction(tmp_path):
    _tree(tmp_path, prop={"run_id": RUN, "base_sha": "b" * 40, "agent": "agent1"})
    bad = crs._proposals_header_unbound(tmp_path)
    assert len(bad) == 1 and "base_sha" in bad[0]


def test_another_agent_is_a_contradiction(tmp_path):
    _tree(tmp_path, prop={"run_id": RUN, "base_sha": "a" * 40, "agent": "agent2"})
    bad = crs._proposals_header_unbound(tmp_path)
    assert len(bad) == 1 and "agent" in bad[0]


def test_the_header_alone_states_nothing_to_compare(tmp_path):
    # A file with no header fields states no run, base or agent.
    _tree(tmp_path, prop={})
    assert crs._proposals_header_unbound(tmp_path) == []


def test_a_row_that_states_no_base_does_not_judge_the_file(tmp_path):
    row = dict(ROW)
    row.pop("base_sha")
    _tree(tmp_path, row=row)
    assert crs._proposals_header_unbound(tmp_path) == []


def test_an_empty_row_agent_does_not_judge_the_file(tmp_path):
    row = dict(ROW, agent="")
    _tree(tmp_path, row=row)
    assert crs._proposals_header_unbound(tmp_path) == []


def test_a_file_that_states_no_base_is_not_judged(tmp_path):
    row = dict(ROW, base_sha="b" * 40)
    _tree(tmp_path, row=row, prop={"run_id": RUN, "agent": "agent1"})
    assert crs._proposals_header_unbound(tmp_path) == []


def test_a_list_shaped_file_states_nothing(tmp_path):
    _tree(tmp_path, text=json.dumps([{"id": "p-010008", "claim": "x"}]))
    assert crs._proposals_header_unbound(tmp_path) == []


def test_a_round_without_a_row_states_nothing_to_compare(tmp_path):
    _tree(tmp_path, row=False)
    assert crs._proposals_header_unbound(tmp_path) == []


def test_a_round_without_a_header_file_is_silent(tmp_path):
    _tree(tmp_path, prop=False)
    assert crs._proposals_header_unbound(tmp_path) == []


def test_an_archive_without_gates_is_silent(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    assert crs._proposals_header_unbound(tmp_path) == []


def test_every_contradiction_is_reported(tmp_path):
    row = dict(ROW, base_sha="b" * 40, agent="agent2")
    _tree(tmp_path, row=row, prop={"run_id": "999999", "base_sha": "a" * 40,
                                   "agent": "agent1"})
    assert len(crs._proposals_header_unbound(tmp_path)) == 3

"""The ledger row must attribute the round to the lane its artifact names.

Both the row and the gate artifact record which agent ran the round.  The row's
``agent`` is the field later censuses group by; the artifact's is what the reader
of the evidence sees.  Nothing compared them.

Measured: 444 rows and their artifact both name an agent, and every pair agrees.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _run(root, run, row, artifact, name="no_gate.json"):
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{run}.json").write_text(json.dumps(row))
    folder = Path(root) / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(json.dumps(artifact))


def test_one_agent_on_both_sides_is_green(tmp_path):
    _run(tmp_path, "210000", {"agent": "agent1"}, {"agent": "agent1"})
    assert crs._row_agent_agreement_unbound(tmp_path) == []


def test_two_agents_are_red(tmp_path):
    _run(tmp_path, "210001", {"agent": "agent1"}, {"agent": "agent2"})
    bad = crs._row_agent_agreement_unbound(tmp_path)
    assert len(bad) == 1


def test_the_text_names_the_run_both_agents_and_the_artifact(tmp_path):
    _run(tmp_path, "210002", {"agent": "agent1"}, {"agent": "agent7"})
    text = crs._row_agent_agreement_unbound(tmp_path)[0]
    assert text.startswith("210002:") and "'agent1'" in text and "'agent7'" in text
    assert "no_gate.json" in text


def test_a_gate_artifact_is_read_too(tmp_path):
    _run(tmp_path, "210003", {"agent": "agent1"}, {"agent": "agent3"}, name="gate.json")
    bad = crs._row_agent_agreement_unbound(tmp_path)
    assert len(bad) == 1 and "gate.json" in bad[0]


def test_a_row_with_no_agent_is_not_judged(tmp_path):
    """Four older rows keep an empty string; an empty value asserts nothing."""
    _run(tmp_path, "210004", {"agent": ""}, {"agent": "agent1"})
    assert crs._row_agent_agreement_unbound(tmp_path) == []


def test_an_artifact_with_no_agent_is_not_judged(tmp_path):
    _run(tmp_path, "210005", {"agent": "agent1"}, {"agent": "  "})
    assert crs._row_agent_agreement_unbound(tmp_path) == []


def test_a_missing_agent_field_is_not_judged(tmp_path):
    _run(tmp_path, "210006", {"agent": "agent1"}, {"cycle": "210006"})
    assert crs._row_agent_agreement_unbound(tmp_path) == []


def test_a_run_without_an_artifact_is_not_judged(tmp_path):
    ledger = Path(tmp_path) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "210007.json").write_text(json.dumps({"agent": "agent1"}))
    assert crs._row_agent_agreement_unbound(tmp_path) == []


def test_a_row_that_is_not_a_mapping_is_not_judged(tmp_path):
    ledger = Path(tmp_path) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "210008.json").write_text(json.dumps([1]))
    folder = Path(tmp_path) / "benchmarks/results/gates/210008"
    folder.mkdir(parents=True)
    (folder / "no_gate.json").write_text(json.dumps({"agent": "agent1"}))
    assert crs._row_agent_agreement_unbound(tmp_path) == []


def test_an_unreadable_artifact_is_not_judged(tmp_path):
    _run(tmp_path, "210009", {"agent": "agent1"}, {"agent": "agent2"})
    (Path(tmp_path) / "benchmarks/results/gates/210009/no_gate.json").write_text("{nope")
    assert crs._row_agent_agreement_unbound(tmp_path) == []


def test_a_non_string_agent_is_not_judged(tmp_path):
    _run(tmp_path, "210010", {"agent": 1}, {"agent": "agent1"})
    assert crs._row_agent_agreement_unbound(tmp_path) == []


def test_surrounding_space_is_not_another_agent(tmp_path):
    _run(tmp_path, "210011", {"agent": "agent1 "}, {"agent": " agent1"})
    assert crs._row_agent_agreement_unbound(tmp_path) == []


def test_a_json_file_in_the_gate_tree_that_is_not_an_artifact_is_ignored(tmp_path):
    """Only the run's own no_gate/gate is read, not proposals.json beside it."""
    _run(tmp_path, "210012", {"agent": "agent1"}, {"agent": "agent1"})
    folder = Path(tmp_path) / "benchmarks/results/gates/210012"
    (folder / "proposals.json").write_text(json.dumps({"agent": "agent9"}))
    assert crs._row_agent_agreement_unbound(tmp_path) == []


def test_every_row_is_read(tmp_path):
    _run(tmp_path, "210013", {"agent": "agent1"}, {"agent": "agent1"})
    _run(tmp_path, "210014", {"agent": "agent1"}, {"agent": "agent2"})
    assert len(crs._row_agent_agreement_unbound(tmp_path)) == 1


def test_an_empty_tree_is_green(tmp_path):
    assert crs._row_agent_agreement_unbound(tmp_path) == []

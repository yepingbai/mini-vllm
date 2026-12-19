"""A70: the command line a row recorded must be the run its config describes."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

ARGV = ["run_gate.py", "--baseline-ref", "prerelease", "--reps", "1",
        "--rounds", "4", "--accuracy"]
CONFIG = {"reps": 1, "rounds": 4, "accuracy": True, "threads": 8}
ROUNDS = [{"perf_index": 1.0}, {"perf_index": 1.01},
          {"perf_index": 0.99}, {"perf_index": 1.0}]


def _row(argv=None, config=None, rounds=None, run_id="120000", provenance=True):
    data = {"run_id": run_id, "decision": "accepted",
            "config": dict(CONFIG if config is None else config),
            "rounds": list(ROUNDS if rounds is None else rounds)}
    if provenance:
        data["provenance"] = {"argv": list(ARGV if argv is None else argv)}
    return data


def _repo(tmp_path, row):
    ledger = tmp_path / "repo" / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / f"{row['run_id']}.json").write_text(json.dumps(row), encoding="utf-8")
    return ledger


def _scan(root):
    rep, counts = [], []
    ce.check_gate_command(rep, [str(root)], counts)
    return rep, counts


def test_command_line_and_config_that_agree_are_quiet(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _row()))
    # --reps, --rounds, --accuracy and config.rounds vs the stored round rows
    assert rep == []
    assert counts == [1, 4, 0]


def test_round_count_the_command_line_never_asked_for_is_flagged(tmp_path):
    argv = ["run_gate.py", "--reps", "1", "--rounds", "2", "--accuracy"]
    rep, counts = _scan(_repo(tmp_path, _row(argv=argv)))
    assert len(rep) == 1
    assert rep[0]["check"] == "A70-gate-command-drift"
    assert rep[0]["level"] == "WARN"
    assert "--rounds 2" in rep[0]["msg"]
    assert counts == [1, 4, 1]


def test_rep_count_the_command_line_never_asked_for_is_flagged(tmp_path):
    argv = ["run_gate.py", "--reps", "3", "--rounds", "4", "--accuracy"]
    rep, counts = _scan(_repo(tmp_path, _row(argv=argv)))
    assert len(rep) == 1
    assert "--reps 3" in rep[0]["msg"]
    assert counts == [1, 4, 1]


def test_accuracy_flag_missing_from_the_command_line_is_flagged(tmp_path):
    argv = ["run_gate.py", "--reps", "1", "--rounds", "4"]
    rep, counts = _scan(_repo(tmp_path, _row(argv=argv)))
    assert len(rep) == 1
    assert "--accuracy absent" in rep[0]["msg"]
    assert counts == [1, 4, 1]


def test_config_promising_more_rounds_than_were_stored_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _row(rounds=ROUNDS[:3])))
    assert len(rep) == 1
    assert "stored round row" in rep[0]["msg"]
    assert counts == [1, 4, 1]


def test_row_without_a_command_line_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _row(provenance=False)))
    assert rep == []
    assert counts == [0, 0, 0]


def test_equals_form_of_a_flag_is_read_too(tmp_path):
    argv = ["run_gate.py", "--rounds=2", "--reps=1", "--accuracy"]
    rep, counts = _scan(_repo(tmp_path, _row(argv=argv)))
    assert len(rep) == 1
    assert "--rounds 2" in rep[0]["msg"]
    assert counts == [1, 4, 1]

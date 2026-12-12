"""A115: the gate the CI workflow dispatches must carry the gate's settings."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

ROUNDS_EXPR = '"${{ inputs.rounds }}"'
MPI_EXPR = '"${{ inputs.min_perf_index }}"'

WF_HEAD = """name: perf-gate
on:
  workflow_dispatch:
    inputs:
      rounds:
        description: "ABBA rounds (each round = 2 processes per side)"
        required: false
        default: "@ROUNDS@"
      min_perf_index:
        description: "merge threshold"
        required: false
        default: "@MPI@"

permissions:
  contents: read

jobs:
  perf:
    steps:
      - name: Paired ABBA performance + golden accuracy
        run: |
          python scripts/run_gate.py \\
            --baseline-ref prerelease \\
            --candidate-repo . \\
            --model @MODEL@ \\
            --reps @REPS@ --rounds @ROUNDS_EXPR@ \\
            --min-perf-index @MPI_EXPR@ \\
@ACCURACY@            --out perf-gate-out

      - uses: actions/upload-artifact@v4
"""

DOC = """### 4.2 成对比较

```bash
python scripts/run_gate.py \\
  --baseline-ref prerelease \\
  --candidate-repo . \\
  --model @MODEL@ \\
  --reps 1 --rounds 4 \\
  --out /tmp/gate
```
"""

SRC = """parser.add_argument("--reps", type=int, default=@REPS@,
                    help="repetitions inside each case command")
parser.add_argument("--rounds", type=int, default=@ROUNDS@,
                    help="ABBA rounds; each round contributes 2 processes per side")
parser.add_argument("--accuracy", action="store_true", help="also run the golden accuracy gate")
parser.add_argument("--min-perf-index", type=float, default=@MPI@)
"""

MODEL = "/data/home/lucasbai/models/Qwen3-0.6B"


def _fill(template, rounds="4", mpi="1.03", reps="1", model=MODEL, accuracy=True):
    tail = "            --accuracy \\\n" if accuracy else ""
    return (template.replace("@ROUNDS_EXPR@", ROUNDS_EXPR)
            .replace("@MPI_EXPR@", MPI_EXPR)
            .replace("@ROUNDS@", rounds)
            .replace("@MPI@", mpi)
            .replace("@REPS@", reps)
            .replace("@MODEL@", model)
            .replace("@ACCURACY@", tail))


def _repo(tmp_path, workflow=None, doc=None, source=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / ".github" / "workflows").mkdir(parents=True)
    (repo / "docs").mkdir()
    (repo / "scripts").mkdir()
    (repo / ".github" / "workflows" / "perf-gate.yml").write_text(
        workflow if workflow is not None else _fill(WF_HEAD), encoding="utf-8")
    (repo / "docs" / "RELEASE_STANDARD.md").write_text(
        doc if doc is not None else _fill(DOC), encoding="utf-8")
    (repo / "scripts" / "run_gate.py").write_text(
        source if source is not None else _fill(SRC), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_workflow_gate_settings(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_workflow_that_matches_the_gate_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [9, 8, 0]


def test_a_rounds_default_below_the_gate_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, workflow=_fill(WF_HEAD, rounds="2")))
    assert len(rep) == 1
    assert "dispatches rounds=2" in rep[0]["msg"]
    assert "defaults --rounds to 4" in rep[0]["msg"]
    assert counts == [9, 8, 1]


def test_a_threshold_default_below_the_gate_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, workflow=_fill(WF_HEAD, mpi="1.02")))
    assert len(rep) == 1
    assert "dispatches min_perf_index=1.02" in rep[0]["msg"]
    assert counts == [9, 8, 1]


def test_a_rep_count_the_gate_does_not_default_to_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, workflow=_fill(WF_HEAD, reps="2")))
    assert len(rep) == 1
    assert "dispatches reps=2" in rep[0]["msg"]
    assert counts == [9, 8, 1]


def test_a_missing_accuracy_flag_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, workflow=_fill(WF_HEAD, accuracy=False)))
    assert len(rep) == 1
    assert "--accuracy" in rep[0]["msg"]
    assert counts == [9, 7, 1]


def test_a_hard_coded_rounds_literal_never_reaches_the_input(tmp_path):
    workflow = _fill(WF_HEAD).replace(
        "--reps 1 --rounds " + ROUNDS_EXPR, "--reps 1 --rounds 4")
    rep, counts = _scan(_repo(tmp_path, workflow=workflow))
    assert len(rep) == 1
    assert "no longer interpolates its 'rounds' input" in rep[0]["msg"]
    assert counts == [9, 7, 1]


def test_a_model_path_the_standard_does_not_name_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, workflow=_fill(
        WF_HEAD, model="/data/home/lucasbai/models/other-model")))
    assert len(rep) == 1
    assert "model path" in rep[0]["msg"]
    assert counts == [9, 8, 1]


def test_a_workflow_that_stops_dispatching_the_gate_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, workflow="name: perf-gate\n"))
    assert len(rep) == 1
    assert "no longer dispatches scripts/run_gate.py" in rep[0]["msg"]
    assert counts == [1, 0, 1]

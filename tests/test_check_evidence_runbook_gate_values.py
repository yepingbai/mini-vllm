"""A107: the gate command the runbook prints must carry the gate's defaults."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

DOC = """门禁：
```bash
python scripts/run_gate.py \\
  --baseline-ref prerelease \\
  --reps 1 --rounds 4 --accuracy \\
  --out /tmp/gate
```
"""

CODE = '''parser.add_argument("--accuracy", action="store_true")
parser.add_argument("--reps", type=int, default=1, help="reps")
parser.add_argument("--rounds", type=int, default=4,
                    help="rounds")
'''


def _repo(tmp_path, doc=DOC, code=CODE):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "docs").mkdir()
    (repo / "docs" / "CYCLE_RUNBOOK.md").write_text(doc, encoding="utf-8")
    (repo / "scripts").mkdir()
    (repo / "scripts" / "run_gate.py").write_text(code, encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_runbook_gate_values(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_the_documented_gate_command_that_matches_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [4, 3, 0]


def test_a_rep_count_the_gate_does_not_default_to_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc=DOC.replace("--reps 1", "--reps 2")))
    assert len(rep) == 1
    assert "--reps 2" in rep[0]["msg"] and "--reps to 1" in rep[0]["msg"]
    assert counts == [4, 3, 1]


def test_a_round_count_the_gate_does_not_default_to_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc=DOC.replace("--rounds 4", "--rounds 8")))
    assert len(rep) == 1
    assert "--rounds 8" in rep[0]["msg"] and "--rounds to 4" in rep[0]["msg"]
    assert counts == [4, 3, 1]


def test_a_command_that_dropped_accuracy_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc=DOC.replace(" --accuracy", "")))
    assert len(rep) == 1
    assert "no longer passes --accuracy" in rep[0]["msg"]
    assert counts == [4, 2, 1]


def test_a_gate_that_stopped_defining_accuracy_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, code=CODE.replace(
        'parser.add_argument("--accuracy", action="store_true")\n', "")))
    assert len(rep) == 1
    assert "no longer" in rep[0]["msg"] and "--accuracy" in rep[0]["msg"]
    assert counts == [4, 2, 1]


def test_a_rep_setting_the_gate_stopped_carrying_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, code=CODE.replace(
        'parser.add_argument("--reps", type=int, default=1, help="reps")\n', "")))
    assert len(rep) == 1
    assert "no longer both state --reps" in rep[0]["msg"]
    assert counts == [4, 2, 1]


def test_a_runbook_without_a_gate_command_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc="门禁见上文。\n"))
    assert len(rep) == 1
    assert "no longer shows a scripts/run_gate.py invocation" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_a_tree_without_the_documents_is_not_an_error(tmp_path):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]

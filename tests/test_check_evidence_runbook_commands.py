"""A100: the commands docs/CYCLE_RUNBOOK.md documents must still be runnable."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, runbook, scripts=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "docs").mkdir()
    if runbook is not None:
        (repo / "docs" / "CYCLE_RUNBOOK.md").write_text(runbook, encoding="utf-8")
    for name, body in (scripts or {}).items():
        target = repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_runbook_commands(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


GATE = '"""gate."""\nimport argparse\np = argparse.ArgumentParser()\np.add_argument("--reps", type=int)\np.add_argument("--rounds", type=int)\np.add_argument("--accuracy", action="store_true")\n'


def test_documented_commands_that_exist_are_clean(tmp_path):
    repo = _repo(tmp_path,
                 "# Runbook\n\n```bash\npython scripts/run_gate.py --reps 1 --rounds 4 --accuracy\n```\n",
                 {"scripts/run_gate.py": GATE})
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [1, 3, 0]


def test_a_flag_the_script_rejects_is_flagged(tmp_path):
    repo = _repo(tmp_path,
                 "```bash\npython scripts/run_gate.py --reps 1 --sentinel-cases\n```\n",
                 {"scripts/run_gate.py": GATE})
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert "--sentinel-cases" in rep[0]["msg"]
    assert "no such argument" in rep[0]["msg"]
    assert counts[0] == 1
    assert counts[1] == 2
    assert counts[2] == 1


def test_a_documented_script_that_is_gone_is_flagged(tmp_path):
    repo = _repo(tmp_path, "```bash\npython scripts/run_gate.py --reps 1\n```\n")
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert "no such script" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_flags_are_only_read_from_bash_blocks(tmp_path):
    repo = _repo(tmp_path,
                 "Prose mentions `--bogus` freely.\n\n```json\n{\"cmd\": \"scripts/run_gate.py --bogus\"}\n```\n",
                 {"scripts/run_gate.py": GATE})
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_backslash_continuation_keeps_the_flag_on_the_call(tmp_path):
    repo = _repo(tmp_path,
                 "```bash\npython scripts/run_gate.py --reps 1 \\\n  --rounds 4\n```\n",
                 {"scripts/run_gate.py": GATE})
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [1, 2, 0]


def test_every_documented_script_is_read_even_when_the_first_is_broken(tmp_path):
    repo = _repo(tmp_path,
                 "```bash\npython scripts/gone.py --x\npython scripts/run_gate.py --reps 1\n```\n",
                 {"scripts/run_gate.py": GATE})
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert "gone.py" in rep[0]["msg"]
    assert counts == [2, 1, 1]


def test_a_missing_runbook_is_not_an_error(tmp_path):
    repo = _repo(tmp_path, None)
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]

"""A101: the commands docs/SCHEDULED_CYCLE_PROMPT.md spells inline must still be runnable."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, prompt="", team=None, scripts=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "docs").mkdir()
    (repo / "docs" / "SCHEDULED_CYCLE_PROMPT.md").write_text(prompt, encoding="utf-8")
    if team is not None:
        (repo / "docs" / "TEAM_PROTOCOL.md").write_text(team, encoding="utf-8")
    for name, body in (scripts or {}).items():
        target = repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_prompt_commands(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


GUARD = '"""guard."""\nimport argparse\np = argparse.ArgumentParser()\np.add_argument("--agent", default="agent1")\np.add_argument("--run-id")\n'


def test_inline_commands_that_exist_are_clean(tmp_path):
    repo = _repo(tmp_path, "1) 取锁：`python scripts/cycle_guard.py start --agent agent1`。\n",
                 scripts={"scripts/cycle_guard.py": GUARD})
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_flag_the_script_rejects_is_flagged(tmp_path):
    repo = _repo(tmp_path, "取锁：`python scripts/cycle_guard.py start --ttl`。\n",
                 scripts={"scripts/cycle_guard.py": GUARD})
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert "--ttl" in rep[0]["msg"]
    assert "no such argument" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_documented_script_that_is_gone_is_flagged(tmp_path):
    repo = _repo(tmp_path, "跑 `python scripts/cycle_guard.py release --run-id x`。\n")
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert "no such script" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_prose_and_fenced_blocks_are_not_read(tmp_path):
    repo = _repo(tmp_path, "Mention scripts/cycle_guard.py --bogus in prose.\n\n"
                           "```bash\npython scripts/cycle_guard.py start --bogus\n```\n",
                 scripts={"scripts/cycle_guard.py": GUARD})
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_the_team_protocol_is_read_as_well(tmp_path):
    repo = _repo(tmp_path, "", team="ledger 写在 `python scripts/cycle_guard.py start --agent a` 之后。\n",
                 scripts={"scripts/cycle_guard.py": GUARD})
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [1, 1, 0]


def test_each_document_is_read_even_when_the_first_is_broken(tmp_path):
    repo = _repo(tmp_path, "`python scripts/gone.py --x`\n", team="`python scripts/cycle_guard.py start --agent a`\n",
                 scripts={"scripts/cycle_guard.py": GUARD})
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert "gone.py" in rep[0]["msg"]
    assert counts == [2, 1, 1]


def test_a_missing_prompt_is_not_an_error(tmp_path):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]

"""A109: the parallel roster size the documents state must be the roster."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

ROLES = ["attn-kv", "gemm-linear", "runtime-threads", "prefill-sched",
         "decode-sampling", "memory-capacity", "api-server", "verification"]


def _table(n=8):
    lines = ["### 1.3 八个干活 Agent", "", "| # | 角色 | 主攻方向 |", "| --- | --- | --- |"]
    for i, role in enumerate(ROLES[:n], 1):
        lines.append(f"| {i} | `{role}` | x |")
    return "\n".join(lines) + "\n"


ROSTER = _table() + "\n- 8 个 agent 并行，**只读**仓库。\n"
PROMPT = "3) 并行启动 8 个只读 specialist，角色见 `docs/TEAM_PROTOCOL.md`。\n"
RUNBOOK = "并行启动 8 个只读 agent（角色见 `TEAM_PROTOCOL.md` §1.3）。\n"


def _repo(tmp_path, roster=ROSTER, prompt=PROMPT, runbook=RUNBOOK):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "docs").mkdir()
    (repo / "docs" / "TEAM_PROTOCOL.md").write_text(roster, encoding="utf-8")
    (repo / "docs" / "SCHEDULED_CYCLE_PROMPT.md").write_text(prompt, encoding="utf-8")
    (repo / "docs" / "CYCLE_RUNBOOK.md").write_text(runbook, encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_specialist_roster(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_the_stated_roster_size_that_matches_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [4, 4, 0]


def test_a_broken_index_column_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, roster=ROSTER.replace("| 3 |", "| 9 |")))
    assert len(rep) == 1
    assert "not the contiguous" in rep[0]["msg"]
    assert counts == [4, 3, 1]


def test_a_document_stating_a_size_the_roster_lacks_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, prompt=PROMPT.replace("8 个", "9 个")))
    assert len(rep) == 1
    assert "says 9 specialist(s)" in rep[0]["msg"] and "lists 8 role(s)" in rep[0]["msg"]
    assert counts == [4, 3, 1]


def test_a_document_that_stopped_stating_the_size_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, runbook="并行启动 specialist。\n"))
    assert len(rep) == 1
    assert "no longer states how many" in rep[0]["msg"]
    assert counts == [4, 3, 1]


def test_a_missing_document_is_flagged(tmp_path):
    repo = _repo(tmp_path)
    (repo / "docs" / "CYCLE_RUNBOOK.md").unlink()
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert "is gone" in rep[0]["msg"]
    assert counts == [4, 3, 1]


def test_a_missing_roster_table_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, roster="- 8 个 agent 并行。\n"))
    assert any("no longer lists the numbered specialist roster" in r["msg"] for r in rep)
    assert counts[2] == 4


def test_an_added_role_the_documents_do_not_state_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, roster=_table(9).replace(
        "verification` | x |", "verification` | x |\n| 9 | `extra` | x |")))
    assert len(rep) == 3
    assert counts[2] == 3


def test_a_tree_without_the_ledger_is_not_an_error(tmp_path):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]

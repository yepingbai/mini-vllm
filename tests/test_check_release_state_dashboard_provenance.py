"""The dashboard's provenance block must name the round whose publish wrote it."""

import json
from pathlib import Path

from scripts import check_release_state as crs

ROOT = Path(__file__).resolve().parents[1]


def tree(tmp_path, git, rows, receipt=None):
    board = tmp_path / "benchmarks" / "results" / "dashboard" / "dashboard.json"
    board.parent.mkdir(parents=True, exist_ok=True)
    board.write_text(json.dumps({"git": git}), encoding="utf-8")
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    for row in rows:
        (ledger / f"{row['run_id']}.json").write_text(json.dumps(row), encoding="utf-8")
    if receipt is not None:
        gate = tmp_path / "benchmarks" / "results" / "gates" / receipt["run_id"]
        gate.mkdir(parents=True, exist_ok=True)
        (gate / "pytest.json").write_text(json.dumps({"published": receipt}), encoding="utf-8")
    return tmp_path


def row(run_id="031952", created="2026-12-25T03:23:13+0800", branch="bench-dev-improved-031952-agent1"):
    return {"run_id": run_id, "created_at": created, "branch": branch}


def arm(root):
    return crs._dashboard_provenance_names_the_round_that_wrote_it_unbound(root)


def test_a_matching_block_agrees(tmp_path):
    git = {"branch": "b-1", "head_sha": "abcdef12", "head_subject": "x"}
    root = tree(tmp_path, git, [row(branch="b-1")], {"run_id": "031952", "final_head": "abcdef1234"})
    assert arm(root) == []


def test_another_rounds_branch_is_a_break(tmp_path):
    git = {"branch": "b-other", "head_sha": "abcdef12"}
    root = tree(tmp_path, git, [row(branch="b-1")], {"run_id": "031952", "final_head": "abcdef1234"})
    bad = arm(root)
    assert len(bad) == 1 and "b-other" in bad[0] and "b-1" in bad[0]


def test_another_rounds_head_is_a_break(tmp_path):
    git = {"branch": "b-1", "head_sha": "ffffffff"}
    root = tree(tmp_path, git, [row(branch="b-1")], {"run_id": "031952", "final_head": "abcdef1234"})
    bad = arm(root)
    assert len(bad) == 1 and "ffffffff" in bad[0]


def test_the_newest_row_is_the_one_credited(tmp_path):
    git = {"branch": "b-2", "head_sha": "beefbeef"}
    rows = [row("031952", "2026-12-25T03:23:13+0800", "b-1"),
            row("040835", "2026-12-25T04:10:00+0800", "b-2")]
    root = tree(tmp_path, git, rows, {"run_id": "040835", "final_head": "beefbeef99"})
    assert arm(root) == []


def test_an_older_row_credited_is_a_break(tmp_path):
    git = {"branch": "b-1", "head_sha": "beefbeef"}
    rows = [row("031952", "2026-12-25T03:23:13+0800", "b-1"),
            row("040835", "2026-12-25T04:10:00+0800", "b-2")]
    root = tree(tmp_path, git, rows, {"run_id": "040835", "final_head": "beefbeef99"})
    bad = arm(root)
    assert len(bad) == 1 and "b-1" in bad[0]


def test_a_missing_receipt_leaves_the_head_unjumped(tmp_path):
    git = {"branch": "b-1", "head_sha": "ffffffff"}
    assert arm(tree(tmp_path, git, [row(branch="b-1")])) == []


def test_a_receipt_without_a_published_head_leaves_it_unjumped(tmp_path):
    git = {"branch": "b-1", "head_sha": "ffffffff"}
    root = tree(tmp_path, git, [row(branch="b-1")], {"run_id": "031952"})
    assert arm(root) == []


def test_a_missing_branch_states_no_claim(tmp_path):
    git = {"head_sha": "abcdef12"}
    root = tree(tmp_path, git, [row(branch="b-1")], {"run_id": "031952", "final_head": "abcdef1234"})
    assert arm(root) == []


def test_a_missing_sha_states_no_claim(tmp_path):
    git = {"branch": "b-1"}
    root = tree(tmp_path, git, [row(branch="b-1")], {"run_id": "031952", "final_head": "abcdef1234"})
    assert arm(root) == []


def test_a_board_without_a_git_block_states_no_claim(tmp_path):
    board = tmp_path / "benchmarks" / "results" / "dashboard" / "dashboard.json"
    board.parent.mkdir(parents=True)
    board.write_text(json.dumps({"summary": {}}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_missing_board_states_no_claim(tmp_path):
    assert arm(tmp_path) == []


def test_an_unreadable_board_states_no_claim(tmp_path):
    board = tmp_path / "benchmarks" / "results" / "dashboard" / "dashboard.json"
    board.parent.mkdir(parents=True)
    board.write_text("{oops", encoding="utf-8")
    assert arm(tmp_path) == []


def test_rows_without_a_clock_are_not_ranked(tmp_path):
    git = {"branch": "b-1", "head_sha": "ffffffff"}
    rows = [{"run_id": "x", "branch": "b-1"}, {"run_id": "y", "created_at": "2026-12-25T01:00:00+0800"}]
    assert arm(tree(tmp_path, git, rows)) == []


def test_the_committed_page_credits_its_own_round():
    page = json.loads((ROOT / "benchmarks" / "results" / "dashboard" / "dashboard.json")
                      .read_text(encoding="utf-8"))
    assert page["git"]["head_sha"]
    assert arm(ROOT) == []

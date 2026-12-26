"""A104: a ledger row's prose about the archive must match the archive."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, rows):
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    for name, body in rows.items():
        (ledger / (name + ".json")).write_text(json.dumps(body), encoding="utf-8")
    return repo


def _row(rid, created, notes):
    return {"run_id": rid, "created_at": created, "decision": "rejected", "notes": notes}


def _scan(repo):
    rep, counts = [], []
    ce.check_ledger_archive_claims(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_row_that_counts_itself_right_is_clean(tmp_path):
    repo = _repo(tmp_path, {"a": _row("a", "2026-01-01T00:00:00", "Post-publish archive is 1 row.")})
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_row_that_miscounts_itself_is_flagged(tmp_path):
    repo = _repo(tmp_path, {"a": _row("a", "2026-01-01T00:00:00", "Post-publish archive is 7 rows.")})
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert "7 rows" in rep[0]["msg"] and "position 1" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_the_count_is_the_row_position_not_the_file_count(tmp_path):
    repo = _repo(tmp_path, {
        "zzz": _row("zzz", "2026-01-01T00:00:00", "archive is 1 row"),
        "aaa": _row("aaa", "2026-01-02T00:00:00", "archive is 2 rows"),
    })
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [2, 2, 0]


def test_created_at_decides_the_order_not_the_filename(tmp_path):
    repo = _repo(tmp_path, {
        "aaa": _row("aaa", "2026-01-02T00:00:00", "archive is 1 row"),
        "zzz": _row("zzz", "2026-01-01T00:00:00", "archive is 2 rows"),
    })
    rep, counts = _scan(repo)
    assert len(rep) == 2
    assert counts == [2, 0, 2]


def test_a_claim_in_the_reason_is_read_too(tmp_path):
    repo = _repo(tmp_path, {"a": {"run_id": "a", "created_at": "2026-01-01T00:00:00",
                                  "reason": "the post-publish archive is 2 rows"}})
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert counts == [1, 0, 1]


def test_a_row_without_a_claim_costs_nothing(tmp_path):
    repo = _repo(tmp_path, {"a": _row("a", "2026-01-01T00:00:00", "no numbers here")})
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_missing_archive_is_left_to_the_unscanned_error(tmp_path):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").parent.mkdir(parents=True)
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]

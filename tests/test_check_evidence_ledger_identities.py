"""A95: a ledger row's run id must be its own file name, and unique."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, files):
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    for name, body in files.items():
        text = body if isinstance(body, str) else json.dumps(body)
        (ledger / name).write_text(text, encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_ledger_identities(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_rows_named_after_themselves_are_clean(tmp_path):
    repo = _repo(tmp_path, {"001.json": {"run_id": "001"}, "002.json": {"run_id": "002"}})
    rep, counts = _scan(repo)
    assert rep == []
    assert counts[0] == 2 and counts[1] == 4 and counts[2] == 0


def test_a_copied_row_under_a_new_name_is_flagged(tmp_path):
    row = {"run_id": "033005"}
    repo = _repo(tmp_path, {"033005.json": row, "033005-r2.json": row})
    rep, counts = _scan(repo)
    assert len(rep) == 2
    assert all(r["check"] == "A95-ledger-identity-drift" for r in rep)
    assert any("not '033005-r2'" in r["msg"] for r in rep)
    assert any("double every count" in r["msg"] for r in rep)


def test_a_row_claiming_another_id_is_flagged(tmp_path):
    repo = _repo(tmp_path, {"001.json": {"run_id": "999"}})
    rep, counts = _scan(repo)
    assert len(rep) == 1 and counts[2] == 1


def test_an_unreadable_row_is_flagged(tmp_path):
    repo = _repo(tmp_path, {"001.json": "{not json"})
    rep, counts = _scan(repo)
    assert len(rep) == 1 and counts[0] == 1 and counts[1] == 0


def test_a_non_object_row_is_flagged(tmp_path):
    repo = _repo(tmp_path, {"001.json": ["x"]})
    rep, counts = _scan(repo)
    assert len(rep) == 1 and "row object" in rep[0]["msg"]


def test_non_json_entries_are_not_rows(tmp_path):
    repo = _repo(tmp_path, {"001.json": {"run_id": "001"}})
    (repo / "benchmarks" / "ledger" / "notes.txt").write_text("x", encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == [] and counts[0] == 1


def test_a_missing_archive_is_left_to_the_unscanned_error(tmp_path):
    """A deleted ledger is A10's fail-closed error; this arm stays silent."""
    repo = _repo(tmp_path, {"001.json": {"run_id": "001"}})
    import shutil
    shutil.rmtree(repo / "benchmarks" / "ledger")
    rep, counts = _scan(repo)
    assert rep == [] and counts == [0, 0, 0]

"""A110: a document a cycle is handed must not name a file that is gone."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

DOCS = ("SCHEDULED_CYCLE_PROMPT.md", "CYCLE_RUNBOOK.md", "TEAM_PROTOCOL.md", "RELEASE_STANDARD.md")


def _repo(tmp_path, texts=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "docs").mkdir()
    (repo / "docs" / "ANALYSIS_CV_SPLIT_COST.md").write_text("x\n", encoding="utf-8")
    (repo / "benchmarks" / "results").mkdir()
    (repo / "benchmarks" / "results" / "PERF_TREND.md").write_text("x\n", encoding="utf-8")
    body = texts or {name: "见 `ANALYSIS_CV_SPLIT_COST.md` 与 `PERF_TREND.md`。\n" for name in DOCS}
    for name, text in body.items():
        (repo / "docs" / name).write_text(text, encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_document_references(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_the_names_the_documents_resolve_are_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [8, 8, 0]


def test_a_name_no_file_carries_is_flagged(tmp_path):
    texts = {name: "见 `ANALYSIS_CV_SPLIT_COST.md`。\n" for name in DOCS}
    texts["CYCLE_RUNBOOK.md"] = "见 `ANALYSIS_CV_SPLIT_COST.md` 与 `ANALYSIS_GONE.md`。\n"
    rep, counts = _scan(_repo(tmp_path, texts))
    assert len(rep) == 1
    assert "names ANALYSIS_GONE.md" in rep[0]["msg"]
    assert counts == [5, 4, 1]


def test_the_release_notes_file_the_standard_tells_the_operator_to_create_is_allowed(tmp_path):
    texts = {name: "x\n" for name in DOCS}
    texts["RELEASE_STANDARD.md"] = "更新 `benchmarks/results/RELEASE_NOTES.md`。\n"
    rep, counts = _scan(_repo(tmp_path, texts))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_reference_nested_in_a_subdirectory_resolves(tmp_path):
    texts = {name: "x\n" for name in DOCS}
    texts["TEAM_PROTOCOL.md"] = "见 `PROPOSAL_GATE_CALIBRATION.md`。\n"
    repo = _repo(tmp_path, texts)
    (repo / "docs" / "plans").mkdir()
    (repo / "docs" / "plans" / "PROPOSAL_GATE_CALIBRATION.md").write_text("x\n", encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_repeated_name_is_counted_once(tmp_path):
    texts = {name: "x\n" for name in DOCS}
    texts["SCHEDULED_CYCLE_PROMPT.md"] = "`PERF_TREND.md` 和 `PERF_TREND.md`。\n"
    rep, counts = _scan(_repo(tmp_path, texts))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_missing_cycle_document_is_skipped(tmp_path):
    repo = _repo(tmp_path)
    (repo / "docs" / "CYCLE_RUNBOOK.md").unlink()
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [6, 6, 0]


def test_a_lowercase_name_is_not_treated_as_a_document_reference(tmp_path):
    texts = {name: "x\n" for name in DOCS}
    texts["TEAM_PROTOCOL.md"] = "见 `notes.md`。\n"
    rep, counts = _scan(_repo(tmp_path, texts))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_tree_without_the_ledger_is_not_an_error(tmp_path):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]

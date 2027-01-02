"""A54: a document's `file.py:NNN` must point at lines that are there."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, doc_text, files=None):
    base = tmp_path / "repo"
    (base / "benchmarks" / "ledger").mkdir(parents=True)
    (base / "benchmarks" / "ledger" / "100001.json").write_text("{}")
    gate = base / "benchmarks" / "results" / "gates" / "100001"
    gate.mkdir(parents=True)
    (gate / "no_gate.json").write_text(json.dumps({"cycle": "100001"}))
    (base / "docs").mkdir(parents=True, exist_ok=True)
    (base / "docs" / "RUNBOOK.md").write_text(doc_text)
    for rel, text in (files or {}).items():
        path = base / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return gate


def _scan(gate):
    rep, counts = [], []
    ce.check_doc_line_citations(rep, [str(gate)], counts)
    return rep, counts


SOURCE = "".join(f"line{i} = {i}\n" for i in range(1, 9))


def test_a_citation_inside_the_file_passes(tmp_path):
    rep, counts = _scan(_repo(tmp_path, "see `scripts/run_gate.py:5` for the root\n",
                              {"scripts/run_gate.py": SOURCE}))
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_a_bare_basename_resolves_to_its_one_file(tmp_path):
    rep, counts = _scan(_repo(tmp_path, "the window at `run_gate.py:3`\n",
                              {"scripts/run_gate.py": SOURCE}))
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_a_line_past_the_end_of_the_file_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, "the root at `run_gate.py:99`\n",
                              {"scripts/run_gate.py": SOURCE}))
    assert [r["check"] for r in rep] == ["A54-citation-out-of-range"]
    assert rep[0]["level"] == "WARN"
    assert "run_gate.py:99" in rep[0]["msg"]
    assert rep[0]["line"] == ":1"
    assert counts == [1, 1, 0, 1]


def test_a_range_that_runs_past_the_end_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, "the filter at `run_gate.py:3-40`\n",
                              {"scripts/run_gate.py": SOURCE}))
    assert [r["check"] for r in rep] == ["A54-citation-out-of-range"]
    assert counts == [1, 1, 0, 1]


def test_an_ambiguous_basename_is_not_guessed(tmp_path):
    rep, counts = _scan(_repo(
        tmp_path, "the scheduler at `scheduler.py:2`\n",
        {"mini_vllm/scheduler.py": SOURCE, "tests/scheduler.py": SOURCE}))
    assert [r["check"] for r in rep] == ["A54-citation-unresolved"]
    assert "2 file(s) carry that basename" in rep[0]["msg"]
    assert counts == [1, 1, 0, 1]


def test_a_doc_citing_no_code_is_not_counted(tmp_path):
    rep, counts = _scan(_repo(tmp_path, "no line numbers here: see run_gate.py\n",
                              {"scripts/run_gate.py": SOURCE}))
    assert rep == []
    assert counts == [0, 0, 0, 0]

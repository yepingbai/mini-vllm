"""A198 -- a documented command line must quote flags its parser accepts."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

GATE = ('parser.add_argument("--baseline-ref", default="prerelease")\n'
        'parser.add_argument("--rounds", type=int, default=4)\n')


def _scan(tmp_path, scripts=None, docs=None, readme=None):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    scripts = scripts if scripts is not None else {"run_gate.py": GATE}
    if docs is None:
        docs = {}
    (tmp_path / "scripts").mkdir(parents=True, exist_ok=True)
    for name, source in scripts.items():
        (tmp_path / "scripts" / name).write_text(source, encoding="utf-8")
    ddir = tmp_path / "docs"
    if docs is not None:
        ddir.mkdir(parents=True, exist_ok=True)
        for name, body in docs.items():
            (ddir / name).write_text(body, encoding="utf-8")
    if readme is not None:
        (tmp_path / "README.md").write_text(readme, encoding="utf-8")
    rep = []
    counts = []
    ce.check_doc_cli_flags(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_known_flag_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, docs={"CYCLE_RUNBOOK.md":
                                        "run `python scripts/run_gate.py --rounds 4`\n"})
    assert rep == []
    assert counts == [1, 2, 0]


def test_unknown_flag_fires(tmp_path):
    rep, counts = _scan(tmp_path, docs={"CYCLE_RUNBOOK.md":
                                        "run `python scripts/run_gate.py --roundz 4`\n"})
    assert counts == [1, 2, 1]
    assert rep[0]["check"] == "A198-doc-cli-flag"
    assert rep[0]["level"] == "WARN"
    assert "--roundz" in rep[0]["msg"]
    assert rep[0]["path"].endswith("CYCLE_RUNBOOK.md")
    assert rep[0]["line"] == 1


def test_missing_script_fires(tmp_path):
    rep, counts = _scan(tmp_path, docs={"CYCLE_RUNBOOK.md":
                                        "run `python scripts/nope.py --rounds 4`\n"})
    assert counts == [1, 1, 1]
    assert "scripts/nope.py" in rep[0]["msg"]


def test_script_line_without_flags_is_a_claim(tmp_path):
    rep, counts = _scan(tmp_path, docs={"CYCLE_RUNBOOK.md": "see `scripts/run_gate.py`\n"})
    assert rep == []
    assert counts == [1, 1, 0]


def test_readme_is_scanned(tmp_path):
    rep, counts = _scan(tmp_path, docs={},
                        readme="`python scripts/run_gate.py --bogus`\n")
    assert counts == [1, 2, 1]
    assert rep[0]["path"].endswith("README.md")


def test_flags_on_other_lines_are_not_this_lines_claim(tmp_path):
    body = "run `scripts/run_gate.py`\n\n```\n--bogus\n```\n"
    rep, counts = _scan(tmp_path, docs={"CYCLE_RUNBOOK.md": body})
    assert rep == []
    assert counts == [1, 1, 0]


def test_each_page_is_counted_once(tmp_path):
    rep, counts = _scan(tmp_path, docs={
        "a.md": "`scripts/run_gate.py --rounds 4`\n",
        "b.md": "`scripts/run_gate.py --baseline-ref prerelease`\n"})
    assert rep == []
    assert counts == [2, 4, 0]


def test_single_quoted_argument_is_found(tmp_path):
    rep, counts = _scan(tmp_path, scripts={"run_gate.py": "add_argument('--reps')\n"},
                        docs={"a.md": "`scripts/run_gate.py --reps 1`\n"})
    assert rep == []
    assert counts == [1, 2, 0]


def test_missing_scripts_directory_is_quiet(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    (tmp_path / "docs").mkdir(parents=True)
    (tmp_path / "docs" / "a.md").write_text("`scripts/run_gate.py --rounds 4`\n", encoding="utf-8")
    rep = []
    counts = []
    ce.check_doc_cli_flags(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [0, 0, 0]


def test_missing_docs_and_readme_are_quiet(tmp_path):
    rep, counts = _scan(tmp_path, docs={}, readme=None)
    assert rep == []
    assert counts == [0, 0, 0]


def test_non_markdown_docs_are_ignored(tmp_path):
    rep, counts = _scan(tmp_path, docs={}, readme=None)
    (tmp_path / "docs").mkdir(parents=True, exist_ok=True)
    (tmp_path / "docs" / "notes.txt").write_text("`scripts/run_gate.py --bad`\n", encoding="utf-8")
    ce.check_doc_cli_flags(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [0, 0, 0]


def test_other_scripts_are_not_consulted(tmp_path):
    rep, counts = _scan(tmp_path, docs={"a.md": "`scripts/record_ledger.py --run-id x`\n"})
    assert counts == [1, 1, 1]
    assert "record_ledger.py" in rep[0]["msg"]

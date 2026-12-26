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


def test_git_owned_span_is_not_this_scripts_claim(tmp_path):
    body = "the diff `git diff --numstat a..b` touches `scripts/run_gate.py`\n"
    rep, counts = _scan(tmp_path, docs={"CYCLE_RUNBOOK.md": body})
    assert rep == []
    assert counts == [1, 1, 0]


def test_span_owner_beats_the_lines_first_mention(tmp_path):
    rep, counts = _scan(tmp_path, scripts={
        "record_ledger.py": 'parser.add_argument("--run-id")\n',
        "check_evidence.py": 'parser.add_argument("--since")\n'},
        docs={"CYCLE_RUNBOOK.md":
              "`scripts/record_ledger.py` then `check_evidence --since 123456`\n"})
    assert rep == []
    assert counts == [1, 2, 0]


def test_basename_parser_reference_after_the_flag_is_consulted(tmp_path):
    rep, counts = _scan(tmp_path, scripts={
        "prelease_publish.py": 'parser.add_argument("--run-id")\n',
        "record_ledger.py": 'parser.add_argument("--decision")\n'},
        docs={"a.md": "`--decision` choices (`record_ledger.py:326`) "
                      "beside `scripts/prelease_publish.py`\n"})
    assert rep == []
    assert counts == [1, 2, 0]


def test_valid_flag_in_a_neighbouring_span_is_still_checked(tmp_path):
    body = "`python scripts/run_gate.py` (default `--roundz 4`)\n"
    rep, counts = _scan(tmp_path, docs={"CYCLE_RUNBOOK.md": body})
    assert counts == [1, 2, 1]
    assert rep[0]["check"] == "A198-doc-cli-flag"
    assert "--roundz" in rep[0]["msg"]


def test_missing_script_branch_is_unchanged(tmp_path):
    body = "`python scripts/nope.py --rounds 4` and `git diff --stat`\n"
    rep, counts = _scan(tmp_path, docs={"CYCLE_RUNBOOK.md": body})
    assert counts == [1, 1, 1]
    assert "scripts/nope.py" in rep[0]["msg"]


def test_flag_no_cited_parser_defines_still_fires(tmp_path):
    rep, counts = _scan(tmp_path, scripts={
        "run_gate.py": GATE,
        "check_evidence.py": 'parser.add_argument("--since")\n'},
        docs={"a.md": "`scripts/run_gate.py` then `check_evidence --bogus 1`\n"})
    assert counts == [1, 2, 1]
    assert "--bogus" in rep[0]["msg"]
    # A198 judges the flag against the span's parser (check_evidence.py), so the
    # message must name *that* parser and say where the line's first script went;
    # naming run_gate.py alone would state a falsehood about run_gate.py.
    assert "for scripts/check_evidence.py" in rep[0]["msg"]
    assert ("the span's parser; the line's first cited script is scripts/run_gate.py"
            in rep[0]["msg"])


def test_span_owner_same_as_first_script_has_no_divergence_note(tmp_path):
    body = "run `python scripts/run_gate.py --roundz 4`\n"
    rep, counts = _scan(tmp_path, docs={"CYCLE_RUNBOOK.md": body})
    assert counts == [1, 2, 1]
    assert "for scripts/run_gate.py," in rep[0]["msg"]
    assert "first cited script" not in rep[0]["msg"]

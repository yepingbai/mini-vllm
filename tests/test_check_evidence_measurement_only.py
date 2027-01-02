"""A243 -- a row may declare a measurement-only change instead of swearing none.

The archive's only proof for ``timed_path_untouched`` was all-or-nothing: the claim plus a
``git diff --stat`` over the timed set that prints nothing.  Two confirmed defects sit in
files that set names (``bench_cpu``'s non-independent R=2 repetitions, ``LLMEngine``'s
silent unknown-kwarg drop), so both were deferred rather than sworn falsely.  The
declaration block is the proof form for the first: the row names the measured-number
producer that moved, and the arm re-derives the confinement from git and the shipped table.

Every refusal below is a row that POSITIVELY claims the confinement, so a declaration the
arm cannot check is an ERROR and never a skip.
"""

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

INERTNESS = (
    "bench_cpu.py is not the gate harness -- scripts/run_gate.py runs bench_gate.py -- so "
    "the edit cannot move perf_index; it only rebuilds the published summary.csv, which the "
    "declaration carries so the arm can re-read the numbers the change produced."
)
CLEAN_SUMMARY = (
    "case,n_requests,output_len,wall_s,out_tok_s,status\n"
    "decode_b1,1,32,2.000000,16.000000,ok\n"
    "decode_b8,8,32,4.000000,64.000000,ok\n"
)


def _env():
    env = dict(os.environ)
    env.update({"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
                "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com",
                "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull})
    return env


def _git(repo, *args):
    return subprocess.run(["git", *args], cwd=str(repo), check=True, capture_output=True,
                          text=True, env=_env()).stdout


def _commit(repo, message):
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD").strip()


def _tree(tmp_path):
    """A real repository: ``base`` has the old bench_cpu, the row lands on top of it."""
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "benchmarks" / "results" / "gates").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "mini_vllm").mkdir()
    (repo / "benchmarks" / "bench_cpu.py").write_text("VERSION = 1\n", encoding="utf-8")
    (repo / "benchmarks" / "results" / "summary.csv").write_text(
        "case,n_requests,output_len,wall_s,out_tok_s,status\n"
        "decode_b1,1,32,1.000000,3999.54,ok\n", encoding="utf-8")
    _git(repo, "init")
    base = _commit(repo, "base")
    return repo, base


def _declaration(repo, base, name="203001-r2", summary=CLEAN_SUMMARY, bump=True,
                 **overrides):
    if bump:
        (repo / "benchmarks" / "bench_cpu.py").write_text("VERSION = 2\n", encoding="utf-8")
    (repo / "benchmarks" / "results" / "summary.csv").write_text(summary, encoding="utf-8")
    (repo / "tests" / "test_proof_witness.py").write_text(
        "def test_reps_are_independent():\n    assert True\n", encoding="utf-8")
    body = {
        "kind": "no_gate",
        "decision": "rejected",
        "perf_index": 1.0,
        "timed_path_untouched": True,
        "passed": False,
        "base_sha": base,
        "measurement_only_change": {
            "schema": "measurement-only/1",
            "base_sha": base,
            "declared_files": ["benchmarks/bench_cpu.py"],
            "rebaseline": {
                "artifact": "benchmarks/results/summary.csv",
                "rows": 2,
                "identity_violations": 0,
                "reps": 3,
            },
            "compensating_proof": {
                "kind": "test",
                "path": "tests/test_proof_witness.py",
                "test": "test_reps_are_independent",
            },
            "inertness": INERTNESS,
        },
    }
    block = overrides.pop("block", None)
    if block is not None:
        body["measurement_only_change"] = block
    for key, value in overrides.items():
        if key.startswith("moc_"):
            body["measurement_only_change"][key[4:]] = value
        else:
            body[key] = value
    gdir = repo / "benchmarks" / "results" / "gates" / name
    gdir.mkdir(parents=True, exist_ok=True)
    (gdir / "no_gate.json").write_text(json.dumps(body, indent=2), encoding="utf-8")
    (repo / "benchmarks" / "ledger" / "ledger.jsonl").write_text("", encoding="utf-8")
    _commit(repo, "cycle row")
    return repo / "benchmarks" / "ledger"


def _row(ledger, name="203001-r2"):
    return ledger.parents[1] / "benchmarks" / "results" / "gates" / name / "no_gate.json"


def _scan(ledger):
    rep, ngpar, ngmeas = [], [], []
    ce.check_no_gate_parity(rep, [str(ledger)], ngpar)
    ce.check_measurement_only_declaration(rep, [str(ledger)], ngmeas)
    return rep, ngpar, ngmeas


def _only(rep, check):
    assert len(rep) == 1, rep
    assert rep[0]["check"] == check, rep[0]
    assert rep[0]["level"] == "ERROR", rep[0]
    return rep[0]["msg"]


def test_clean_declaration_is_accepted(tmp_path):
    repo, base = _tree(tmp_path)
    ledger = _declaration(repo, base)
    rep, ngpar, ngmeas = _scan(ledger)
    assert rep == []
    assert ngmeas == [1, 1, 0]
    assert ngpar == [0, 0, 0]


def test_block_must_be_an_object(tmp_path):
    repo, base = _tree(tmp_path)
    ledger = _declaration(repo, base, moc_schema="measurement-only/1")
    path = _row(ledger)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["measurement_only_change"] = "confined, trust me"
    path.write_text(json.dumps(data), encoding="utf-8")
    _commit(repo, "malformed")
    rep, _, ngmeas = _scan(ledger)
    assert "not an object" in _only(rep, "A319-measurement-only-schema")
    assert ngmeas == [1, 0, 1]


def test_unknown_key_is_refused(tmp_path):
    repo, base = _tree(tmp_path)
    ledger = _declaration(repo, base, moc_licence="all of it")
    rep, _, ngmeas = _scan(ledger)
    msg = _only(rep, "A319-measurement-only-schema")
    assert "unknown key(s) ['licence']" in msg
    assert ngmeas == [1, 0, 1]


def test_future_schema_is_refused(tmp_path):
    repo, base = _tree(tmp_path)
    ledger = _declaration(repo, base, moc_schema="measurement-only/2")
    rep, _, ngmeas = _scan(ledger)
    msg = _only(rep, "A319-measurement-only-schema")
    assert "measurement-only/2" in msg
    assert ngmeas == [1, 0, 1]


def test_short_base_sha_is_refused(tmp_path):
    repo, base = _tree(tmp_path)
    ledger = _declaration(repo, base, moc_base_sha=base[:12])
    rep, _, ngmeas = _scan(ledger)
    assert "40-character" in _only(rep, "A319-measurement-only-base-sha")
    assert ngmeas == [1, 0, 1]


def test_unresolvable_base_is_refused(tmp_path):
    repo, base = _tree(tmp_path)
    ledger = _declaration(repo, base, base_sha="0" * 40, moc_base_sha="0" * 40)
    rep, _, ngmeas = _scan(ledger)
    assert "cannot resolve" in _only(rep, "A319-measurement-only-unverifiable")
    assert ngmeas == [1, 0, 1]


def test_declared_file_outside_licence_is_refused(tmp_path):
    repo, base = _tree(tmp_path)
    ledger = _declaration(repo, base, moc_declared_files=["mini_vllm/engine.py"])
    rep, _, ngmeas = _scan(ledger)
    assert "licenses" in _only(rep, "A319-measurement-only-declared-files")
    assert ngmeas == [1, 0, 1]


def test_declaration_beside_a_touched_gate_path_is_refused(tmp_path):
    repo, base = _tree(tmp_path)
    ledger = _declaration(repo, base, timed_path_untouched=False)
    rep, _, ngmeas = _scan(ledger)
    assert "contradict" in _only(rep, "A319-measurement-only-on-false")
    assert ngmeas == [1, 0, 1]


def test_gate_path_moving_beside_declaration_is_refused(tmp_path):
    repo, base = _tree(tmp_path)
    (repo / "mini_vllm" / "engine.py").write_text("X = 1\n", encoding="utf-8")
    ledger = _declaration(repo, base)
    rep, _, ngmeas = _scan(ledger)
    msg = _only(rep, "A319-measurement-only-harness-moved")
    assert "mini_vllm/engine.py" in msg
    assert ngmeas == [1, 0, 1]


def test_declaration_must_match_the_licensed_diff(tmp_path):
    repo, base = _tree(tmp_path)
    ledger = _declaration(repo, base, bump=False)
    rep, _, ngmeas = _scan(ledger)
    assert "moved []" in _only(rep, "A319-measurement-only-undeclared")
    assert ngmeas == [1, 0, 1]


def test_measured_index_beside_declaration_is_refused(tmp_path):
    repo, base = _tree(tmp_path)
    ledger = _declaration(repo, base, perf_index=1.03)
    rep, _, ngmeas = _scan(ledger)
    assert "perf_index=1.03" in _only(rep, "A319-measurement-only-perf-index")
    assert ngmeas == [1, 0, 1]


def test_rebaseline_must_recompute_from_the_table(tmp_path):
    repo, base = _tree(tmp_path)
    ledger = _declaration(repo, base, moc_rebaseline={
        "artifact": "benchmarks/results/summary.csv",
        "rows": 20, "identity_violations": 0, "reps": 3})
    rep, _, ngmeas = _scan(ledger)
    assert "rows=2" in _only(rep, "A319-measurement-only-rebaseline")
    assert ngmeas == [1, 0, 1]


def test_spliced_table_is_refused(tmp_path):
    repo, base = _tree(tmp_path)
    ledger = _declaration(repo, base, summary=(
        "case,n_requests,output_len,wall_s,out_tok_s,status\n"
        "decode_b1,1,32,1.000000,3999.54,ok\n"
        "decode_b8,8,32,4.000000,64.000000,ok\n"))
    rep, _, ngmeas = _scan(ledger)
    assert "identity_violations=1" in _only(rep, "A319-measurement-only-rebaseline")
    assert ngmeas == [1, 0, 1]


def test_compensating_proof_must_name_a_real_test(tmp_path):
    repo, base = _tree(tmp_path)
    ledger = _declaration(repo, base, moc_compensating_proof={
        "kind": "test", "path": "tests/test_proof_witness.py",
        "test": "test_the_defect_is_gone"})
    rep, _, ngmeas = _scan(ledger)
    assert "does not name a function" in _only(
        rep, "A319-measurement-only-compensating-proof")
    assert ngmeas == [1, 0, 1]


def test_inertness_argument_is_required(tmp_path):
    repo, base = _tree(tmp_path)
    ledger = _declaration(repo, base, moc_inertness="cannot move the index")
    rep, _, ngmeas = _scan(ledger)
    assert "character(s)" in _only(rep, "A319-measurement-only-inertness")
    assert ngmeas == [1, 0, 1]


def test_rows_without_the_key_stay_silent(tmp_path):
    """The archive's 1087 undeclared rows must cost nothing: no git call, no counter."""
    repo, base = _tree(tmp_path)
    ledger = _declaration(repo, base)
    path = _row(ledger)
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["measurement_only_change"]
    path.write_text(json.dumps(data), encoding="utf-8")
    _commit(repo, "plain row")
    rep, ngpar, ngmeas = _scan(ledger)
    assert rep == []
    assert ngmeas == [0, 0, 0]
    assert ngpar == [1, 1, 0]

"""A319 -- the measurement-only diff's left-hand side must be an ancestor of the anchor.

The credential is a single git question: does ``base_sha..anchor`` move anything the gate
executes?  ``git diff A B`` answers that for any two commits in the object store, including
commits that share no history at all -- and for two unrelated histories the answer is the
empty set whenever their trees happen to agree on the four ``GATE_TIMED_ROOTS``.  That is
exactly the shape a row which DID move the harness can arrange for itself: keep the real
``base_sha`` out of the declaration and cite a side-branch commit whose tree matches the
anchor's on the timed set.  The arm then prints ``[]`` for a diff that never happened,
which is the one answer it cannot distinguish from confinement.

``_coverage_diff`` (``scripts/check_evidence.py:20157``) already refuses this shape one
function away: it prefixes its diff with ``git merge-base --is-ancestor base anchor`` and
treats a non-ancestor as ill-posed rather than empty.  A319 now asks the same question
before it diffs, and reports the answer as ``A319-measurement-only-unverifiable`` -- the
same code the arm already uses for a base git cannot resolve at all.

Red first: ``test_base_outside_the_anchor_history_is_refused`` fails on the unpatched arm,
because the bare diff is empty and the row is accepted.  ``test_ancestor_base_still_passes``
is the control that fails if the guard is reversed rather than added.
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


def _is_ancestor(repo, older, newer):
    """True when git says ``older`` is reachable from ``newer``."""
    done = subprocess.run(["git", "merge-base", "--is-ancestor", older, newer], cwd=str(repo),
                          capture_output=True, text=True, env=_env())
    assert done.returncode in (0, 1), done.stderr
    return done.returncode == 0


def _commit(repo, message):
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD").strip()


def _branch(repo):
    return _git(repo, "symbolic-ref", "--short", "HEAD").strip()


def _tree(tmp_path):
    """A real repository whose base has an old ``bench_cpu`` and an old ``run_gate``."""
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "benchmarks" / "results" / "gates").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "mini_vllm").mkdir()
    (repo / "mini_vllm" / "engine.py").write_text("X = 0\n", encoding="utf-8")
    (repo / "scripts" / "run_gate.py").write_text("REV = 'old'\n", encoding="utf-8")
    (repo / "benchmarks" / "bench_cpu.py").write_text("VERSION = 1\n", encoding="utf-8")
    _git(repo, "init")
    return repo, _commit(repo, "base")


def _land(repo, base_sha, move_gate_path=False, name="203001-r2"):
    """Land the cycle row (plus whatever else moved) and return its anchor commit."""
    if move_gate_path:
        (repo / "scripts" / "run_gate.py").write_text("REV = 'new'\n", encoding="utf-8")
    (repo / "benchmarks" / "bench_cpu.py").write_text("VERSION = 2\n", encoding="utf-8")
    (repo / "benchmarks" / "results" / "summary.csv").write_text(CLEAN_SUMMARY, encoding="utf-8")
    (repo / "tests" / "test_proof_witness.py").write_text(
        "def test_reps_are_independent():\n    assert True\n", encoding="utf-8")
    body = {
        "kind": "no_gate",
        "decision": "rejected",
        "perf_index": 1.0,
        "timed_path_untouched": True,
        "passed": False,
        "base_sha": base_sha,
        "measurement_only_change": {
            "schema": "measurement-only/1",
            "base_sha": base_sha,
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
    gdir = repo / "benchmarks" / "results" / "gates" / name
    gdir.mkdir(parents=True, exist_ok=True)
    (gdir / "no_gate.json").write_text(json.dumps(body, indent=2), encoding="utf-8")
    (repo / "benchmarks" / "ledger" / "ledger.jsonl").write_text("", encoding="utf-8")
    return _commit(repo, "cycle row")


def _scan(repo):
    ledger = repo / "benchmarks" / "ledger"
    rep, ngpar, ngmeas = [], [], []
    ce.check_no_gate_parity(rep, [str(ledger)], ngpar)
    ce.check_measurement_only_declaration(rep, [str(ledger)], ngmeas)
    return rep, ngpar, ngmeas


def _only(rep, check):
    assert len(rep) == 1, rep
    assert rep[0]["check"] == check, rep[0]
    assert rep[0]["level"] == "ERROR", rep[0]
    return rep[0]["msg"]


def test_ancestor_base_still_passes(tmp_path):
    """The guard must not cost the honest form anything: no gate root moved, base is real."""
    repo, base = _tree(tmp_path)
    anchor = _land(repo, base)
    assert _is_ancestor(repo, base, anchor)
    rep, ngpar, ngmeas = _scan(repo)
    assert rep == []
    assert ngmeas == [1, 1, 0]
    assert ngpar == [0, 0, 0]


def test_base_outside_the_anchor_history_is_refused(tmp_path):
    """A side-branch base whose tree matches the anchor's on the timed set is not a base.

    The fixture is the attack in its most favourable form: ``forged`` is a real commit, it
    is not an ancestor of the anchor, and its ``GATE_TIMED_ROOTS`` tree is byte-identical
    to the anchor's -- so the diff the arm rests on is empty although the row's own cycle
    moved ``scripts/run_gate.py``, the judge itself.
    """
    repo, base = _tree(tmp_path)
    landed = _branch(repo)
    _git(repo, "checkout", "-q", "-b", "side")
    (repo / "scripts" / "run_gate.py").write_text("REV = 'new'\n", encoding="utf-8")
    forged = _commit(repo, "side")
    _git(repo, "checkout", "-q", landed)
    anchor = _land(repo, forged, move_gate_path=True)
    assert not _is_ancestor(repo, forged, anchor)
    # The bare diff is empty: this is what the unpatched arm read as confinement, and it is
    # also why the honest base below is refused for moving the gate path.
    assert _git(repo, "diff", "--name-only", forged, anchor, "--",
                *ce.GATE_TIMED_ROOTS).strip() == ""
    assert "scripts/run_gate.py" in _git(repo, "diff", "--name-only", base, anchor, "--",
                                         *ce.GATE_TIMED_ROOTS)
    rep, ngpar, ngmeas = _scan(repo)
    msg = _only(rep, "A319-measurement-only-unverifiable")
    assert "not an ancestor" in msg
    assert forged in msg
    assert ngmeas == [1, 0, 1]
    assert ngpar == [0, 0, 0]


def test_the_same_row_with_its_own_base_is_still_refused_for_moving_the_harness(tmp_path):
    """Control: swap the forged base back to the real one and the harness-moved rule fires.

    The two refusals are therefore distinct -- ancestry is a precondition of the diff, not a
    replacement for it.
    """
    repo, base = _tree(tmp_path)
    _land(repo, base, move_gate_path=True)
    rep, _, ngmeas = _scan(repo)
    msg = _only(rep, "A319-measurement-only-harness-moved")
    assert "scripts/run_gate.py" in msg
    assert ngmeas == [1, 0, 1]

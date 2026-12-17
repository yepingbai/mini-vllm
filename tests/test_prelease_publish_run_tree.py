"""The publish writer must record -- and refuse to fake -- the tree it certified.

``gates/<id>/pytest.json`` is where a cycle writes down which commit produced its
test counts, and until now that field was typed by hand.  Cycle 105523 amended
after its run, so its ``head``, ``run_head`` *and* ``final_head`` all named
``6c852764``, a commit no ref reaches: the record pointed at a tree nobody could
check out, and the 4561 tests it certified were attached to nothing a reader
could reproduce.  ``scripts/prelease_publish.py`` now derives the block from
``git rev-parse HEAD`` at publish time (after the amend/merge, before the publish
commit, which becomes its child and keeps it reachable) and refuses to publish a
record whose claimed commits it cannot anchor.

The functions are exercised against a real git repository in ``tmp_path``; the
``main()`` wiring is driven with the git/subprocess layers stubbed, so nothing
here touches this checkout.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import prelease_publish as pp  # noqa: E402

IDENT = ["-c", "user.email=t@t", "-c", "user.name=t"]


def _g(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *IDENT, *args],
                          capture_output=True, text=True, check=True).stdout.strip()


def _init(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _g(repo, "init", "-q")
    return repo


def _commit(repo: Path, message: str) -> str:
    _g(repo, "commit", "-q", "--allow-empty", "-m", message)
    return _g(repo, "rev-parse", "HEAD")


def _point_at(monkeypatch, repo: Path) -> Path:
    """Make the module treat ``repo`` as the checkout it publishes."""
    gates = repo / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(pp, "ROOT", repo)
    monkeypatch.setattr(pp, "GATES", gates)
    return gates


def _record(gates: Path, run_id: str, body) -> Path:
    path = gates / run_id / "pytest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body if isinstance(body, str) else json.dumps(body, indent=1, ensure_ascii=False) + "\n",
                    encoding="utf-8")
    return path


# ---------------------------------------------------------------- the stamp -- #


def test_the_stamp_is_derived_from_head(tmp_path, monkeypatch):
    repo = _init(tmp_path)
    head = _commit(repo, "one")
    _point_at(monkeypatch, repo)
    stamp, why = pp.run_tree_stamp()
    assert why is None
    assert stamp["contract"] == pp.RUN_TREE_CONTRACT
    assert stamp["final_head"] == head
    assert stamp["final_tree"] == pp.git("rev-parse", f"{head}^{{tree}}")
    assert stamp["refs_containing"] == ["refs/heads/master"] or "refs/heads/main" in stamp["refs_containing"][0]
    assert stamp["refs_containing"], "a branch contains HEAD"


def test_a_head_no_ref_reaches_is_not_stamped(tmp_path, monkeypatch):
    repo = _init(tmp_path)
    _commit(repo, "one")
    _g(repo, "checkout", "-q", "--detach")
    orphan = _commit(repo, "orphan")  # HEAD only; no branch will ever hold it
    _point_at(monkeypatch, repo)
    stamp, why = pp.run_tree_stamp()
    assert stamp is None
    assert orphan in why
    assert "not reachable from any ref" in why


def test_a_commit_sha_in_a_ref_field_is_not_a_claim(tmp_path):
    record = {
        "head": "5ba25f87dd1023a133443e4307bf689d9bc4c2f8",
        "published": {
            "contract": "run-tree-sha/1",
            "final_head": "5ba25f87dd1023a133443e4307bf689d9bc4c2f8",
            "final_tree": "0734be1416f632c4063335ca5502eff0f8d3fb2b",
            "refs_containing": ["refs/heads/prerelease"],
            "status": "recorded",
            "data_commit": "ade285513fb7b0767475e6382d2332877122b2aa",
        },
    }
    fields = [field for field, _sha in pp.run_tree_claims(record)]
    assert fields == ["head", "published.final_head", "published.data_commit"]


def test_a_non_hex_claim_is_not_a_claim(tmp_path):
    assert pp.run_tree_claims({"head": "branch x @ 5ba25f8", "run_head": 1234567}) == []


# -------------------------------------------------------------- the refusal -- #


def test_an_anchored_record_is_publishable(tmp_path, monkeypatch):
    repo = _init(tmp_path)
    head = _commit(repo, "one")
    gates = _point_at(monkeypatch, repo)
    _record(gates, "134302", {"head": head, "run_head": head[:7]})
    assert pp.run_tree_problem("134302") is None


def test_a_record_naming_an_amended_away_commit_is_refused(tmp_path, monkeypatch):
    repo = _init(tmp_path)
    first = _commit(repo, "one")
    amended = _commit(repo, "two")
    _g(repo, "reset", "-q", "--hard", first)
    head = _commit(repo, "two again")
    assert head != amended
    gates = _point_at(monkeypatch, repo)
    _record(gates, "105523", {"head": amended, "run_head": amended, "final_head": amended})
    problem = pp.run_tree_problem("105523")
    assert problem is not None
    assert "benchmarks/results/gates/105523/pytest.json" in problem
    assert amended in problem
    assert "head, run_head, final_head" in problem
    assert "no ref reaches" in problem


def test_a_record_naming_a_nonexistent_commit_is_refused(tmp_path, monkeypatch):
    repo = _init(tmp_path)
    _commit(repo, "one")
    gates = _point_at(monkeypatch, repo)
    _record(gates, "001", {"head": "deadbeef"})
    problem = pp.run_tree_problem("001")
    assert problem is not None
    assert "not a commit in this repository" in problem


def test_a_stale_published_head_cannot_be_overwritten_into_a_pass(tmp_path, monkeypatch):
    """The check runs on the record as it stands *and* as it will stand."""
    repo = _init(tmp_path)
    first = _commit(repo, "one")
    amended = _commit(repo, "two")
    _g(repo, "reset", "-q", "--hard", first)
    head = _commit(repo, "two again")
    gates = _point_at(monkeypatch, repo)
    _record(gates, "001", {"head": head, "published": {"final_head": amended}})
    problem = pp.run_tree_problem("001")
    assert problem is not None
    assert amended in problem
    assert "published.final_head" in problem


def test_a_gate_dir_without_a_pytest_record_is_not_this_check(tmp_path, monkeypatch):
    repo = _init(tmp_path)
    _commit(repo, "one")
    gates = _point_at(monkeypatch, repo)
    (gates / "001").mkdir()
    assert pp.run_tree_problem("001") is None
    assert pp.run_tree_problem("does-not-exist") is None


def test_an_unreadable_record_is_left_to_the_evidence_arm(tmp_path, monkeypatch):
    repo = _init(tmp_path)
    _commit(repo, "one")
    gates = _point_at(monkeypatch, repo)
    _record(gates, "001", "{not json")
    assert pp.run_tree_problem("001") is None
    assert pp.stamp_run_tree("001") == ([], "benchmarks/results/gates/001/pytest.json cannot be read (Expecting property name enclosed in double quotes: line 1 column 2 (char 1))")


# ----------------------------------------------------------------- writing -- #


def test_the_stamp_is_written_and_nothing_else_changes(tmp_path, monkeypatch):
    repo = _init(tmp_path)
    head = _commit(repo, "one")
    gates = _point_at(monkeypatch, repo)
    body = {
        "schema_version": 1,
        "cycle": "134302",
        "passed": 4561,
        "head": head,
        "published": {"status": "recorded", "how_verified": "typed by hand"},
    }
    path = _record(gates, "134302", body)

    changed, why = pp.stamp_run_tree("134302")

    assert why is None
    assert changed == ["contract", "final_head", "final_tree", "refs_containing"]
    written = json.loads(path.read_text(encoding="utf-8"))
    assert written["passed"] == 4561 and written["head"] == head
    assert written["published"]["status"] == "recorded"
    assert written["published"]["how_verified"] == "typed by hand"
    assert written["published"]["final_head"] == head
    assert written["published"]["contract"] == pp.RUN_TREE_CONTRACT
    assert path.read_text(encoding="utf-8").endswith("}\n")


def test_the_stamp_is_idempotent(tmp_path, monkeypatch):
    repo = _init(tmp_path)
    _commit(repo, "one")
    gates = _point_at(monkeypatch, repo)
    path = _record(gates, "134302", {"head": "5ba25f87dd1023a133443e4307bf689d9bc4c2f8"})
    # An anchored-but-different hand-written head is the record's own claim; the
    # stamp only adds its own block, so re-running must be a no-op.
    pp.stamp_run_tree("134302")
    before = path.read_bytes()
    assert pp.stamp_run_tree("134302") == ([], None)
    assert path.read_bytes() == before


def test_a_detached_head_refuses_the_write(tmp_path, monkeypatch):
    repo = _init(tmp_path)
    _commit(repo, "one")
    _g(repo, "checkout", "-q", "--detach")
    _commit(repo, "orphan")
    gates = _point_at(monkeypatch, repo)
    path = _record(gates, "001", {"head": "5ba25f87dd1023a133443e4307bf689d9bc4c2f8"})
    before = path.read_bytes()
    changed, why = pp.stamp_run_tree("001")
    assert changed == [] and why is not None
    assert path.read_bytes() == before, "a refusal must leave the record untouched"


# ------------------------------------------------------- the main() wiring -- #


class _Git:
    """Answers the four git questions ``main`` and the stamp ask."""

    def __init__(self, head: str, refs: str = "refs/heads/prerelease"):
        self.head, self.refs = head, refs
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, *argv: str, check: bool = True) -> str:
        self.calls.append(argv)
        if argv[:2] == ("rev-parse", "--abbrev-ref"):
            return "prerelease"
        if argv[:2] == ("rev-parse", "HEAD"):
            return self.head
        if argv[:1] == ("rev-parse",) and str(argv[1]).endswith("^{tree}"):
            return "0734be1416f632c4063335ca5502eff0f8d3fb2b"
        if argv[:2] == ("status", "--porcelain"):
            return "M benchmarks/results/gates/134302/pytest.json"
        return ""


@pytest.fixture()
def publishable(tmp_path, monkeypatch):
    """A tmp archive with one recorded, anchored gate dir and stubbed plumbing."""
    head = "5ba25f87dd1023a133443e4307bf689d9bc4c2f8"
    ledger = tmp_path / "benchmarks/ledger"
    ledger.mkdir(parents=True)
    (ledger / "134302.json").write_text(
        json.dumps({"run_id": "134302", "decision": "accepted", "accepted": True,
                    "perf_index": 1.052}) + "\n", encoding="utf-8")
    gates = tmp_path / "benchmarks/results/gates"
    gates.mkdir(parents=True)
    path = gates / "134302" / "pytest.json"
    path.parent.mkdir()
    path.write_text(json.dumps({"head": head}) + "\n", encoding="utf-8")

    git = _Git(head)
    writes: list[str] = []

    def fake_run(cmd, check=True):
        if cmd[:3] == ["git", "rev-parse", "HEAD"]:
            return SimpleNamespace(stdout=head + "\n", stderr="", returncode=0)
        if cmd[:3] == ["git", "cat-file", "-e"]:
            return SimpleNamespace(stdout="", stderr="", returncode=0)
        if cmd[:2] == ["git", "for-each-ref"]:
            return SimpleNamespace(stdout="refs/heads/prerelease\n", stderr="", returncode=0)
        return SimpleNamespace(stdout="", stderr="", returncode=0)

    monkeypatch.setattr(pp, "ROOT", tmp_path)
    monkeypatch.setattr(pp, "LEDGER", ledger)
    monkeypatch.setattr(pp, "GATES", gates)
    monkeypatch.setattr(pp, "VERSIONS", tmp_path / "benchmarks/results/versions")
    monkeypatch.setattr(pp, "git", git)
    monkeypatch.setattr(pp, "run", fake_run)
    monkeypatch.setattr(pp, "py", lambda *a, **k: writes.append(a[0]))
    monkeypatch.setattr(pp, "ledger_history_violations", lambda: [])
    monkeypatch.setattr(pp, "unfrozen_bundles", lambda: [])
    monkeypatch.setattr(sys, "argv", ["prelease_publish.py", "--run-id", "134302",
                                      "--no-registry", "--no-trend", "--no-dashboard"])
    return SimpleNamespace(head=head, path=path, writes=writes, git=git)


def test_the_writer_stamps_the_publish_head(publishable, monkeypatch):
    monkeypatch.setattr(pp, "run_tree_problem", lambda run_id: None)
    assert pp.main() == 0
    written = json.loads(publishable.path.read_text(encoding="utf-8"))
    assert written["published"]["final_head"] == publishable.head
    assert written["published"]["contract"] == pp.RUN_TREE_CONTRACT
    assert publishable.writes == ["scripts/version_snapshot.py"], "step 1 ran after the stamp"


def test_the_writer_refuses_an_unanchored_record_before_any_write(publishable, monkeypatch, capsys):
    monkeypatch.setattr(pp, "run_tree_problem", lambda run_id: "pytest.json names 6c85276, which no ref reaches")
    assert pp.main() == 1
    out = capsys.readouterr().out
    assert "6c85276" in out
    assert "refusing to publish" in out
    assert publishable.writes == []
    assert json.loads(publishable.path.read_text(encoding="utf-8")) == {"head": publishable.head}


def test_check_mode_never_writes_the_stamp(publishable, monkeypatch):
    monkeypatch.setattr(pp, "run_tree_problem", lambda run_id: None)
    monkeypatch.setattr(pp, "stale_derived_paths", lambda provenances: [])
    # The fixture fabricates a registry, so the pin invariant (derived G4 set vs
    # MEASURED_UNSTABLE) is not its subject and would refuse before the stamp;
    # the pin has its own tests in test_prelease_pin_preflight_precedes_freeze.py.
    monkeypatch.setattr(pp, "unstable_pin_problem", lambda registry: None)
    monkeypatch.setattr(sys, "argv", ["prelease_publish.py", "--run-id", "134302", "--check"])
    assert pp.main() == 0
    assert json.loads(publishable.path.read_text(encoding="utf-8")) == {"head": publishable.head}


# ------------------------------- what the stamp certifies: tested, or merely HEAD -- #


def _write_commit(repo: Path, rel: str, text: str, message: str) -> str:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    _g(repo, "add", "-A")
    return _commit(repo, message)


def test_a_source_edit_after_the_run_refuses_the_publish(tmp_path, monkeypatch):
    """Reachability is not enough: the stamp must certify the tree that was measured."""
    repo = _init(tmp_path)
    run_head = _write_commit(repo, "mini_vllm/core.py", "x = 1\n", "the measured tree")
    head = _write_commit(repo, "mini_vllm/core.py", "x = 2\n", "an edit the gate never ran")
    gates = _point_at(monkeypatch, repo)
    _record(gates, "121713", {"run_head": run_head})
    problem = pp.run_tree_problem("121713", gates_dir=gates)
    assert problem is not None, "a source edit after the run was stamped as certified"
    assert "mini_vllm/core.py" in problem
    assert run_head[:8] in problem and head[:8] in problem
    assert "re-gated" in problem


def test_artifact_and_prose_commits_after_the_run_still_publish(tmp_path, monkeypatch):
    """The ordinary publish commit (renders + runbook prose) is not drift."""
    repo = _init(tmp_path)
    run_head = _write_commit(repo, "mini_vllm/core.py", "x = 1\n", "the measured tree")
    _write_commit(repo, "benchmarks/results/gates/121713/pytest.json", "{}\n", "artifacts")
    _write_commit(repo, "docs/CYCLE_RUNBOOK.md", "section\n", "the cycle prose")
    gates = _point_at(monkeypatch, repo)
    _record(gates, "121713", {"run_head": run_head})
    assert pp.run_tree_problem("121713", gates_dir=gates) is None


def test_an_abbreviated_run_head_is_resolved_before_the_diff(tmp_path, monkeypatch):
    repo = _init(tmp_path)
    run_head = _write_commit(repo, "mini_vllm/core.py", "x = 1\n", "the measured tree")
    head = _write_commit(repo, "mini_vllm/engine.py", "y = 1\n", "untested")
    _point_at(monkeypatch, repo)
    assert pp.source_drift_problem({"run_head": run_head[:8]}, head) is not None
    assert pp.source_drift_problem({"head": run_head[:8]}, run_head) is None


def test_a_record_without_a_resolvable_tested_head_keeps_todays_verdict(tmp_path, monkeypatch):
    """Degradation matches 0f: silence, not an invented accusation."""
    repo = _init(tmp_path)
    head = _write_commit(repo, "mini_vllm/core.py", "x = 1\n", "the measured tree")
    gates = _point_at(monkeypatch, repo)
    _record(gates, "121713", {})
    assert pp.run_tree_problem("121713", gates_dir=gates) is None
    assert pp.source_drift_problem({}, head) is None
    assert pp.source_drift_problem({"run_head": "deadbeef" * 5}, head) is None


def test_no_archived_publish_stamped_source_the_gate_never_ran():
    """Calibration: the refusal must fire on the archive it was derived from, never."""
    repo = Path(pp.__file__).resolve().parent.parent
    gates = repo / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        pytest.skip("no archive in this checkout")
    checked = 0
    for path in sorted(gates.glob("*/pytest.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        block = record.get("published") if isinstance(record, dict) else None
        if not isinstance(block, dict):
            continue
        head = block.get("final_head")
        if not isinstance(head, str):
            continue
        checked += 1
        problem = pp.source_drift_problem(record, head)
        assert problem is None, "%s: %s" % (path, problem)
    assert checked >= 50, "only %d published block(s) found; the census stopped reading" % checked


# --------------------------- gates/ belongs to a run, not to the publish at large -- #


def test_a_foreign_gate_directory_after_the_run_refuses_the_publish(tmp_path, monkeypatch):
    """The publish does not own another cycle's evidence, even though it owns ``gates/``.

    ``benchmarks/results/`` is a derived root, so :func:`publication_owned` owns the
    whole subtree -- but ``gates/`` is one directory per run, and a commit that
    carries ``gates/<other>/...`` between the tested tree and HEAD carries evidence
    a *different* cycle produced.  Stamping ``final_head`` over it publishes another
    run's numbers under this run's certificate.
    """
    repo = _init(tmp_path)
    run_head = _write_commit(repo, "mini_vllm/core.py", "x = 1\n", "the measured tree")
    _write_commit(repo, "benchmarks/results/gates/999999/comparison.json", "{}\n",
                  "another cycle's evidence")
    gates = _point_at(monkeypatch, repo)
    _record(gates, "121713", {"run_head": run_head})
    problem = pp.run_tree_problem("121713", gates_dir=gates)
    assert problem is not None, "a foreign gate directory was adopted as this publish's own"
    assert "benchmarks/results/gates/999999/comparison.json" in problem
    # only the foreign path drifted; the run's own record is what is being published
    assert "changes 1 path(s)" in problem


def test_this_runs_own_gate_directory_after_the_run_still_publishes(tmp_path, monkeypatch):
    """The control: the run's *own* gate directory is exactly what a publish adds."""
    repo = _init(tmp_path)
    run_head = _write_commit(repo, "mini_vllm/core.py", "x = 1\n", "the measured tree")
    _write_commit(repo, "benchmarks/results/gates/121713/pytest.json", "{}\n", "this run's evidence")
    gates = _point_at(monkeypatch, repo)
    _record(gates, "121713", {"run_head": run_head})
    assert pp.run_tree_problem("121713", gates_dir=gates) is None


def test_a_calibration_gate_directory_after_the_run_still_publishes(tmp_path, monkeypatch):
    """``gates/`` also holds hand-made calibration dirs, which belong to no cycle."""
    repo = _init(tmp_path)
    run_head = _write_commit(repo, "mini_vllm/core.py", "x = 1\n", "the measured tree")
    _write_commit(repo, "benchmarks/results/gates/aa_calibration/gate_aa3/comparison.json",
                  "{}\n", "an A/A calibration gate")
    gates = _point_at(monkeypatch, repo)
    _record(gates, "121713", {"run_head": run_head})
    assert pp.run_tree_problem("121713", gates_dir=gates) is None


def test_naming_a_run_narrows_only_the_gate_root():
    """The scope is one root deep: every other projection stays owned, run or not."""
    owned = ["benchmarks/results/GATE_REGISTRY.md",
             "benchmarks/results/PERF_TREND.md",
             "benchmarks/results/dashboard/dashboard.json",
             "benchmarks/results/gates",              # the root itself, not a child
             "benchmarks/results/versions/v011/gate_registry.json",
             "benchmarks/results/gates/aa_calibration/x.json",
             "benchmarks/results/gates/060531/no_gate.json",
             "benchmarks/ledger/060531.json",
             "benchmarks/figs/perf_trend.svg",
             "benchmarks/PERF_TREND.md",
             "docs/CYCLE_RUNBOOK.md"]
    for path in owned:
        assert pp.publication_owned(path, "060531"), path
        assert pp.publication_owned(path), path
    foreign = ["benchmarks/results/gates/023039/no_gate.json",
               "benchmarks/results/gates/111224/pytest.json"]
    for path in foreign:
        assert not pp.publication_owned(path, "060531"), path
        assert pp.publication_owned(path), "without a run the old wholesale verdict must hold: " + path
    # source is source, named run or not
    for path in ("benchmarks/make_trend.py", "mini_vllm/layers/attention.py", "scripts/run_gate.py"):
        assert not pp.publication_owned(path, "060531"), path
        assert not pp.publication_owned(path), path


def test_no_archived_publish_carried_a_foreign_gate_directory():
    """Calibration with the run forwarded: the new refusal must fire on the archive, never."""
    repo = Path(pp.__file__).resolve().parent.parent
    gates = repo / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        pytest.skip("no archive in this checkout")
    checked = 0
    for path in sorted(gates.glob("*/pytest.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        block = record.get("published") if isinstance(record, dict) else None
        if not isinstance(block, dict):
            continue
        head = block.get("final_head")
        if not isinstance(head, str):
            continue
        checked += 1
        problem = pp.source_drift_problem(record, head, path.parent.name)
        assert problem is None, "%s: %s" % (path, problem)
    assert checked >= 50, "only %d published block(s) found; the census stopped reading" % checked


# --------------------------------- the published pair names one commit's tree -- #


def _published_pair(repo: Path, run_id: str, gates: Path, head: str, tree: str) -> str:
    _record(gates, run_id, {"head": head, "published": {"final_head": head, "final_tree": tree}})
    return str(gates / run_id / "pytest.json")


def test_a_published_tree_from_another_commit_is_refused(tmp_path, monkeypatch):
    """``final_head`` and ``final_tree`` are stamped as a pair and never compared."""
    repo = _init(tmp_path)
    first = _write_commit(repo, "a.txt", "1\n", "one")
    second = _write_commit(repo, "a.txt", "2\n", "two")
    tree_first = _g(repo, "rev-parse", first + "^{tree}")
    tree_second = _g(repo, "rev-parse", second + "^{tree}")
    assert tree_first != tree_second
    gates = _point_at(monkeypatch, repo)
    _published_pair(repo, "001", gates, second, tree_first)
    problem = pp.run_tree_problem("001", gates_dir=gates)
    assert problem is not None, "a record whose final_tree belongs to another commit was publishable"
    assert tree_first in problem and second in problem
    assert "published.final_tree" in problem


def test_a_published_pair_from_the_same_commit_is_publishable(tmp_path, monkeypatch):
    repo = _init(tmp_path)
    head = _write_commit(repo, "a.txt", "1\n", "one")
    tree = _g(repo, "rev-parse", head + "^{tree}")
    gates = _point_at(monkeypatch, repo)
    _published_pair(repo, "002", gates, head, tree)
    assert pp.run_tree_problem("002", gates_dir=gates) is None


def test_an_unresolvable_published_tree_keeps_todays_verdict(tmp_path, monkeypatch):
    """Degradation matches 0f: reachability is the other check's turf."""
    repo = _init(tmp_path)
    head = _write_commit(repo, "a.txt", "1\n", "one")
    gates = _point_at(monkeypatch, repo)
    _published_pair(repo, "003", gates, head, "deadbeefdeadbeefdeadbeefdeadbeefdeadbeef")
    assert pp.run_tree_problem("003", gates_dir=gates) is None


def test_a_declared_tree_that_is_not_a_tree_object_keeps_todays_verdict(tmp_path, monkeypatch):
    repo = _init(tmp_path)
    head = _write_commit(repo, "a.txt", "1\n", "one")
    blob = _g(repo, "rev-parse", head + ":a.txt")
    gates = _point_at(monkeypatch, repo)
    _published_pair(repo, "004", gates, head, blob)
    assert pp.run_tree_problem("004", gates_dir=gates) is None


def test_no_archived_publish_declared_another_commits_tree():
    """Calibration: the refusal must fire on the archive it was derived from, never."""
    repo = Path(pp.__file__).resolve().parent.parent
    gates = repo / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        pytest.skip("no archive in this checkout")
    pairs = 0
    for path in sorted(gates.glob("*/pytest.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        block = record.get("published") if isinstance(record, dict) else None
        if not isinstance(block, dict):
            continue
        problem = pp.published_tree_problem(record)
        assert problem is None, path.parent.name + ": " + str(problem)
        if isinstance(block.get("final_head"), str) and isinstance(block.get("final_tree"), str):
            pairs += 1
    assert pairs >= 60, "only %d published pairs found; the archive moved" % pairs

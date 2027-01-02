"""A317 -- a published record's changed_files must cover the diff it shipped."""

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

BASE = "4b99fed4d6b755affa81043b7f6ff3fe9aa208fc"
ANCHOR = "aedee70d0d1f2a7e0d1b0bb6f2e2fbb3c1a5f0a1"


def _tree(tmp_path, run, artifact, published=True, record=True, name="repo"):
    """A tmp archive with one gate dir; returns the path handed to the checker."""
    root = tmp_path / name
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    pytest_row = {"published": {"final_head": ANCHOR}} if published else {"head": ANCHOR}
    (gate / "pytest.json").write_text(json.dumps(pytest_row), encoding="utf-8")
    (gate / "no_gate.json").write_text(json.dumps(artifact), encoding="utf-8")
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    if record:
        (ledger / (run + ".json")).write_text(json.dumps({"run_id": run}), encoding="utf-8")
    return str(ledger / "index.json")


def _artifact(declared, base=BASE, regenerated=None):
    row = {"base_sha": base, "changed_files": declared}
    if regenerated is not None:
        row["regenerated_artifacts_by_publish"] = regenerated
    return row


def _scan(tmp_path, run, artifact, shipped, anchor=ANCHOR, published=True, record=True):
    calls = []

    def fake_anchor(repo, rel):
        calls.append(("anchor", rel))
        return anchor

    def fake_diff(repo, base, got_anchor):
        calls.append(("diff", base, got_anchor))
        return None if shipped is None else sorted(shipped)

    saved = (ce._coverage_anchor, ce._coverage_diff)
    ce._coverage_anchor, ce._coverage_diff = fake_anchor, fake_diff
    try:
        rep = []
        counts = []
        ce.check_gate_changed_files_coverage(rep, [_tree(tmp_path, run, artifact,
                                                        published=published, record=record)],
                                             counts)
    finally:
        ce._coverage_anchor, ce._coverage_diff = saved
    return rep, counts, calls


def test_a_fully_declared_record_is_clean(tmp_path):
    rep, counts, calls = _scan(tmp_path, "181715",
                               _artifact(["a.py", "benchmarks/ledger/181715.json"]),
                               ["a.py", "benchmarks/ledger/181715.json"])
    assert counts == [1, 1, 0, 0]
    assert rep == []
    assert calls[0] == ("anchor", os.path.join("benchmarks", "ledger", "181715.json"))


def test_an_undeclared_shipped_file_is_a_warning(tmp_path):
    rep, counts, _calls = _scan(tmp_path, "211602",
                                _artifact(["a.py"]),
                                ["a.py", "benchmarks/ledger/211602.json"])
    assert counts == [1, 0, 1, 0]
    assert len(rep) == 1
    assert rep[0]["check"] == "A317-changed-files-coverage"
    assert rep[0]["level"] == "WARN"
    assert "benchmarks/ledger/211602.json" in rep[0]["msg"]
    assert "a.py" not in rep[0]["msg"].split("undeclared")[-1]


def test_a_record_without_the_published_block_is_not_enrolled(tmp_path):
    rep, counts, calls = _scan(tmp_path, "121851", _artifact(["a.py"]), ["a.py"],
                               published=False)
    assert counts == [0, 0, 0, 0]
    assert rep == []
    assert calls == []


def test_a_path_only_publish_rewrote_is_not_required(tmp_path):
    rep, counts, _calls = _scan(
        tmp_path, "002315",
        _artifact(["a.py"], regenerated=["benchmarks/results/dashboard/index.html"]),
        ["a.py", "benchmarks/results/dashboard/index.html"])
    assert counts == [1, 1, 0, 0]
    assert rep == []


def test_a_declared_but_unshipped_path_is_not_an_offence(tmp_path):
    """Coverage, not equality: 13 of 63 rows declare a name their anchor lacks."""
    rep, counts, _calls = _scan(tmp_path, "200748",
                                _artifact(["a.py", "docs/CYCLE_RUNBOOK.md"]),
                                ["a.py"])
    assert counts == [1, 1, 0, 0]
    assert rep == []


def test_an_unclassifiable_anchor_is_skipped_not_accused(tmp_path):
    rep, counts, _calls = _scan(tmp_path, "181715", _artifact(["a.py"]), ["a.py", "b.py"],
                                anchor=None)
    assert counts == [1, 0, 0, 1]
    assert rep == []


def test_an_unclassifiable_diff_is_skipped_not_accused(tmp_path):
    rep, counts, _calls = _scan(tmp_path, "181715", _artifact(["a.py"]), None)
    assert counts == [1, 0, 0, 1]
    assert rep == []


def test_a_record_file_that_does_not_exist_is_skipped(tmp_path):
    rep, counts, _calls = _scan(tmp_path, "181715", _artifact(["a.py"]), ["a.py", "b.py"],
                                record=False)
    assert counts == [1, 0, 0, 1]
    assert rep == []


def test_a_missing_base_sha_is_skipped(tmp_path):
    rep, counts, _calls = _scan(tmp_path, "181715", _artifact(["a.py"], base=None), ["a.py"])
    assert counts == [1, 0, 0, 1]
    assert rep == []


def test_a_record_without_changed_files_is_skipped(tmp_path):
    rep, counts, _calls = _scan(tmp_path, "181715", {"base_sha": BASE}, ["a.py"])
    assert counts == [1, 0, 0, 1]
    assert rep == []


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                          check=False)


def _init(tmp_path):
    repo = tmp_path / "gitrepo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "t")
    return repo


def _commit(repo, files, message):
    for name, body in files.items():
        target = repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD").stdout.strip()


def test_the_anchor_is_the_commit_that_last_touched_the_record(tmp_path):
    repo = _init(tmp_path)
    _commit(repo, {"a.py": "1"}, "base")
    first = _commit(repo, {"b.py": "1"}, "other cycle")
    record = _commit(repo, {"benchmarks/ledger/181715.json": "{}"}, "archive")
    later = _commit(repo, {"benchmarks/ledger/181716.json": "{}"}, "next cycle")
    assert ce._coverage_anchor(str(repo), "benchmarks/ledger/181715.json") == record
    assert record != first and record != later


def test_the_anchor_steps_past_a_merge_to_the_commit_that_changed_the_file(tmp_path):
    """A later merge does not become the anchor: the diff it is compared to is the change's."""
    repo = _init(tmp_path)
    _commit(repo, {"a.py": "1"}, "base")
    _git(repo, "checkout", "-q", "-b", "side")
    side = _commit(repo, {"benchmarks/ledger/181715.json": "{}"}, "archive on side")
    _git(repo, "checkout", "-q", "master")
    _commit(repo, {"c.py": "1"}, "main line")
    _git(repo, "merge", "-q", "--no-ff", "side", "-m", "merge")
    merged = _git(repo, "rev-parse", "HEAD").stdout.strip()
    assert merged != side
    assert ce._coverage_anchor(str(repo), "benchmarks/ledger/181715.json") == side


def test_an_anchor_that_git_reports_as_a_merge_is_not_classifiable(monkeypatch):
    """A merge resolution can be the last change to a file; it has no one diff."""
    merged = "a" * 40
    answers = {
        ("log", "-1", "--format=%H", "--", "r.json"): merged + "\n",
        ("rev-list", "--parents", "-n", "1", merged): merged + " " + "b" * 40 + " " + "c" * 40 + "\n",
    }

    def fake(repo, args, timeout=300):
        return answers.get(tuple(args))

    monkeypatch.setattr(ce, "_git_answer", fake)
    assert ce._coverage_anchor("/nowhere", "r.json") is None


def test_the_diff_is_the_shipped_name_set(tmp_path):
    repo = _init(tmp_path)
    base = _commit(repo, {"a.py": "1"}, "base")
    anchor = _commit(repo, {"a.py": "2", "b/c.py": "1"}, "ship")
    assert ce._coverage_diff(str(repo), base, anchor) == ["a.py", "b/c.py"]


def test_a_base_that_is_not_an_ancestor_is_not_classifiable(tmp_path):
    repo = _init(tmp_path)
    base = _commit(repo, {"a.py": "1"}, "base")
    anchor = _commit(repo, {"b.py": "1"}, "anchor")
    _git(repo, "checkout", "-q", "-b", "fork", base)
    forked = _commit(repo, {"c.py": "1"}, "forked")
    _git(repo, "checkout", "-q", "master")
    assert ce._coverage_diff(str(repo), forked, anchor) is None
    assert ce._coverage_diff(str(repo), base, anchor) == ["b.py"]


def test_a_record_cannot_exempt_its_own_gate_artifact(tmp_path):
    """A317 honours only what publish renders, not whatever the record names.

    ``regenerated_artifacts_by_publish`` is authored by the same record the arm
    judges, so reading it verbatim let a cycle subtract a path it shipped from
    the set it must declare.  ``gates/211602`` names its own
    ``benchmarks/results/gates/211602/pytest.json`` beside a real projection,
    and that claim alone hid the omission; a dashboard file stays exempt.
    """
    rep, counts, _calls = _scan(
        tmp_path, "211602",
        _artifact(["a.py"], regenerated=[
            "benchmarks/results/dashboard/index.html",
            "benchmarks/results/gates/211602/pytest.json",
        ]),
        ["a.py", "benchmarks/results/dashboard/index.html",
         "benchmarks/results/gates/211602/pytest.json"])
    assert counts == [1, 0, 1, 0]
    assert len(rep) == 1
    assert "gates/211602/pytest.json" in rep[0]["msg"]
    assert "dashboard/index.html" not in rep[0]["msg"]


def test_a_record_cannot_exempt_its_own_ledger_row(tmp_path):
    """The ledger row and the round's own artifacts are what a record declares."""
    rep, counts, _calls = _scan(
        tmp_path, "211602",
        _artifact(["a.py"], regenerated=["benchmarks/ledger/211602.json"]),
        ["a.py", "benchmarks/ledger/211602.json"])
    assert counts == [1, 0, 1, 0]
    assert "benchmarks/ledger/211602.json" in rep[0]["msg"]


def test_the_projection_predicate_matches_the_publisher():
    """The duplicated constants cannot drift away from the writer's own tuples."""
    import prelease_publish as pp

    assert ce.PUBLICATION_PROJECTION_PREFIXES == pp.PUBLICATION_PROJECTION_PREFIXES
    assert ce.PUBLICATION_PROJECTION_FILES == pp.PUBLICATION_PROJECTION_FILES
    samples = [
        "benchmarks/results/dashboard/index.html",
        "benchmarks/results/figs/perf_trend.svg",
        "benchmarks/results/versions/v011/manifest.json",
        "benchmarks/results/GATE_REGISTRY.md",
        "benchmarks/results/PERF_TREND.md",
        "benchmarks/results/gate_registry.json",
        "benchmarks/results/gates/211602/pytest.json",
        "benchmarks/ledger/211602.json",
        "docs/CYCLE_RUNBOOK.md",
        "benchmarks/results/dashboard",
    ]
    for name in samples:
        assert ce._is_publication_projection(name) == pp.is_projection(name), name

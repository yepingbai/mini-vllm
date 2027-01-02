"""A309 -- a gate artifact's base_sha must name a commit this repo still holds."""

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _repo(tmp_path, gates, name="repo"):
    root = tmp_path / name
    (root / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    for run, name, body in gates:
        target = root / "benchmarks" / "results" / "gates" / run / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body if isinstance(body, str) else json.dumps(body), encoding="utf-8")
    return str(root / "benchmarks" / "ledger" / "x.json")


def _scan(tmp_path, gates, missing=()):
    calls = []

    def fake_unresolved(repo, shas):
        calls.append(list(shas))
        return {s for s in shas if s in missing}

    real = ce._unresolved_shas
    ce._unresolved_shas = fake_unresolved
    try:
        rep = []
        counts = []
        ce.check_gate_base_sha(rep, [_repo(tmp_path, gates)], counts)
    finally:
        ce._unresolved_shas = real
    return rep, counts, calls


def test_a_resolvable_sha_is_clean(tmp_path):
    rep, counts, _calls = _scan(tmp_path, [("001", "no_gate.json", {"base_sha": "abc1234"})])
    assert counts == [1, 1, 0]
    assert rep == []


def test_an_unresolvable_sha_warns(tmp_path):
    rep, counts, _calls = _scan(tmp_path, [("001", "no_gate.json", {"base_sha": "deadbee"})],
                                missing=("deadbee",))
    assert counts == [1, 0, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A309-gate-base-sha"
    assert rep[0]["level"] == "WARN"
    assert rep[0]["path"].endswith("001/no_gate.json")


def test_an_artifact_without_a_base_sha_is_skipped(tmp_path):
    rep, counts, _calls = _scan(tmp_path, [("001", "no_gate.json", {"cycle": "001"})])
    assert counts == [0, 0, 0]
    assert rep == []


def test_a_non_dict_body_is_skipped(tmp_path):
    rep, counts, _calls = _scan(tmp_path, [("001", "no_gate.json", ["base_sha", "abc1234"])])
    assert counts == [0, 0, 0]


def test_a_malformed_body_is_skipped(tmp_path):
    rep, counts, _calls = _scan(tmp_path, [("001", "no_gate.json", "{not json")])
    assert counts == [0, 0, 0]


def test_only_the_two_gate_names_are_read(tmp_path):
    rep, counts, _calls = _scan(tmp_path, [("001", "other.json", {"base_sha": "abc1234"}),
                                           ("001", "no_gate.json", {"base_sha": "abc1234"})])
    assert counts == [1, 1, 0]


def test_a_comparison_artifact_is_read(tmp_path):
    rep, counts, _calls = _scan(tmp_path, [("001", "comparison.json", {"base_sha": "abc1234"})])
    assert counts == [1, 1, 0]


def test_the_shas_are_asked_about_in_one_batch(tmp_path):
    rep, counts, calls = _scan(tmp_path, [("001", "no_gate.json", {"base_sha": "abc1234"}),
                                          ("002", "no_gate.json", {"base_sha": "abc1234"})])
    assert counts == [2, 2, 0]
    assert calls == [["abc1234", "abc1234"]]
    assert {"abc1234"} == set(calls[0])


def test_a_repeated_unresolvable_sha_warns_for_each_artifact(tmp_path):
    rep, counts, _calls = _scan(tmp_path, [("001", "no_gate.json", {"base_sha": "deadbee"}),
                                           ("002", "comparison.json", {"base_sha": "deadbee"})],
                                missing=("deadbee",))
    assert counts == [2, 0, 2]
    assert len(rep) == 2


def test_a_surrounding_space_is_not_part_of_the_sha(tmp_path):
    rep, counts, calls = _scan(tmp_path, [("001", "no_gate.json", {"base_sha": " abc1234 "})])
    assert counts == [1, 1, 0]
    assert calls == [["abc1234"]]


def test_a_non_string_base_sha_is_skipped(tmp_path):
    rep, counts, _calls = _scan(tmp_path, [("001", "no_gate.json", {"base_sha": 1234567})])
    assert counts == [0, 0, 0]


def test_the_counts_are_reset_between_runs(tmp_path):
    counts = [9, 9, 9]
    rep = []
    real = ce._unresolved_shas
    ce._unresolved_shas = lambda repo, shas: set()
    try:
        ce.check_gate_base_sha(rep, [_repo(tmp_path, [("001", "no_gate.json", {"base_sha": "abc1234"})])], counts)
        assert counts == [1, 1, 0]
        ce.check_gate_base_sha(rep, [_repo(tmp_path, [], name="empty")], counts)
        assert counts == [0, 0, 0]
    finally:
        ce._unresolved_shas = real


def test_no_ledger_root_reads_nothing(tmp_path):
    rep = []
    counts = []
    ce.check_gate_base_sha(rep, [str(tmp_path / "nowhere" / "x.json")], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_git_answers_for_this_repository(tmp_path):
    repo = tmp_path / "gitrepo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t",
                    "commit", "-q", "--allow-empty", "-m", "one"], check=True)
    head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                          capture_output=True, text=True, check=True).stdout.strip()
    assert ce._unresolved_shas(str(repo), [head[:7], head]) == set()
    assert ce._unresolved_shas(str(repo), ["deadbeef"]) == {"deadbeef"}
    assert ce._unresolved_shas(str(repo), []) == set()

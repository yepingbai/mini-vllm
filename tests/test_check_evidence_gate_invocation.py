"""A75: the command line a row records must name what the row credits."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

MODEL = "/data/home/lucasbai/models/Qwen3-0.6B"
DEFAULT = "REPO-ROOT"


def _repo(tmp_path, rows=None):
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    for name, row in (rows or {}).items():
        cand = row.get("candidate")
        if isinstance(cand, dict) and cand.get("repo") == DEFAULT:
            cand["repo"] = str(repo)
        (ledger / f"{name}.json").write_text(json.dumps(row), encoding="utf-8")
    return repo, ledger


def _row(run_id, argv, ref="prerelease", model=MODEL, repo=DEFAULT):
    return {
        "run_id": run_id,
        "provenance": {"argv": argv},
        "baseline": {"ref": ref},
        "model": {"path": model},
        "candidate": {"repo": repo},
    }


ARGV = ["/x/scripts/run_gate.py", "--baseline-ref", "prerelease",
        "--candidate-repo", ".", "--model", MODEL, "--reps", "1"]


def _scan(ledger):
    rep, counts = [], []
    ce.check_gate_invocation(rep, [str(ledger)], counts)
    return rep, counts


def test_a_transcript_that_names_the_row_is_clean(tmp_path):
    _, ledger = _repo(tmp_path, {"120000": _row("120000", ARGV)})
    rep, counts = _scan(ledger)
    assert rep == []
    assert counts == [1, 3, 0]


def test_another_baseline_ref_is_flagged(tmp_path):
    _, ledger = _repo(tmp_path, {"120000": _row("120000", ARGV, ref="main")})
    rep, counts = _scan(ledger)
    assert len(rep) == 1
    assert rep[0]["check"] == "A75-gate-invocation-drift"
    assert rep[0]["level"] == "WARN"
    assert "--baseline-ref" in rep[0]["msg"] and "main" in rep[0]["msg"]
    assert counts == [1, 3, 1]


def test_another_model_path_is_flagged(tmp_path):
    _, ledger = _repo(tmp_path, {"120000": _row("120000", ARGV, model="/models/other")})
    rep, counts = _scan(ledger)
    assert len(rep) == 1
    assert "--model" in rep[0]["msg"]
    assert counts == [1, 3, 1]


def test_another_candidate_repo_is_flagged(tmp_path):
    argv = list(ARGV)
    argv[argv.index("--candidate-repo") + 1] = "/tmp/other"
    _, ledger = _repo(tmp_path, {"120000": _row("120000", argv, repo="/tmp/elsewhere")})
    rep, counts = _scan(ledger)
    assert len(rep) == 1
    assert "--candidate-repo" in rep[0]["msg"]
    assert counts == [1, 3, 1]


def test_a_relative_repo_against_a_copy_is_skipped_not_accused(tmp_path):
    """An archive copied out of its checkout cannot resolve '.' against it."""
    _, ledger = _repo(tmp_path, {"120000": _row("120000", ARGV, repo="/data/elsewhere/repo")})
    rep, counts = _scan(ledger)
    assert rep == []
    assert counts == [1, 2, 0]


def test_a_relative_candidate_repo_names_the_same_tree(tmp_path):
    repo, ledger = _repo(tmp_path, {"120000": _row("120000", ARGV)})
    row = _row("120000", ["--candidate-repo", ".."], ref="prerelease")
    row["candidate"]["repo"] = str(tmp_path)
    (repo / "benchmarks" / "ledger" / "120000.json").write_text(
        json.dumps(row), encoding="utf-8")
    rep, counts = _scan(ledger)
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_row_without_a_transcript_is_skipped(tmp_path):
    _, ledger = _repo(tmp_path, {"120000": {"run_id": "120000",
                                           "baseline": {"ref": "prerelease"}}})
    rep, counts = _scan(ledger)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_flag_without_a_counterpart_field_is_skipped(tmp_path):
    argv = ["--model", MODEL]
    _, ledger = _repo(tmp_path, {"120000": {"run_id": "120000",
                                           "provenance": {"argv": argv}}})
    rep, counts = _scan(ledger)
    assert rep == []
    assert counts == [0, 0, 0]


def test_equals_form_is_read_like_the_split_form(tmp_path):
    argv = ["--baseline-ref=prerelease", f"--model={MODEL}", "--candidate-repo=."]
    _, ledger = _repo(tmp_path, {"120000": _row("120000", argv)})
    rep, counts = _scan(ledger)
    assert rep == []
    assert counts == [1, 3, 0]

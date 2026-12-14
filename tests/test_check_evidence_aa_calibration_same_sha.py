"""A83: a run's ``same_sha``/``sha`` must be what its own comparison.json recorded.

The envelope is a null only because every A/A draw put the SAME commit on both
sides.  ``summary.json`` records that as a bare flag and a single 8-char sha,
which is an assertion unless it is replayed against the run's own
``gates/aa_calibration/<run>/comparison.json`` -- the only artifact that holds
both sides.  These tests exercise that replay on synthetic artifacts, not only on
the shipped file.
"""
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

CASES = ("decode_b1", "decode_b8", "prefill_512")
SHA = "b2533b00f1a1baccfec8ead3ed0b001d86a9f97b"
OTHER = "04e20bd3cb3f3178afbfbfd9bf9de058e83b8f70"


def _geo(values):
    return math.exp(sum(math.log(v) for v in values) / len(values))


def _run(name, sha, rounds=3):
    """One synthetic A/A run: three consistent case series plus its display row."""
    per_case = {}
    for step, case in enumerate(CASES):
        series = [1.0 + 0.01 * (step + 1) * (i - 1) for i in range(rounds)]
        per_case[case] = {"per_round_ratio": series, "rho": _geo(series),
                          "pooled_case_ratio": _geo(series)}
    pooled = _geo([per_case[c]["pooled_case_ratio"] for c in CASES])
    display = {"run": name, "sha": sha, "same_sha": True, "rounds": rounds,
               "perf_index": pooled}
    for case in CASES:
        display[case] = round(per_case[case]["pooled_case_ratio"], 4)
    detail = {"run": name, "sha": sha, "rounds": rounds,
              "pooled_perf_index": pooled, "cases": per_case}
    return display, detail


def _artifact(cal_dir, run, base_sha, cand_sha):
    directory = cal_dir / run
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "comparison.json").write_text(
        json.dumps({"kind": "comparison", "run_id": run,
                    "baseline": {"sha": base_sha},
                    "candidate": {"sha": cand_sha}}), encoding="utf-8")


def _build(tmp_path, specs, with_artifacts=True):
    displays, details = [], []
    for name, sha in specs:
        display, detail = _run(name, sha)
        displays.append(display)
        details.append(detail)
    pis = [d["perf_index"] for d in displays]
    summary = {"envelope": {"n": len(displays), "min": min(pis), "max": max(pis)},
               "runs": displays, "runs_detail": details}
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    path = repo / ce.A11_ENVELOPE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(summary), encoding="utf-8")
    if with_artifacts:
        for display in displays:
            _artifact(path.parent, display["run"], SHA, SHA)
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_aa_calibration(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def _rewrite(repo, mutate):
    path = repo / ce.A11_ENVELOPE
    summary = json.loads(path.read_text(encoding="utf-8"))
    mutate(summary)
    path.write_text(json.dumps(summary), encoding="utf-8")


def _four():
    return [(name, SHA[:8]) for name in ("gate_a", "gate_b", "gate_c", "gate_d")]


def test_shas_that_match_their_own_artifacts_are_clean(tmp_path):
    rep, counts = _scan(_build(tmp_path, _four()))
    assert rep == []
    assert counts[2] == 0


def test_the_replay_adds_two_identities_per_run_and_none_without_artifacts(tmp_path):
    repo = _build(tmp_path, _four())
    _, with_artifacts = _scan(repo)
    for display in _four():
        (repo / "benchmarks" / "results" / "gates" / "aa_calibration"
         / display[0] / "comparison.json").unlink()
    rep, without = _scan(repo)
    assert rep == []                       # an absent artifact is skipped, not failed
    assert without[2] == 0
    assert with_artifacts[1] - without[1] == 8      # 2 identities x 4 runs


def test_a_same_sha_flag_the_pair_contradicts_is_flagged(tmp_path):
    repo = _build(tmp_path, _four())
    _rewrite(repo, lambda s: s["runs"][0].update({"same_sha": False}))
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert rep[0]["check"] == "A83-aa-calibration-drift"
    assert "gate_a" in rep[0]["msg"]
    assert "same_sha=False" in rep[0]["msg"]
    assert rep[0]["msg"].count(SHA) == 2       # baseline side and candidate side
    assert counts[2] == 1


def test_a_sha_that_names_neither_side_is_flagged(tmp_path):
    repo = _build(tmp_path, _four())
    _rewrite(repo, lambda s: s["runs"][0].update({"sha": "deadbeef"}))
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert rep[0]["check"] == "A83-aa-calibration-drift"
    assert "gate_a" in rep[0]["msg"] and "deadbeef" in rep[0]["msg"]
    assert SHA in rep[0]["msg"]
    assert counts[2] == 1


def test_a_pair_that_differs_cannot_be_summarised_by_one_sha(tmp_path):
    repo = _build(tmp_path, _four())
    cal = repo / "benchmarks" / "results" / "gates" / "aa_calibration"
    _artifact(cal, "gate_a", SHA, OTHER)
    rep, counts = _scan(repo)
    assert len(rep) == 2
    assert all(r["check"] == "A83-aa-calibration-drift" for r in rep)
    assert all("gate_a" in r["msg"] for r in rep)
    assert any("same_sha=True" in r["msg"] for r in rep)
    assert any("two different commits" in r["msg"] and SHA in r["msg"]
               and OTHER in r["msg"] for r in rep)
    assert counts[2] == 2

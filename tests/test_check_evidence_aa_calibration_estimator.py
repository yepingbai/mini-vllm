"""A83: the estimator comparison must be the statistics of its own draws."""
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

CASES = ("decode_b1", "decode_b8", "prefill_512")


def _geo(values):
    return math.exp(sum(math.log(v) for v in values) / len(values))


def _draw(name, rounds, base=1.0, uneven=False):
    """One archived A/A draw: three case series, optionally one shorter."""
    per_case = {}
    for step, case in enumerate(CASES):
        length = max(2, rounds - 1) if (uneven and case == "decode_b8") else rounds
        series = [base + 0.01 * (step + 1) * (i - 1) for i in range(length)]
        per_case[case] = {
            "per_round_ratio": series,
            "rho": _geo(series),
            "pooled_case_ratio": _geo(series),
        }
    pooled = _geo([per_case[c]["pooled_case_ratio"] for c in CASES])
    common = min(len(per_case[c]["per_round_ratio"]) for c in CASES)
    index = [_geo([per_case[c]["per_round_ratio"][i] for c in CASES])
             for i in range(common)]
    display = {"run": name, "perf_index": pooled}
    for case in CASES:
        display[case] = round(per_case[case]["pooled_case_ratio"], 4)
    detail = {
        "run": name,
        "rounds": rounds,
        "pooled_perf_index": pooled,
        "cases": per_case,
        "per_round_geomean_index": _geo(index),
    }
    return display, detail


def _stats(values):
    mean = sum(values) / len(values)
    var = sum((v - mean) ** 2 for v in values) / (len(values) - 1)
    return {"mean": mean, "sd": math.sqrt(var), "min": min(values), "max": max(values)}


def _summary(draws):
    displays = [d for d, _ in draws]
    details = [t for _, t in draws]
    pis = [d["perf_index"] for d in displays]
    return {
        "envelope": {"n": len(displays), "min": min(pis), "max": max(pis)},
        "runs": displays,
        "runs_detail": details,
        "estimator_comparison": {
            "pooled_median": _stats([t["pooled_perf_index"] for t in details]),
            "per_round_geomean": _stats([t["per_round_geomean_index"] for t in details]),
        },
    }


def _repo(tmp_path, summary):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    path = repo / ce.A11_ENVELOPE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(summary), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_aa_calibration(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def _build(tmp_path, specs):
    return _repo(tmp_path, _summary([_draw(*spec) for spec in specs]))


def _rewrite(repo, mutate):
    summary = json.loads((repo / ce.A11_ENVELOPE).read_text(encoding="utf-8"))
    mutate(summary)
    (repo / ce.A11_ENVELOPE).write_text(json.dumps(summary), encoding="utf-8")


def test_an_estimator_block_that_follows_its_draws_is_clean(tmp_path):
    rep, counts = _scan(_build(tmp_path, [("a", 4), ("b", 4)]))
    assert rep == []
    # 3 envelope + 2 runs x (1 index + 1 pooled-cube-root + 3 rho + 3 display
    # + 1 per-round geomean), then 4 scalars for each of the two estimators.
    assert counts == [1, 29, 0]


def test_an_sd_that_is_not_the_sd_of_its_draws_is_flagged(tmp_path):
    repo = _build(tmp_path, [("a", 4), ("b", 4)])
    _rewrite(repo, lambda s: s["estimator_comparison"]["pooled_median"].update({"sd": 0.001}))
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert rep[0]["check"] == "A83-aa-calibration-drift"
    assert "estimator_comparison.pooled_median.sd" in rep[0]["msg"]
    assert counts == [1, 29, 1]


def test_a_per_round_geomean_that_does_not_follow_its_rounds_is_flagged(tmp_path):
    repo = _build(tmp_path, [("a", 4), ("b", 4)])
    _rewrite(repo, lambda s: s["runs_detail"][0].update({"per_round_geomean_index": 1.5}))
    rep, counts = _scan(repo)
    msgs = [r["msg"] for r in rep]
    assert any("per_round_geomean_index=1.5" in m for m in msgs)
    assert any("estimator_comparison.per_round_geomean" in m for m in msgs)
    # The moved draw is also the block's min or max, so the estimator's own
    # spread summary drifts with it: mean, sd and one bound.
    assert counts == [1, 29, 4]


def test_a_run_whose_series_lengths_disagree_is_skipped_not_failed(tmp_path):
    repo = _build(tmp_path, [("a", 4, 1.0, True), ("b", 4)])
    rep, counts = _scan(repo)
    # The uneven run cannot be replayed, so it produces no finding; the two
    # estimator blocks still replay over the draws that remain.
    assert rep == []
    assert counts[2] == 0
    # One fewer identity: the uneven run's per-round series is not replayed.
    assert counts == [1, 28, 0]


def test_the_archived_calibration_replays_with_no_drift():
    rep, counts = [], []
    root = Path(__file__).resolve().parents[1]
    ce.check_aa_calibration(rep, [str(root / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts[0] == 1
    assert counts[2] == 0
    # 4 runs x (11 + 1 per-round geomean) + 8 estimator scalars
    # + 3 cases x 4 per_case_null cells + 4 runs x 2 same_sha/sha identities.
    assert counts[1] == 67

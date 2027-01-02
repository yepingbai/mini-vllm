"""A83: the per-case null must be the statistics of its own draws.

``summary.json``'s ``per_case_null`` block is the machine-readable provenance of
three of the calibration file's own findings (b1 mean 1.0221, b8 sd 5.0 pp,
prefill sd 0.4 pp).  Before this module the block was quoted but never recomputed,
so a hand-edited mean or spread kept every downstream argument intact.
"""
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

CASES = ("decode_b1", "decode_b8", "prefill_512")


def _geo(values):
    return math.exp(sum(math.log(v) for v in values) / len(values))


def _draw(name, base, rounds=3):
    """One archived A/A draw: three case series, every series the same length."""
    per_case = {}
    for step, case in enumerate(CASES):
        series = [base + 0.01 * (step + 1) * (i - 1) for i in range(rounds)]
        per_case[case] = {
            "per_round_ratio": series,
            "rho": _geo(series),
            "pooled_case_ratio": _geo(series),
        }
    pooled = _geo([per_case[c]["pooled_case_ratio"] for c in CASES])
    index = [_geo([per_case[c]["per_round_ratio"][i] for c in CASES])
             for i in range(rounds)]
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
        "per_case_null": {
            case: _stats([_geo(t["cases"][case]["per_round_ratio"]) for t in details])
            for case in CASES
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


def _build(tmp_path, specs=(("a", 1.0), ("b", 1.02))):
    return _repo(tmp_path, _summary([_draw(name, base) for name, base in specs]))


def _rewrite(repo, mutate):
    summary = json.loads((repo / ce.A11_ENVELOPE).read_text(encoding="utf-8"))
    mutate(summary)
    (repo / ce.A11_ENVELOPE).write_text(json.dumps(summary), encoding="utf-8")


def test_a_per_case_null_that_follows_its_draws_is_clean(tmp_path):
    rep, counts = _scan(_build(tmp_path))
    assert rep == []
    # 3 envelope + 2 runs x (1 index + 1 pooled cube root + 3 rho + 3 display
    # + 1 per-round geomean) + 8 estimator scalars + 3 cases x 4 null cells.
    assert counts == [1, 41, 0]


def test_a_mean_that_is_not_the_mean_of_its_draws_is_flagged(tmp_path):
    repo = _build(tmp_path)
    _rewrite(repo, lambda s: s["per_case_null"]["decode_b8"].update(
        {"mean": s["per_case_null"]["decode_b8"]["mean"] * 1.001}))
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert rep[0]["check"] == "A83-aa-calibration-drift"
    assert "per_case_null.decode_b8.mean" in rep[0]["msg"]
    assert counts == [1, 41, 1]


def test_the_sd_must_be_the_sample_sd_not_the_population_sd(tmp_path):
    repo = _build(tmp_path)
    _rewrite(repo, lambda s: [s["per_case_null"][case].update(
        {"sd": s["per_case_null"][case]["sd"] * math.sqrt(2.0 / 3.0)}) for case in CASES])
    rep, counts = _scan(repo)
    # All three cases red: the population sd is smaller by sqrt((n-1)/n) at n=3.
    assert len(rep) == 3
    assert all(r["check"] == "A83-aa-calibration-drift" for r in rep)
    assert all(".sd" in r["msg"] for r in rep)
    assert counts == [1, 41, 3]


def test_a_case_with_one_draw_is_skipped_not_failed(tmp_path):
    repo = _build(tmp_path)

    def drop_one_series(summary):
        cell = summary["runs_detail"][0]["cases"]["decode_b8"]
        cell.pop("per_round_ratio")
        cell.pop("rho")

    _rewrite(repo, drop_one_series)
    rep, counts = _scan(repo)
    # decode_b8 is left with a single draw, so its four cells are not compared
    # (a one-draw spread is not a spread); the other two cases still replay over
    # both draws, and nothing is reported as drift.  The run also loses its rho
    # and per-round-geomean identities, which need the same series.
    assert rep == []
    assert counts == [1, 35, 0]


def test_a_block_deleted_is_not_a_finding(tmp_path):
    repo = _build(tmp_path)
    _rewrite(repo, lambda s: s.pop("per_case_null"))
    rep, counts = _scan(repo)
    # Backwards compatible: a calibration written before the block existed stays
    # valid, and the 12 null identities simply are not compared.
    assert rep == []
    assert counts == [1, 29, 0]


def test_the_archived_calibration_replays_with_no_drift():
    rep, counts = [], []
    root = Path(__file__).resolve().parents[1]
    ce.check_aa_calibration(rep, [str(root / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts[0] == 1
    assert counts[2] == 0
    # 4 runs x (11 + 1 per-round geomean) + 8 estimator scalars
    # + 3 cases x 4 null cells + 4 runs x 2 same_sha/sha identities.
    assert counts[1] == 67

"""A135: a gate artifact's config must be the one run_gate.py enforces."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

SOURCE = '''
CASE_FLOORS = {"decode_b1": 0.98, "decode_b8": 0.98, "prefill_512": 0.95}
parser.add_argument("--min-perf-index", type=float, default=1.03)
parser.add_argument("--max-cv", type=float, default=0.08)
parser.add_argument("--min-samples", type=int, default=2)
parser.add_argument("--cooldown", type=float, default=2.0)
parser.add_argument("--burn-in", type=int, default=1)
parser.add_argument("--sentinel-min-ratio", type=float, default=0.90)
parser.add_argument("--sentinel-max-cv", type=float, default=0.20)
CONSISTENCY_RULE = "cv"
CONSISTENCY_THRESHOLD = 0.08
'''

CONFIG = {"floors": {"decode_b1": 0.98, "decode_b8": 0.98, "prefill_512": 0.95},
          "min_perf_index": 1.03,
          "max_cv": 0.08,
          "min_samples": 2,
          "cooldown": 2.0,
          "burn_in": 1,
          "sentinel_min_ratio": 0.90,
          "sentinel_max_cv": 0.20,
          "consistency": {"rule": "cv", "threshold": 0.08}}


def _repo(tmp_path, config=None, source=SOURCE):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    gates = repo / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    d = gates / "001000"
    d.mkdir(parents=True)
    (d / "comparison.json").write_text(
        json.dumps({"config": CONFIG if config is None else config}), encoding="utf-8")
    scripts = repo / "scripts"
    scripts.mkdir()
    (scripts / "run_gate.py").write_text(source, encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_gate_config_frozen(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_config_the_source_states_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 12, 0]


def test_a_looser_floor_is_reported(tmp_path):
    config = dict(CONFIG, floors=dict(CONFIG["floors"], decode_b8=0.75))
    rep, counts = _scan(_repo(tmp_path, config))
    assert len(rep) == 1
    assert "A135-gate-config-frozen" in rep[0]["check"]
    assert "floors.decode_b8" in rep[0]["msg"]
    assert counts == [1, 12, 1]


def test_a_laxer_perf_index_bar_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, dict(CONFIG, min_perf_index=1.01)))
    assert len(rep) == 1
    assert "min_perf_index" in rep[0]["msg"]
    assert counts == [1, 12, 1]


def test_an_artifact_without_a_config_makes_no_claim(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {}))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_key_the_artifact_omits_is_skipped(tmp_path):
    config = {k: v for k, v in CONFIG.items() if k != "cooldown"}
    rep, counts = _scan(_repo(tmp_path, config))
    assert rep == []
    assert counts == [1, 11, 0]


def test_a_source_without_the_settings_makes_no_claim(tmp_path):
    rep, counts = _scan(_repo(tmp_path, source="def main():\n    pass\n"))
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_unreadable_comparison_is_skipped(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "gates" / "001000"
     / "comparison.json").write_text("{nope", encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_one_warning_per_artifact_naming_every_drift(tmp_path):
    config = dict(CONFIG, min_perf_index=1.01, max_cv=0.5)
    rep, counts = _scan(_repo(tmp_path, config))
    assert len(rep) == 1
    assert "min_perf_index" in rep[0]["msg"] and "max_cv" in rep[0]["msg"]
    assert counts == [1, 12, 2]

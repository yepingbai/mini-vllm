"""A103: a release-threshold row must agree with the gate on direction too."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

DOC = """## 4.4 阈值

| 指标 | 门槛 |
| --- | --- |
| `perf_index` | **≥ 1.03** |
| `T_b1` 比值 | ≥ 0.98 |
| `T_b8` 比值 | ≥ 0.98 |
| `P_512` 比值（base/cand） | ≥ 0.95 |
| CV（每个指标） | ≤ 0.08 |
"""

CODE = '''CASE_FLOORS = {"decode_b1": 0.98, "decode_b8": 0.98, "prefill_512": 0.95}


def _parser():
    p = argparse.ArgumentParser()
    p.add_argument("--min-perf-index", type=float, default=1.03)
    p.add_argument("--max-cv", type=float, default=0.08)
    return p
'''


def _repo(tmp_path, doc=DOC, code=CODE):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "docs").mkdir()
    (repo / "docs" / "RELEASE_STANDARD.md").write_text(doc, encoding="utf-8")
    (repo / "scripts").mkdir()
    (repo / "scripts" / "run_gate.py").write_text(code, encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_release_thresholds(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_the_table_that_matches_the_gate_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [5, 5, 0]


def test_a_max_cv_row_stated_as_a_floor_is_flagged(tmp_path):
    """The magnitude is right, so only the direction can expose the inversion."""
    rep, counts = _scan(_repo(tmp_path, doc=DOC.replace("| CV（每个指标） | ≤ 0.08 |",
                                                        "| CV（每个指标） | ≥ 0.08 |")))
    assert len(rep) == 1
    assert "states CV ≥ 0.08" in rep[0]["msg"] and "enforces ≤ 0.08" in rep[0]["msg"]
    assert counts == [5, 5, 1]


def test_a_case_floor_row_stated_as_a_ceiling_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc=DOC.replace("| `T_b8` 比值 | ≥ 0.98 |",
                                                        "| `T_b8` 比值 | ≤ 0.98 |")))
    assert len(rep) == 1
    assert "states T_b8 ≤ 0.98" in rep[0]["msg"] and "enforces ≥ 0.98" in rep[0]["msg"]
    assert counts == [5, 5, 1]


def test_a_stale_magnitude_is_still_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, code=CODE.replace('"prefill_512": 0.95',
                                                          '"prefill_512": 0.90')))
    assert len(rep) == 1
    assert "states P_512 = 0.95" in rep[0]["msg"] and "enforces 0.9" in rep[0]["msg"]
    assert counts == [5, 5, 1]

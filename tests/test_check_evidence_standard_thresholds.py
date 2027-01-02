"""A64: the documented gate thresholds must be run_gate.py's own numbers."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

DOC = """
| G3 | Performance | 阈值只在第 8 节的决策表里陈述 | gate |
| G4 | Reproducibility | 同模型哈希/线程/负载；无并发压测 | gate |
| `perf_index` | **≥ {pi}** |
| `T_b1` 比值 | ≥ {b1} |
| `T_b8` 比值 | ≥ {b8} |
| `P_512` 比值（base/cand） | ≥ {pre}（即 candidate 不慢于 **105.26%**） |
| CV（每个指标） | ≤ {cv} |
"""

CODE = '''
CASE_FLOORS = {{"decode_b1": {b1}, "decode_b8": {b8}, "prefill_512": {pre}}}
parser.add_argument("--min-perf-index", type=float, default={pi})
parser.add_argument("--max-cv", type=float, default={cv})
'''


def _repo(tmp_path, doc=None, code=None):
    base = tmp_path / "repo"
    (base / "benchmarks" / "ledger").mkdir(parents=True)
    (base / "docs").mkdir()
    (base / "scripts").mkdir()
    canon = {"pi": "1.03", "b1": "0.98", "b8": "0.98", "pre": "0.95",
             "cv": "0.08"}
    doc = doc or canon
    code = code or canon
    (base / "docs" / "RELEASE_STANDARD.md").write_text(DOC.format(**doc),
                                                       encoding="utf-8")
    (base / "scripts" / "run_gate.py").write_text(CODE.format(**code),
                                                  encoding="utf-8")
    return base / "benchmarks" / "ledger"


def _scan(root):
    rep, counts = [], []
    ce.check_standard_thresholds(rep, [str(root)], counts)
    return rep, counts


def test_agreeing_document_is_quiet(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [7, 7, 0]


def test_other_index_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc={"pi": "1.02", "b1": "0.98",
                                             "b8": "0.98", "pre": "0.95",
                                             "cv": "0.08"}))
    assert len(rep) == 1
    assert rep[0]["check"] == "A64-standard-threshold-drift"
    assert rep[0]["level"] == "WARN"
    assert "perf_index = 1.02" in rep[0]["msg"]
    assert counts == [7, 6, 1]


def test_other_floor_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc={"pi": "1.03", "b1": "0.95",
                                             "b8": "0.98", "pre": "0.95",
                                             "cv": "0.08"}))
    assert len(rep) == 1
    assert "decode_b1" in rep[0]["msg"]
    assert counts == [7, 6, 1]


def test_other_cv_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, code={"pi": "1.03", "b1": "0.98",
                                              "b8": "0.98", "pre": "0.95",
                                              "cv": "0.10"}))
    assert len(rep) == 1
    assert "max_cv" in rep[0]["msg"]
    assert counts == [7, 6, 1]


def test_document_without_the_table_is_quiet(tmp_path):
    base = tmp_path / "repo"
    (base / "benchmarks" / "ledger").mkdir(parents=True)
    (base / "docs").mkdir()
    (base / "scripts").mkdir()
    (base / "docs" / "RELEASE_STANDARD.md").write_text("# nothing\n")
    (base / "scripts" / "run_gate.py").write_text("CASE_FLOORS = {}\n")
    rep, counts = _scan(base / "benchmarks" / "ledger")
    assert rep == []
    assert counts == [0, 0, 0]


def test_missing_code_is_quiet(tmp_path):
    base = tmp_path / "repo"
    (base / "benchmarks" / "ledger").mkdir(parents=True)
    (base / "docs").mkdir()
    (base / "docs" / "RELEASE_STANDARD.md").write_text(DOC.format(
        pi="1.03", b1="0.98", b8="0.98", pre="0.95", cv="0.08"))
    rep, counts = [], []
    ce.check_standard_thresholds(rep, [str(base / "benchmarks" / "ledger")],
                                 counts)
    assert rep == []
    assert counts == [0, 0, 0]

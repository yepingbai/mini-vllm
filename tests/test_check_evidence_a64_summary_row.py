"""A64: the G3/G4 summary rows must state the numbers run_gate.py applies.

The section-8 decision table has been compared for a while, and a drift there is
already an ERROR via A103.  The prose G3/G4 rows in section 1 are parsed by
neither arm: A64's older patterns are anchored on the decision-table cell layout
and A103's row regex needs a pipe right before the operator.  These cases pin the
summary-row half, including the direction of the operator and the fact that a
section-8 drift is still reported once (as the pre-existing WARN), never twice.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

DOC = """
| G3 | Performance | 同轮成对 `perf_index {s_pi_op} {s_pi}`；B1/B8 {s_b_op} {s_b}×；prefill ≤ {s_pre}×（`1/0.95`） | comparison |
| G4 | Reproducibility | 同模型哈希/线程/负载；CV ≤ {s_cv}%；无并发压测 | gate |
| --- | --- | --- | --- |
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

CANON = {"pi": "1.03", "b1": "0.98", "b8": "0.98", "pre": "0.95",
         "cv": "0.08", "s_pi": "1.03", "s_pi_op": "≥", "s_b": "0.98",
         "s_b_op": "≥", "s_pre": "1.0526", "s_cv": "8"}


def _repo(tmp_path, doc=None, code=None):
    base = tmp_path / "repo"
    (base / "benchmarks" / "ledger").mkdir(parents=True)
    (base / "docs").mkdir()
    (base / "scripts").mkdir()
    doc = doc or CANON
    code = code or CANON
    (base / "docs" / "RELEASE_STANDARD.md").write_text(DOC.format(**doc),
                                                       encoding="utf-8")
    (base / "scripts" / "run_gate.py").write_text(CODE.format(**code),
                                                  encoding="utf-8")
    return base / "benchmarks" / "ledger"


def _scan(root):
    rep, counts = [], []
    ce.check_standard_thresholds(rep, [str(root)], counts)
    return rep, counts


def _doc(**over):
    d = dict(CANON)
    d.update(over)
    return d


def test_agreeing_summary_rows_add_five_comparisons(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [12, 12, 0]


def test_summary_index_the_gate_does_not_hold_is_a_hard_error(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc=_doc(s_pi="0.90")))
    assert len(rep) == 1
    assert rep[0]["level"] == "ERROR"
    assert rep[0]["check"] == "A64-standard-threshold-drift"
    assert "perf_index" in rep[0]["msg"] and "0.9" in rep[0]["msg"][:80]
    assert counts == [12, 11, 1]


def test_summary_prefill_is_read_as_the_reciprocal_bound(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc=_doc(s_pre="1.20")))
    assert len(rep) == 1
    assert rep[0]["level"] == "ERROR"
    assert "prefill_512" in rep[0]["msg"]
    assert counts == [12, 11, 1]


def test_summary_cv_is_read_in_percent(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc=_doc(s_cv="80")))
    assert len(rep) == 1
    assert rep[0]["level"] == "ERROR"
    assert "max_cv" in rep[0]["msg"]
    assert counts == [12, 11, 1]


def test_a_flipped_operator_is_a_drift(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc=_doc(s_pi_op="≤")))
    assert len(rep) == 1
    assert rep[0]["level"] == "ERROR"
    assert "perf_index" in rep[0]["msg"]
    assert counts == [12, 11, 1]


def test_the_shared_b1_b8_statement_covers_both_floors(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc=_doc(s_b="0.90")))
    assert len(rep) == 2
    assert {f["level"] for f in rep} == {"ERROR"}
    blob = " ".join(f["msg"] for f in rep)
    assert "decode_b1" in blob and "decode_b8" in blob
    assert counts == [12, 10, 2]


def test_a_decision_table_drift_is_still_one_warn(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc=_doc(pi="1.02")))
    assert len(rep) == 1
    assert rep[0]["level"] == "WARN"
    assert "perf_index = 1.02" in rep[0]["msg"]
    assert counts == [12, 11, 1]


def test_deleted_rows_are_not_masked_by_the_decision_table(tmp_path):
    """The whole point of the existence pass: the numbers are still stated below."""
    root = _repo(tmp_path)
    doc = DOC.format(**CANON)
    for label, cell in (
            ("G3", "| G3 | Performance | 同轮成对 `perf_index ≥ 1.03`；B1/B8 ≥ 0.98×；"
                   "prefill ≤ 1.0526×（`1/0.95`） | comparison |\n"),
            ("G4", "| G4 | Reproducibility | 同模型哈希/线程/负载；CV ≤ 8%；无并发压测 | gate |\n")):
        assert cell in doc, label
        doc = doc.replace(cell, "")
    for label in ("G3", "G4"):
        assert "| " + label + " |" not in doc
    (tmp_path / "repo" / "docs" / "RELEASE_STANDARD.md").write_text(doc,
                                                                   encoding="utf-8")
    rep, counts = _scan(root)
    assert [r["check"] for r in rep] == ["A64-standard-threshold-drift"] * 2
    assert [r["level"] for r in rep] == ["ERROR", "ERROR"]
    # Five decision-table values still agree and nothing drifted: only the two
    # deleted rows are reported, which is exactly the failure the value pass hides.
    assert counts == [7, 5, 2]


def test_a_summary_table_without_the_g3_g4_rows_is_an_error(tmp_path):
    base = tmp_path / "repo"
    (base / "benchmarks" / "ledger").mkdir(parents=True)
    (base / "docs").mkdir()
    (base / "scripts").mkdir()
    (base / "docs" / "RELEASE_STANDARD.md").write_text(
        "| `perf_index` | **≥ 1.03** |\n", encoding="utf-8")
    (base / "scripts" / "run_gate.py").write_text(
        CODE.format(**CANON), encoding="utf-8")
    rep, counts = _scan(base / "benchmarks" / "ledger")
    # The row is gone, not merely wrong: the value pass cannot see it at all, so the
    # absence itself has to be reported or a deleted row reads like a clean table.
    assert [r["level"] for r in rep] == ["ERROR", "ERROR"]
    assert [r["msg"].split("has no ")[1][:2] for r in rep] == ["G3", "G4"]
    assert counts == [3, 1, 2]

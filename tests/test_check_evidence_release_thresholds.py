"""A103: the release standard's threshold table must equal the gate's code."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

TABLE = """| 条件 | 阈值 |
| --- | --- |
| `perf_index` | **≥ 1.03** |
| `T_b1` 比值 | ≥ 0.98 |
| `T_b8` 比值 | ≥ 0.98 |
| `P_512` 比值（base/cand） | ≥ 0.95 |
| CV（每个指标） | ≤ 0.08 |
"""

CODE = '''CASE_FLOORS = {"decode_b1": 0.98, "decode_b8": 0.98, "prefill_512": 0.95}
parser.add_argument("--min-perf-index", type=float, default=1.03)
parser.add_argument("--max-cv", type=float, default=0.08)
'''


def _repo(tmp_path, table=TABLE, code=CODE):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "docs").mkdir()
    (repo / "docs" / "RELEASE_STANDARD.md").write_text("# standard\n\n" + table, encoding="utf-8")
    (repo / "scripts").mkdir()
    (repo / "scripts" / "run_gate.py").write_text(code, encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_release_thresholds(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_matching_table_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [5, 5, 0]


def test_a_table_bar_the_code_does_not_apply_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, table=TABLE.replace("**≥ 1.03**", "**≥ 1.05**")))
    assert len(rep) == 1
    assert "perf_index" in rep[0]["msg"]
    assert "1.05" in rep[0]["msg"] and "1.03" in rep[0]["msg"]
    assert counts == [5, 5, 1]


def test_a_per_case_floor_the_code_does_not_apply_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, code=CODE.replace('"decode_b8": 0.98', '"decode_b8": 0.95')))
    assert len(rep) == 1
    assert "T_b8" in rep[0]["msg"]
    assert counts[2] == 1


def test_a_threshold_the_doc_stopped_stating_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, table=TABLE.replace("| CV（每个指标） | ≤ 0.08 |\n", "")))
    assert len(rep) == 1
    assert "RELEASE_STANDARD.md no longer states" in rep[0]["msg"]
    assert counts == [5, 4, 1]


def test_a_threshold_the_code_stopped_enforcing_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, code=CODE.replace('"prefill_512": 0.95', '"other": 1.0')))
    assert len(rep) == 1
    assert "run_gate.py no longer states" in rep[0]["msg"]
    assert counts == [5, 4, 1]


def test_a_non_numeric_threshold_row_is_ignored(tmp_path):
    rep, counts = _scan(_repo(tmp_path, table=TABLE +
                             "| 失败/超时/OOM | 0 |\n| 每个 round 的几何均值 | 规范要求**全部** > 1.0 |\n"))
    assert rep == []
    assert counts == [5, 5, 0]


def test_a_tree_without_the_documents_is_not_an_error(tmp_path):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_drift_is_hard_so_the_run_fails(tmp_path):
    """A drift between the standard and the gate must be an ERROR, not advice.

    MARKER: a103-level-folds-into-exit-code-170621

    `main()` folds on the level and nothing else:
    `hard = [f for f in rep if f["level"] == "ERROR"]`, then
    `bad = [f for f in hard if ...not in known]`, then `return 1 if bad else 0`.
    So asserting the level here *is* asserting the exit code, without paying
    ~72 s for a full end-to-end scan: with an empty baseline an ERROR-level
    A103 row lands in `bad` and main returns 1, and there is no path that
    folds an ERROR row into WARNINGS.
    """
    drifted = TABLE.replace("| `T_b8` 比值 | \u2265 0.98 |", "| `T_b8` 比值 | \u2265 0.97 |")
    rep, counts = _scan(_repo(tmp_path, table=drifted))
    assert counts == [5, 5, 1]
    assert [f["check"] for f in rep] == ["A103-release-threshold-drift"]
    assert [f["level"] for f in rep] == ["ERROR"], (
        "a threshold the standard states and the gate does not enforce must be "
        "hard: at WARN the run still prints RESULT: PASS and exits 0"
    )

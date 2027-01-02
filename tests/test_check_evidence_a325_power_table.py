"""A325: the power table the standard prints must be its own archive's cells.

The regression this pins is real and shipped: ``docs/RELEASE_STANDARD.md``
printed the A/A row as ``0.003 | 0.000`` -- the archived 8-round cell under the
4-round column and a value that appears in no cell of the artifact -- so the
page understated the null pass rate 6.2x while arguing the 1.03 bar is inside
the noise.  The fixtures below are the two texts, verbatim in the row that
matters, against a synthetic copy of the archived table.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

HEADER = "| 真实效应 | P(pass)，4 轮 | P(pass)，8 轮 |"
SEP = "| --- | --- | --- |"

# The seven rows the page prints, copied from gates/065005/gate_resolution.json
# (which holds twelve; the extra true effects 1.005/1.014/1.025/1.054/1.08 are
# not printed by the page and must be skipped, not demanded).
DOC_HEAD = f"""case floor 与 CV）做 20 万抽蒙特卡洛：

{HEADER}
{SEP}
| 1.000（A/A） | 0.003 | 0.000 |
| 1.010 | 0.083 | 0.033 |
| 1.020 | 0.244 | 0.179 |
| **1.030（= 阈值）** | **0.501** | 0.498 |
| 1.040 | 0.754 | 0.818 |
| 1.050 | 0.913 | 0.965 |
| 1.060 | 0.978 | 0.997 |

80% 功效的**最小可测效应 MDE = 1.0423（4 轮）/ 1.0393（8 轮）**。
"""

DOC_FIXED = DOC_HEAD.replace(
    "| 1.000（A/A） | 0.003 | 0.000 |", "| 1.000（A/A） | 0.019 | 0.003 |"
)

PROSE_LOOKALIKE = f"""循环提示词里写着 `{HEADER}` 以及：

四轮的 A/A 通过率是 ~0.185，八轮是 ~0.185，所以 1.03 在噪声里。
"""

ARCHIVED = {
    "monte_carlo": {
        "draws_per_cell": 200000,
        "rows": [
            {"true_effect": 1.0, "p_pass_4_rounds": 0.0186, "p_pass_8_rounds": 0.003},
            {"true_effect": 1.005, "p_pass_4_rounds": 0.0413, "p_pass_8_rounds": 0.0104},
            {"true_effect": 1.01, "p_pass_4_rounds": 0.083, "p_pass_8_rounds": 0.0327},
            {"true_effect": 1.02, "p_pass_4_rounds": 0.2439, "p_pass_8_rounds": 0.1792},
            {"true_effect": 1.03, "p_pass_4_rounds": 0.5014, "p_pass_8_rounds": 0.4981},
            {"true_effect": 1.04, "p_pass_4_rounds": 0.7537, "p_pass_8_rounds": 0.8183},
            {"true_effect": 1.05, "p_pass_4_rounds": 0.9132, "p_pass_8_rounds": 0.9647},
            {"true_effect": 1.06, "p_pass_4_rounds": 0.9784, "p_pass_8_rounds": 0.9965},
        ],
        "mde_at_80pct_power_4_rounds": 1.0423,
        "mde_at_80pct_power_8_rounds": 1.0393,
    }
}


def _repo(tmp_path, doc=DOC_FIXED, artifact=ARCHIVED):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    gate = repo / "benchmarks" / "results" / "gates" / "065005"
    gate.mkdir(parents=True)
    (gate / "gate_resolution.json").write_text(
        json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (repo / "docs").mkdir()
    (repo / "docs" / "RELEASE_STANDARD.md").write_text(doc, encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_power_table(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_the_a_a_row_copied_from_the_eight_round_column_is_two_findings(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc=DOC_HEAD))
    assert counts == [1, 14, 2]
    assert len(rep) == 2
    assert {f["check"] for f in rep} == {"A325-power-table-drift"}
    assert {f["level"] for f in rep} == {"WARN"}
    first, second = (f["msg"] for f in rep)
    assert "0.003" in first and "0.0186" in first and "0.019" in first
    assert "0.0" in second and "0.003" in second
    assert (rep[0]["line"], rep[1]["line"]) == (":5", ":5")
    assert rep[0]["path"].endswith("docs/RELEASE_STANDARD.md")


def test_the_corrected_row_compares_all_fourteen_cells_and_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 14, 0]


def test_a_prose_copy_of_the_header_is_never_parsed_as_a_table(tmp_path):
    repo = _repo(tmp_path, doc=PROSE_LOOKALIKE)
    assert ce._a325_tables(PROSE_LOOKALIKE) == []
    rep, counts = _scan(repo)
    # The page printing no table at all is its own finding (deletion must not
    # disarm the arm), but no cell drift can be invented from prose: the
    # "~0.185" sentence that killed two prose-scanning guards is unreachable.
    assert len(rep) == 1
    assert "no longer prints" in rep[0]["msg"]
    assert "0.185" not in rep[0]["msg"]
    assert counts == [0, 0, 1]


def test_deleting_the_table_from_a_green_page_is_still_one_finding(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc=DOC_FIXED.replace(HEADER + "\n", "")))
    assert len(rep) == 1
    assert rep[0]["level"] == "WARN"
    assert "no longer prints" in rep[0]["msg"]
    assert counts == [0, 0, 1]


def test_the_shipped_page_matches_the_shipped_archive():
    repo = Path(__file__).resolve().parents[1]
    rep, counts = [], []
    ce.check_power_table(rep, [str(repo / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [1, 14, 0]

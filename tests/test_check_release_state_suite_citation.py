"""An artifact's suite citation must resolve inside its own run directory.

The ledger row's ``test_suite.artifact`` is bounded to the archive by an existing
arm; the gate artifact's own citation of the suite that licensed it was bounded
to nothing.  1082 artifacts cite one, every citation is relative, and every one
resolves inside its own run directory -- so the rule spends nothing today and
forbids a run quoting a neighbour's suite.  Ten artifacts keep ``test_suite`` as
a prose string and four cite an empty string; both are absences, and the pins
hold that they stay unjudged.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _artifact(root, run, body, *, name="no_gate.json"):
    gate = Path(root) / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps(body))
    return gate


def test_a_citation_inside_the_run_directory_is_green(tmp_path):
    gate = _artifact(tmp_path, "120000", {"test_suite": {"artifact": "pytest.json"}})
    (gate / "pytest.json").write_text("{}")
    assert crs._artifact_suite_citation_unbound(tmp_path) == []


def test_a_bare_file_name_resolves_beside_the_artifact(tmp_path):
    gate = _artifact(tmp_path, "120001", {"test_suite": {"artifact": "pytest.json"}})
    (gate / "pytest.json").write_text("{}")
    assert (gate / "pytest.json").exists()
    assert crs._artifact_suite_citation_unbound(tmp_path) == []


def test_a_citation_into_a_neighbours_directory_is_red(tmp_path):
    gate = _artifact(tmp_path, "120002", {"test_suite": {"artifact": "../120003/pytest.json"}})
    other = Path(tmp_path) / "benchmarks" / "results" / "gates" / "120003"
    other.mkdir(parents=True, exist_ok=True)
    (other / "pytest.json").write_text("{}")
    problems = crs._artifact_suite_citation_unbound(tmp_path)
    assert len(problems) == 1 and "outside its own run directory" in problems[0]


def test_a_citation_to_a_missing_file_is_red(tmp_path):
    _artifact(tmp_path, "120004", {"test_suite": {"artifact": "pytest.json"}})
    problems = crs._artifact_suite_citation_unbound(tmp_path)
    assert len(problems) == 1 and "not in the archive" in problems[0]


def test_a_repo_relative_citation_that_lands_elsewhere_is_red(tmp_path):
    _artifact(tmp_path, "120005", {"test_suite": {"artifact": "benchmarks/results/gates/120006/pytest.json"}})
    other = Path(tmp_path) / "benchmarks" / "results" / "gates" / "120006"
    other.mkdir(parents=True, exist_ok=True)
    (other / "pytest.json").write_text("{}")
    problems = crs._artifact_suite_citation_unbound(tmp_path)
    assert len(problems) == 1 and "outside its own run directory" in problems[0]


def test_an_absolute_path_inside_the_run_directory_is_green(tmp_path):
    gate = _artifact(tmp_path, "120007", {})
    (gate / "pytest.json").write_text("{}")
    body = {"test_suite": {"artifact": str(gate / "pytest.json")}}
    (gate / "no_gate.json").write_text(json.dumps(body))
    assert crs._artifact_suite_citation_unbound(tmp_path) == []


def test_an_empty_citation_is_absence_not_a_defect(tmp_path):
    _artifact(tmp_path, "120008", {"test_suite": {"artifact": ""}})
    assert crs._artifact_suite_citation_unbound(tmp_path) == []


def test_a_missing_citation_is_absence_not_a_defect(tmp_path):
    _artifact(tmp_path, "120009", {"test_suite": {"passed": 1}})
    assert crs._artifact_suite_citation_unbound(tmp_path) == []


def test_a_prose_suite_block_is_not_judged(tmp_path):
    _artifact(tmp_path, "120010", {"test_suite": "green on 46 files"})
    assert crs._artifact_suite_citation_unbound(tmp_path) == []


def test_a_non_path_citation_is_reported(tmp_path):
    _artifact(tmp_path, "120011", {"test_suite": {"artifact": ["pytest.json"]}})
    problems = crs._artifact_suite_citation_unbound(tmp_path)
    assert len(problems) == 1 and "not a path" in problems[0]


def test_gate_json_is_judged_like_no_gate(tmp_path):
    gate = _artifact(tmp_path, "120012", {"test_suite": {"artifact": "../120013/pytest.json"}},
                     name="gate.json")
    other = Path(tmp_path) / "benchmarks" / "results" / "gates" / "120013"
    other.mkdir(parents=True, exist_ok=True)
    (other / "pytest.json").write_text("{}")
    assert (gate / "gate.json").exists()
    assert len(crs._artifact_suite_citation_unbound(tmp_path)) == 1


def test_the_ten_prose_suite_artifacts_are_the_known_population():
    runs = {"080544", "082432", "084632", "091052", "092238", "093152",
            "094311", "095547", "050019", "231304"}
    for run in runs:
        gate = ROOT / "benchmarks" / "results" / "gates" / run
        name = "no_gate.json" if (gate / "no_gate.json").exists() else "gate.json"
        record = json.loads((gate / name).read_text())
        assert isinstance(record["test_suite"], str)


def test_the_four_empty_citations_are_the_known_population():
    runs = {"001245", "002002-r2", "003002", "004003"}
    for run in runs:
        gate = ROOT / "benchmarks" / "results" / "gates" / run
        name = "no_gate.json" if (gate / "no_gate.json").exists() else "gate.json"
        record = json.loads((gate / name).read_text())
        assert record["test_suite"]["artifact"] == ""


def test_the_real_archive_is_green():
    assert crs._artifact_suite_citation_unbound(ROOT) == []

"""A row's suite counts must be the counts of the file it cites.

47 rows cite a suite artifact, every citation resolves, and every one repeats its
artifact's five counts exactly.  The pins hold agreement green and a contradiction
red, and leave the field absent or half-stated unjudged.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _row(root, run, suite):
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{run}.json").write_text(json.dumps({"test_suite": suite}))


def _artifact(root, run, counts):
    folder = Path(root) / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "pytest.json").write_text(json.dumps(counts))
    return f"benchmarks/results/gates/{run}/pytest.json"


def test_matching_counts_are_green(tmp_path):
    counts = {"passed": 848, "failed": 0, "errors": 0, "skipped": 0, "baseline": 834}
    cited = _artifact(tmp_path, "120000", counts)
    _row(tmp_path, "120000", dict(counts, artifact=cited))
    assert crs._row_suite_artifact_unbound(tmp_path) == []


def test_a_different_passed_count_is_red(tmp_path):
    cited = _artifact(tmp_path, "120001", {"passed": 848, "failed": 0})
    _row(tmp_path, "120001", {"artifact": cited, "passed": 849})
    bad = crs._row_suite_artifact_unbound(tmp_path)
    assert len(bad) == 1 and bad[0].startswith("120001:")


def test_the_text_names_the_key_and_both_numbers(tmp_path):
    cited = _artifact(tmp_path, "120002", {"failed": 4})
    _row(tmp_path, "120002", {"artifact": cited, "failed": 0})
    text = crs._row_suite_artifact_unbound(tmp_path)[0]
    assert "failed=0" in text and "failed=4" in text and cited in text


def test_a_citation_that_does_not_resolve_is_red(tmp_path):
    _row(tmp_path, "120003", {"artifact": "benchmarks/results/gates/120003/pytest.json"})
    bad = crs._row_suite_artifact_unbound(tmp_path)
    assert len(bad) == 1 and "not in the archive" in bad[0]


def test_a_row_without_the_field_is_not_judged(tmp_path):
    _row(tmp_path, "120004", None)
    assert crs._row_suite_artifact_unbound(tmp_path) == []


def test_a_non_string_citation_is_not_judged(tmp_path):
    _row(tmp_path, "120005", {"artifact": 17, "passed": 1})
    assert crs._row_suite_artifact_unbound(tmp_path) == []


def test_a_count_only_the_row_states_is_not_judged(tmp_path):
    cited = _artifact(tmp_path, "120006", {"passed": 848})
    _row(tmp_path, "120006", {"artifact": cited, "passed": 848, "failed": 0})
    assert crs._row_suite_artifact_unbound(tmp_path) == []


def test_a_count_only_the_artifact_states_is_not_judged(tmp_path):
    cited = _artifact(tmp_path, "120007", {"passed": 848, "failed": 0})
    _row(tmp_path, "120007", {"artifact": cited, "passed": 848})
    assert crs._row_suite_artifact_unbound(tmp_path) == []


def test_a_non_numeric_count_is_not_judged(tmp_path):
    cited = _artifact(tmp_path, "120008", {"passed": 848})
    _row(tmp_path, "120008", {"artifact": cited, "passed": "848"})
    assert crs._row_suite_artifact_unbound(tmp_path) == []


def test_a_boolean_count_is_not_judged(tmp_path):
    cited = _artifact(tmp_path, "120009", {"passed": 1})
    _row(tmp_path, "120009", {"artifact": cited, "passed": True})
    assert crs._row_suite_artifact_unbound(tmp_path) == []


def test_an_artifact_body_that_is_not_a_mapping_is_not_judged(tmp_path):
    folder = Path(tmp_path) / "benchmarks" / "results" / "gates" / "120010"
    folder.mkdir(parents=True)
    (folder / "pytest.json").write_text(json.dumps([1, 2, 3]))
    _row(tmp_path, "120010", {"artifact": "benchmarks/results/gates/120010/pytest.json",
                              "passed": 1})
    assert crs._row_suite_artifact_unbound(tmp_path) == []


def test_every_contradicted_key_is_reported(tmp_path):
    cited = _artifact(tmp_path, "120011", {"passed": 848, "failed": 0, "baseline": 834})
    _row(tmp_path, "120011", {"artifact": cited, "passed": 1, "failed": 2, "baseline": 3})
    assert len(crs._row_suite_artifact_unbound(tmp_path)) == 3


def test_the_real_archive_is_green():
    assert crs._row_suite_artifact_unbound(ROOT) == []


def test_the_archive_population_is_the_measured_one():
    judged = 0
    for path in (ROOT / "benchmarks/ledger").glob("*.json"):
        row = json.loads(path.read_text())
        if not isinstance(row, dict) or not isinstance(row.get("test_suite"), dict):
            continue
        cited = row["test_suite"].get("artifact")
        if isinstance(cited, str) and (ROOT / cited).is_file():
            judged += 1
    assert judged >= 47


def test_the_arm_is_wired_into_the_check_list():
    source = (ROOT / "scripts" / "check_release_state.py").read_text()
    assert "bad_row_suite" in source

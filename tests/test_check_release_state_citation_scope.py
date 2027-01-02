"""The suite an artifact cites must live in that artifact's own run directory.

The counts an artifact quotes are bound to the file its citation names.  Nothing
asked whose file it is: a round citing another round's suite quotes another
round's numbers as its own evidence, and the quote still matches the record.

Measured: 1104 artifacts cite a suite, and every one resolves into its own run
directory.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _run(root, run):
    folder = Path(root) / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _artifact(folder, cited, name="no_gate.json"):
    (folder / name).write_text(json.dumps({"test_suite": {"artifact": cited}}))


def test_a_suite_beside_the_artifact_is_green(tmp_path):
    folder = _run(tmp_path, "210000")
    (folder / "pytest.json").write_text("{}")
    _artifact(folder, str(folder / "pytest.json"))
    assert crs._artifact_suite_citation_scope_unbound(tmp_path) == []


def test_a_bare_file_name_resolves_beside_the_artifact(tmp_path):
    """Two rounds cite ``pytest.json`` with no directory; that is their own one."""
    folder = _run(tmp_path, "210001")
    (folder / "pytest.json").write_text("{}")
    _artifact(folder, "pytest.json")
    assert crs._artifact_suite_citation_scope_unbound(tmp_path) == []


def test_a_suite_in_another_run_directory_is_red(tmp_path):
    other = _run(tmp_path, "210002")
    (other / "pytest.json").write_text("{}")
    folder = _run(tmp_path, "219999")
    _artifact(folder, str(other / "pytest.json"))
    bad = crs._artifact_suite_citation_scope_unbound(tmp_path)
    assert len(bad) == 1 and "219999" in bad[0]


def test_the_text_names_the_artifact_and_the_citation(tmp_path):
    other = _run(tmp_path, "210003")
    (other / "pytest.json").write_text("{}")
    folder = _run(tmp_path, "219998")
    _artifact(folder, str(other / "pytest.json"))
    text = crs._artifact_suite_citation_scope_unbound(tmp_path)[0]
    assert "no_gate.json" in text and "210003" in text


def test_a_gate_artifact_is_read_too(tmp_path):
    other = _run(tmp_path, "210004")
    (other / "pytest.json").write_text("{}")
    folder = _run(tmp_path, "219997")
    _artifact(folder, str(other / "pytest.json"), name="gate.json")
    bad = crs._artifact_suite_citation_scope_unbound(tmp_path)
    assert len(bad) == 1 and "gate.json" in bad[0]


def test_a_citation_that_names_no_file_is_not_judged(tmp_path):
    folder = _run(tmp_path, "210005")
    _artifact(folder, "nowhere/pytest.json")
    assert crs._artifact_suite_citation_scope_unbound(tmp_path) == []


def test_an_artifact_without_a_citation_is_not_judged(tmp_path):
    folder = _run(tmp_path, "210006")
    (folder / "no_gate.json").write_text(json.dumps({"test_suite": {}}))
    assert crs._artifact_suite_citation_scope_unbound(tmp_path) == []


def test_a_citation_that_is_not_a_string_is_not_judged(tmp_path):
    folder = _run(tmp_path, "210007")
    (folder / "no_gate.json").write_text(json.dumps({"test_suite": {"artifact": 3}}))
    assert crs._artifact_suite_citation_scope_unbound(tmp_path) == []


def test_a_suite_in_a_subdirectory_of_the_run_is_green(tmp_path):
    folder = _run(tmp_path, "210008")
    (folder / "suite").mkdir()
    (folder / "suite" / "pytest.json").write_text("{}")
    _artifact(folder, "suite/pytest.json")
    assert crs._artifact_suite_citation_scope_unbound(tmp_path) == []


def test_a_record_that_is_not_a_mapping_is_not_judged(tmp_path):
    folder = _run(tmp_path, "210009")
    (folder / "no_gate.json").write_text(json.dumps([1]))
    assert crs._artifact_suite_citation_scope_unbound(tmp_path) == []


def test_an_unreadable_artifact_is_not_judged(tmp_path):
    folder = _run(tmp_path, "210010")
    (folder / "no_gate.json").write_text("{not json")
    assert crs._artifact_suite_citation_scope_unbound(tmp_path) == []


def test_a_relative_path_that_escapes_the_run_is_red(tmp_path):
    other = _run(tmp_path, "210011")
    (other / "pytest.json").write_text("{}")
    folder = _run(tmp_path, "219996")
    _artifact(folder, "../210011/pytest.json")
    assert len(crs._artifact_suite_citation_scope_unbound(tmp_path)) == 1


def test_an_absolute_path_into_another_run_is_red(tmp_path):
    other = _run(tmp_path, "210012")
    (other / "pytest.json").write_text("{}")
    folder = _run(tmp_path, "219995")
    (folder / "no_gate.json").write_text(json.dumps(
        {"test_suite": {"artifact": (other / "pytest.json").resolve().as_posix()}}))
    assert len(crs._artifact_suite_citation_scope_unbound(tmp_path)) == 1


def test_every_run_directory_is_read(tmp_path):
    for run in ("210013", "210014"):
        folder = _run(tmp_path, run)
        (folder / "pytest.json").write_text("{}")
        _artifact(folder, "pytest.json")
    assert crs._artifact_suite_citation_scope_unbound(tmp_path) == []


def test_an_empty_tree_is_green(tmp_path):
    assert crs._artifact_suite_citation_scope_unbound(tmp_path) == []

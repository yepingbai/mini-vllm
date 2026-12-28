"""A scope note explains its slice by naming files the tree holds."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_scope_note_names_only_paths_the_tree_holds_unbound as arm,
)

RUN = "164129"

GOOD = (
    "scripts/check_evidence.py is the release auditor; "
    "tests/test_check_evidence_version_readme.py is the arm's own suite, so a change "
    "to the README read is exercised against every branch that reads the same file."
)


def build(tmp_path: Path, note: object = None, run_id: str = RUN) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    doc: dict[str, object] = {"passed": 1}
    if note is not None:
        doc["scope_note"] = note
    (base / "pytest.json").write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def plant(root: Path, *rels: str) -> None:
    for rel in rels:
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x", encoding="utf-8")


def test_a_note_whose_paths_all_resolve_is_clean(tmp_path: Path) -> None:
    plant(tmp_path, "scripts/check_evidence.py", "tests/test_check_evidence_version_readme.py")
    build(tmp_path, note=GOOD)
    assert arm(tmp_path) == []


def test_a_note_citing_no_path_is_clean(tmp_path: Path) -> None:
    build(tmp_path, note="the only tracked edit is seven numbers in one markdown table.")
    assert arm(tmp_path) == []


def test_a_record_with_no_scope_note_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_a_blank_note_is_clean(tmp_path: Path) -> None:
    build(tmp_path, note="   ")
    assert arm(tmp_path) == []


def test_a_non_string_note_is_clean(tmp_path: Path) -> None:
    build(tmp_path, note=["scripts/check_evidence.py"])
    assert arm(tmp_path) == []


def test_a_note_citing_a_missing_script_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, note="scripts/no_such_script.py is the audited module.")
    bad = arm(tmp_path)
    assert len(bad) == 1 and "scripts/no_such_script.py" in bad[0]


def test_a_note_citing_a_missing_test_module_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, note="tests/test_asdf_missing.py is the arm's own suite.")
    bad = arm(tmp_path)
    assert len(bad) == 1 and "tests/test_asdf_missing.py" in bad[0]


def test_a_directory_that_is_not_a_file_is_flagged(tmp_path: Path) -> None:
    (tmp_path / "docs" / "placeholder.md").mkdir(parents=True)
    build(tmp_path, note="docs/placeholder.md carries the table.")
    bad = arm(tmp_path)
    assert len(bad) == 1 and "docs/placeholder.md" in bad[0]


def test_one_bad_path_among_good_ones_is_reported_once(tmp_path: Path) -> None:
    plant(tmp_path, "scripts/check_evidence.py")
    build(tmp_path, note="scripts/check_evidence.py and scripts/gone_away.py both read it.")
    bad = arm(tmp_path)
    assert len(bad) == 1 and "scripts/gone_away.py" in bad[0]


def test_a_path_cited_twice_is_reported_once(tmp_path: Path) -> None:
    build(tmp_path, note="scripts/gone.py reads it; scripts/gone.py is the same file.")
    assert len(arm(tmp_path)) == 1


def test_a_tree_without_a_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_record_that_is_not_an_object_is_clean(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / RUN
    base.mkdir(parents=True, exist_ok=True)
    (base / "pytest.json").write_text(json.dumps(["scope_note"]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_record_is_clean(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / RUN
    base.mkdir(parents=True, exist_ok=True)
    (base / "pytest.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_one_note_per_record_and_the_round_is_named(tmp_path: Path) -> None:
    build(tmp_path, note="scripts/ghost.py is the module.")
    bad = arm(tmp_path)
    assert len(bad) == 1 and bad[0].startswith(f"{RUN} ")


def test_a_note_naming_a_json_artifact_is_judged(tmp_path: Path) -> None:
    build(tmp_path, note="benchmarks is not in the pattern, docs/none.md is.")
    bad = arm(tmp_path)
    assert len(bad) == 1 and "docs/none.md" in bad[0]

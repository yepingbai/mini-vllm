"""Artifacts a round says publish rebuilt must be files the tree holds."""

import json

from pathlib import Path

from scripts import check_release_state as crs

ROOT = Path(__file__).resolve().parents[1]


def build(tmp_path, rows=None, files=()):
    """Write one gates/<id>/no_gate.json per row and the named files."""
    rows = {"000001": ["benchmarks/results/GATE_REGISTRY.md"]} if rows is None else rows
    gates = tmp_path / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    for rid, named in rows.items():
        (gates / rid).mkdir()
        (gates / rid / "no_gate.json").write_text(
            json.dumps({"regenerated_artifacts_by_publish": named}), encoding="utf-8"
        )
    for rel in files:
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x", encoding="utf-8")
    return tmp_path


def arm(root):
    return crs._regenerated_artifacts_it_names_exist_unbound(root)


def test_a_named_file_that_exists_passes(tmp_path):
    root = build(tmp_path, files=["benchmarks/results/GATE_REGISTRY.md"])
    assert arm(root) == []


def test_a_named_file_that_is_missing_breaks(tmp_path):
    assert "does not hold" in " ".join(arm(build(tmp_path)))


def test_the_missing_path_is_quoted(tmp_path):
    assert "GATE_REGISTRY.md" in " ".join(arm(build(tmp_path)))


def test_the_round_is_named(tmp_path):
    assert "000001" in " ".join(arm(build(tmp_path)))


def test_several_rows_are_each_checked(tmp_path):
    rows = {"000001": ["benchmarks/results/a.md"], "000002": ["benchmarks/results/b.md"]}
    assert "000002" in " ".join(arm(build(tmp_path, rows=rows)))


def test_one_missing_among_several_named_breaks(tmp_path):
    rows = {"000001": ["benchmarks/results/a.md", "benchmarks/results/b.md"]}
    root = build(tmp_path, rows=rows, files=["benchmarks/results/a.md"])
    assert len(arm(root)) == 1


def test_a_repeated_entry_breaks(tmp_path):
    rows = {"000001": ["benchmarks/results/a.md", "benchmarks/results/a.md"]}
    root = build(tmp_path, rows=rows, files=["benchmarks/results/a.md"])
    assert "twice" in " ".join(arm(root))


def test_the_repeated_entry_appears_once_in_the_report(tmp_path):
    rows = {"000001": ["benchmarks/results/a.md", "benchmarks/results/a.md"]}
    root = build(tmp_path, rows=rows, files=["benchmarks/results/a.md"])
    assert len(arm(root)) == 1


def test_an_empty_list_is_not_judged(tmp_path):
    assert arm(build(tmp_path, rows={"000001": []})) == []


def test_a_missing_field_is_not_judged(tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "000001"
    gates.mkdir(parents=True)
    (gates / "no_gate.json").write_text(json.dumps({"run_id": "000001"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_value_that_is_not_a_list_is_not_judged(tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "000001"
    gates.mkdir(parents=True)
    (gates / "no_gate.json").write_text(
        json.dumps({"regenerated_artifacts_by_publish": "benchmarks/results/a.md"}),
        encoding="utf-8",
    )
    assert arm(tmp_path) == []


def test_an_entry_that_is_not_a_string_is_not_judged(tmp_path):
    assert arm(build(tmp_path, rows={"000001": [7]})) == []


def test_a_blank_entry_is_not_judged(tmp_path):
    assert arm(build(tmp_path, rows={"000001": ["   "]})) == []


def test_an_unreadable_row_is_skipped(tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "000001"
    gates.mkdir(parents=True)
    (gates / "no_gate.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_tree_without_gates_passes(tmp_path):
    assert arm(tmp_path) == []


def test_the_archive_is_clean():
    assert crs._regenerated_artifacts_it_names_exist_unbound(ROOT) == []

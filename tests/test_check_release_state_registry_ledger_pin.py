"""A published registry's ledger digest must still name the ledger beside it."""

import hashlib
import json
from pathlib import Path

from scripts import check_release_state as crs

ROOT = Path(__file__).resolve().parents[1]


def digest(ledger):
    sha = hashlib.sha256()
    for path in sorted(ledger.glob("*.json")):
        sha.update(path.name.encode("utf-8"))
        sha.update(b"\0")
        sha.update(path.read_bytes())
        sha.update(b"\0")
    return "sha256:" + sha.hexdigest()


def build(tmp_path, rows=None, stated=None, page=None):
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    for name, body in (rows or {"000001.json": {"run_id": "000001"}}).items():
        (ledger / name).write_text(json.dumps(body), encoding="utf-8")
    results = tmp_path / "benchmarks" / "results"
    results.mkdir(parents=True)
    value = digest(ledger) if stated is None else stated
    (results / "gate_registry.json").write_text(
        json.dumps({"ledger_digest": value}), encoding="utf-8")
    if page is not None:
        text = page if page else f"ledger digest: `{value}`\n"
        (results / "GATE_REGISTRY.md").write_text(text, encoding="utf-8")
    return tmp_path


def arm(root):
    return crs._registry_pins_the_ledger_it_was_built_from_unbound(root)


def test_a_digest_of_the_ledger_beside_it_agrees(tmp_path):
    assert arm(build(tmp_path)) == []


def test_a_digest_of_another_ledger_is_a_break(tmp_path):
    other = "sha256:" + "0" * 64
    bad = arm(build(tmp_path, stated=other))
    assert len(bad) == 1 and "pins the ledger" in bad[0]


def test_a_gained_row_is_a_break(tmp_path):
    root = build(tmp_path)
    (root / "benchmarks" / "ledger" / "000002.json").write_text("{}", encoding="utf-8")
    bad = arm(root)
    assert len(bad) == 1


def test_a_page_printing_the_same_digest_agrees(tmp_path):
    assert arm(build(tmp_path, page="")) == []


def test_a_page_printing_another_digest_is_a_break(tmp_path):
    bad = arm(build(tmp_path, page="ledger digest: `sha256:" + "1" * 64 + "`\n"))
    assert len(bad) == 1 and "GATE_REGISTRY.md" in bad[0]


def test_a_page_without_a_digest_is_not_judged(tmp_path):
    assert arm(build(tmp_path, page="no digest here\n")) == []


def test_a_registry_without_a_digest_is_not_judged(tmp_path):
    root = build(tmp_path)
    path = root / "benchmarks" / "results" / "gate_registry.json"
    path.write_text(json.dumps({"entries": []}), encoding="utf-8")
    assert arm(root) == []


def test_a_digest_of_the_wrong_shape_is_not_judged(tmp_path):
    assert arm(build(tmp_path, stated="sha256:short")) == []


def test_a_registry_that_is_not_an_object_is_not_judged(tmp_path):
    root = build(tmp_path)
    path = root / "benchmarks" / "results" / "gate_registry.json"
    path.write_text("[1, 2]", encoding="utf-8")
    assert arm(root) == []


def test_a_tree_without_the_registry_agrees(tmp_path):
    assert arm(tmp_path) == []


def test_a_tree_without_the_ledger_agrees(tmp_path):
    results = tmp_path / "benchmarks" / "results"
    results.mkdir(parents=True)
    (results / "gate_registry.json").write_text(json.dumps({"ledger_digest": "sha256:" + "0" * 64}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_two_rows_digest_differently(tmp_path):
    one = build(tmp_path / "a", rows={"000001.json": {"run_id": "1"}})
    two = build(tmp_path / "b", rows={"000001.json": {"run_id": "2"}})
    assert arm(one) == [] and arm(two) == []


def test_the_page_is_read_when_present(tmp_path):
    root = build(tmp_path)
    (root / "benchmarks" / "results" / "GATE_REGISTRY.md").write_text(
        "| ledger digest | sha256:" + "2" * 64 + " |\n", encoding="utf-8")
    assert len(arm(root)) == 1


def test_the_archive_agrees():
    assert arm(ROOT) == []

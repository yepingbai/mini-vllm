"""Tests for the arm that re-derives the registry's ledger digest."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_registry_digest_is_the_archive_it_pins_unbound"


def _module():
    spec = importlib.util.spec_from_file_location(
        "release_state_under_test", ROOT / "scripts" / "check_release_state.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def arm():
    return getattr(_module(), ARM)


def _digest(entries: list[tuple[str, bytes]]) -> str:
    sha = hashlib.sha256()
    for name, payload in sorted(entries):
        sha.update(name.encode("utf-8"))
        sha.update(b"\0")
        sha.update(payload)
        sha.update(b"\0")
    return "sha256:" + sha.hexdigest()


def _root(tmp_path: Path, entries: list[tuple[str, bytes]] | None = None,
          stored: str | None = None, registry: object | None = "auto") -> Path:
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    rows = entries if entries is not None else [
        ("084008.json", b'{"run_id": "084008"}\n'),
        ("130537.json", b'{"run_id": "130537"}\n'),
    ]
    for name, payload in rows:
        (ledger / name).write_bytes(payload)
    if registry is None:
        return tmp_path
    results = tmp_path / "benchmarks" / "results"
    results.mkdir(parents=True, exist_ok=True)
    document = registry if registry != "auto" else {"ledger_digest": _digest(rows)}
    if isinstance(document, dict) and stored is not None:
        document = dict(document)
        document["ledger_digest"] = stored
    (results / "gate_registry.json").write_text(
        json.dumps(document), encoding="utf-8")
    return tmp_path


def test_a_digest_of_its_own_ledger_is_silent(arm, tmp_path):
    assert arm(_root(tmp_path)) == []


def test_a_digest_of_other_bytes_breaks(arm, tmp_path):
    root = _root(tmp_path, stored=_digest([("084008.json", b"{}")]))
    assert len(arm(root)) == 1


def test_a_digest_without_its_prefix_breaks(arm, tmp_path):
    root = _root(tmp_path)
    text = (root / "benchmarks" / "results" / "gate_registry.json").read_text()
    document = json.loads(text)
    document["ledger_digest"] = document["ledger_digest"].split(":", 1)[1]
    (root / "benchmarks" / "results" / "gate_registry.json").write_text(
        json.dumps(document), encoding="utf-8")
    assert len(arm(root)) == 1


def test_a_row_added_after_stamping_breaks(arm, tmp_path):
    root = _root(tmp_path)
    (root / "benchmarks" / "ledger" / "140355.json").write_bytes(b'{"run_id": "140355"}\n')
    assert len(arm(root)) == 1


def test_a_row_edited_after_stamping_breaks(arm, tmp_path):
    root = _root(tmp_path)
    (root / "benchmarks" / "ledger" / "130537.json").write_bytes(b'{"run_id": "130537", "decision": "accepted"}\n')
    assert len(arm(root)) == 1


def test_a_row_removed_after_stamping_breaks(arm, tmp_path):
    root = _root(tmp_path)
    (root / "benchmarks" / "ledger" / "130537.json").unlink()
    assert len(arm(root)) == 1


def test_a_renamed_row_breaks_even_with_the_same_bytes(arm, tmp_path):
    root = _root(tmp_path)
    path = root / "benchmarks" / "ledger" / "130537.json"
    path.rename(path.with_name("130538.json"))
    assert len(arm(root)) == 1


def test_the_entries_are_hashed_in_filename_order(arm, tmp_path):
    rows = [("b.json", b'{"x": 1}\n'), ("a.json", b'{"y": 2}\n')]
    root = _root(tmp_path, entries=rows)
    assert arm(root) == []


def test_the_name_and_the_bytes_are_separated(arm, tmp_path):
    # the same concatenation reached by two different splits must not collide
    left = _digest([("a.json", b"xy")])
    right = _digest([("a.jsonx", b"y")])
    assert left != right


def test_the_break_names_the_stored_digest(arm, tmp_path):
    stored = _digest([("084008.json", b"{}")])
    message = arm(_root(tmp_path, stored=stored))[0]
    assert stored in message


def test_the_break_names_the_recomputed_digest(arm, tmp_path):
    rows = [("084008.json", b'{"run_id": "084008"}\n')]
    root = _root(tmp_path, entries=rows, stored=_digest([("stale.json", b"")]))
    message = arm(root)[0]
    assert _digest(rows) in message


def test_the_break_counts_the_entries_it_hashed(arm, tmp_path):
    message = arm(_root(tmp_path, stored=_digest([])))[0]
    assert "2 ledger entries" in message


def test_an_empty_ledger_is_silent(arm, tmp_path):
    root = _root(tmp_path, entries=[])
    document = json.loads((root / "benchmarks" / "results" / "gate_registry.json").read_text())
    document["ledger_digest"] = _digest([])
    (root / "benchmarks" / "results" / "gate_registry.json").write_text(
        json.dumps(document), encoding="utf-8")
    assert arm(root) == []


def test_a_missing_registry_is_silent(arm, tmp_path):
    assert arm(_root(tmp_path, registry=None)) == []


def test_a_registry_that_is_not_an_object_is_silent(arm, tmp_path):
    assert arm(_root(tmp_path, registry=[1, 2, 3])) == []


def test_a_digest_that_is_not_a_string_is_silent(arm, tmp_path):
    assert arm(_root(tmp_path, stored=17)) == []


def test_the_archive_holds_the_digest_it_states_and_the_arm_is_wired(arm):
    assert arm(ROOT) == []
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_registry_digest_is_the_archive_it_pins = "
        "_registry_digest_is_the_archive_it_pins_unbound(root)\n"
    ) in source
    assert (
        "a registry pins a ledger digest its own archive does not hash to: "
    ) in source

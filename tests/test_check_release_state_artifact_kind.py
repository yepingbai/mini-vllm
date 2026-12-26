"""An artifact's ``kind`` must name the file it is written into.

A run directory holds three fixed names -- ``no_gate.json``, ``gate.json``,
``pytest.json`` -- and each name means a role.  ``kind`` restates the role inside
the file, and a reader that dispatches on it has no other way to know that a
``no_gate.json`` claiming ``kind: gate`` is not a gate.

Measured: 2666 files across 1377 directories carry one of the three names; 1375
state a ``kind`` and every one names its own file.  1291 older artifacts state no
``kind`` and are left unjudged, because a file that does not describe itself is
not describing itself wrongly.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _write(root, run, name, payload):
    folder = Path(root) / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(json.dumps(payload))


def test_the_three_names_are_green(tmp_path):
    _write(tmp_path, "130000", "no_gate.json", {"kind": "no_gate"})
    _write(tmp_path, "130000", "gate.json", {"kind": "gate"})
    _write(tmp_path, "130000", "pytest.json", {"kind": "pytest"})
    assert crs._artifact_kind_unbound(tmp_path) == []


def test_a_gate_claiming_pytest_is_red(tmp_path):
    _write(tmp_path, "130001", "gate.json", {"kind": "pytest"})
    bad = crs._artifact_kind_unbound(tmp_path)
    assert len(bad) == 1 and bad[0].startswith("130001:")


def test_a_tooling_verdict_claiming_a_gate_is_red(tmp_path):
    """The misdirection that matters: a no-gate round read as a gated pass."""
    _write(tmp_path, "130002", "no_gate.json", {"kind": "gate"})
    bad = crs._artifact_kind_unbound(tmp_path)
    assert len(bad) == 1 and "no_gate.json" in bad[0] and "gate" in bad[0]


def test_a_suite_claiming_a_verdict_is_red(tmp_path):
    _write(tmp_path, "130003", "pytest.json", {"kind": "no_gate"})
    assert len(crs._artifact_kind_unbound(tmp_path)) == 1


def test_the_text_names_the_file_and_the_role_it_means(tmp_path):
    _write(tmp_path, "130004", "pytest.json", {"kind": "gate"})
    text = crs._artifact_kind_unbound(tmp_path)[0]
    assert "pytest.json" in text and "'gate'" in text and "'pytest'" in text


def test_an_artifact_without_a_kind_is_not_judged(tmp_path):
    _write(tmp_path, "130005", "no_gate.json", {"passed": False})
    assert crs._artifact_kind_unbound(tmp_path) == []


def test_a_kind_that_is_not_a_name_is_red(tmp_path):
    _write(tmp_path, "130006", "gate.json", {"kind": 3})
    bad = crs._artifact_kind_unbound(tmp_path)
    assert len(bad) == 1 and "not a name" in bad[0]


def test_a_null_kind_is_red(tmp_path):
    _write(tmp_path, "130007", "pytest.json", {"kind": None})
    assert len(crs._artifact_kind_unbound(tmp_path)) == 1


def test_a_boolean_kind_is_red(tmp_path):
    _write(tmp_path, "130008", "no_gate.json", {"kind": True})
    assert len(crs._artifact_kind_unbound(tmp_path)) == 1


def test_surrounding_space_does_not_make_a_mismatch(tmp_path):
    _write(tmp_path, "130009", "gate.json", {"kind": " gate "})
    assert crs._artifact_kind_unbound(tmp_path) == []


def test_case_still_matters(tmp_path):
    _write(tmp_path, "130010", "gate.json", {"kind": "Gate"})
    assert len(crs._artifact_kind_unbound(tmp_path)) == 1


def test_a_file_that_does_not_parse_is_not_judged(tmp_path):
    folder = Path(tmp_path) / "benchmarks" / "results" / "gates" / "130011"
    folder.mkdir(parents=True)
    (folder / "gate.json").write_text("{not json")
    assert crs._artifact_kind_unbound(tmp_path) == []


def test_a_bare_list_artifact_is_not_judged(tmp_path):
    folder = Path(tmp_path) / "benchmarks" / "results" / "gates" / "130012"
    folder.mkdir(parents=True)
    (folder / "pytest.json").write_text("[]")
    assert crs._artifact_kind_unbound(tmp_path) == []


def test_other_file_names_are_not_judged(tmp_path):
    _write(tmp_path, "130013", "comparison.json", {"kind": "gate"})
    assert crs._artifact_kind_unbound(tmp_path) == []


def test_an_empty_tree_is_green(tmp_path):
    assert crs._artifact_kind_unbound(tmp_path) == []

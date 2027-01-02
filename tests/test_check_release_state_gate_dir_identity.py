"""Every artifact in a gate directory must name that directory's run.

Measured on the intact archive: 1420 round directories hold 4096 recognisable
artifacts (307 proposals, 1037 decisions, 1344 no_gate, 1374 pytest, 34 gate),
1031 of them state a ``run_id`` and every one names its own directory, and no
directory's artifacts disagree with each other.  Zero contradictions once the
decimal spelling is compared instead of the type.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402

RUN = "010008"


def _gate(root, name=RUN, bodies=None, text=None):
    gate = Path(root) / "benchmarks" / "results" / "gates" / name
    gate.mkdir(parents=True, exist_ok=True)
    if bodies is None:
        bodies = {"no_gate.json": {"run_id": name, "kind": "no_gate"},
                  "pytest.json": {"run_id": name, "passed": 3}}
    for filename, body in bodies.items():
        payload = text if text is not None else json.dumps(body)
        (gate / filename).write_text(payload)


def test_the_real_archive_states_one_run_per_directory():
    assert crs._gate_dir_run_identity_unbound(ROOT) == []


def test_agreeing_artifacts_pass(tmp_path):
    _gate(tmp_path)
    assert crs._gate_dir_run_identity_unbound(tmp_path) == []


def test_an_artifact_from_another_round_is_a_contradiction(tmp_path):
    _gate(tmp_path, bodies={"no_gate.json": {"run_id": "999999"},
                            "pytest.json": {"run_id": RUN}})
    bad = crs._gate_dir_run_identity_unbound(tmp_path)
    assert any("999999" in line for line in bad)


def test_disagreeing_artifacts_are_a_contradiction(tmp_path):
    _gate(tmp_path, bodies={"no_gate.json": {"run_id": RUN},
                            "pytest.json": {"run_id": "999999"}})
    bad = crs._gate_dir_run_identity_unbound(tmp_path)
    assert len(bad) == 2


def test_an_integer_that_spells_the_run_passes(tmp_path):
    _gate(tmp_path, name="234625", bodies={"no_gate.json": {"run_id": 234625},
                                           "pytest.json": {"run_id": 234625}})
    assert crs._gate_dir_run_identity_unbound(tmp_path) == []


def test_a_zero_padded_directory_passes_its_own_integer(tmp_path):
    _gate(tmp_path, name="000002", bodies={"no_gate.json": {"run_id": 2},
                                           "pytest.json": {"run_id": 2}})
    assert crs._gate_dir_run_identity_unbound(tmp_path) == []


def test_a_string_and_the_same_integer_agree(tmp_path):
    _gate(tmp_path, name="000002", bodies={"no_gate.json": {"run_id": "2"},
                                           "pytest.json": {"run_id": 2}})
    assert crs._gate_dir_run_identity_unbound(tmp_path) == []


def test_an_artifact_that_states_no_run_is_silent(tmp_path):
    _gate(tmp_path, bodies={"no_gate.json": {"kind": "no_gate"}})
    assert crs._gate_dir_run_identity_unbound(tmp_path) == []


def test_a_dir_without_artifacts_is_silent(tmp_path):
    (Path(tmp_path) / "benchmarks" / "results" / "gates" / RUN).mkdir(parents=True)
    assert crs._gate_dir_run_identity_unbound(tmp_path) == []


def test_an_archive_without_gates_is_silent(tmp_path):
    assert crs._gate_dir_run_identity_unbound(tmp_path) == []


def test_a_list_shaped_artifact_states_nothing(tmp_path):
    _gate(tmp_path, bodies={"no_gate.json": {"run_id": RUN}},
          text=json.dumps([{"id": "p1"}]))
    assert crs._gate_dir_run_identity_unbound(tmp_path) == []


def test_an_unparsable_artifact_states_nothing(tmp_path):
    _gate(tmp_path, bodies={"no_gate.json": {"run_id": RUN}})
    (tmp_path / "benchmarks" / "results" / "gates" / RUN / "pytest.json").write_text("{")
    assert crs._gate_dir_run_identity_unbound(tmp_path) == []


def test_an_empty_string_states_nothing(tmp_path):
    _gate(tmp_path, bodies={"no_gate.json": {"run_id": ""}})
    assert crs._gate_dir_run_identity_unbound(tmp_path) == []


def test_a_bool_is_not_a_run_id(tmp_path):
    _gate(tmp_path, bodies={"no_gate.json": {"run_id": True}})
    assert crs._gate_dir_run_identity_unbound(tmp_path) == []

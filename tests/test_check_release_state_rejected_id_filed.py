"""A decision may only reject a proposal id it also files."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_decision_rejects_only_ids_it_filed_unbound"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_release_state"] = module
    spec.loader.exec_module(module)
    return module


def _decision(root: Path, run: str, body) -> Path:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    text = body if isinstance(body, str) else json.dumps(body)
    (gate / "proposals_decision.json").write_text(text, encoding="utf-8")
    return root


def _round(root: Path, run: str, filed, rejected) -> Path:
    return _decision(
        root,
        run,
        {
            "run_id": run,
            "filed": list(filed),
            "rejected": [{"id": name, "reason": "declined"} for name in rejected],
        },
    )


def test_a_rejection_among_the_filed_ids_is_green(checked, tmp_path):
    _round(tmp_path, "130000", ["130000-p1", "130000-p2"], ["130000-p2"])
    assert checked._decision_rejects_only_ids_it_filed_unbound(tmp_path) == []


def test_a_rejection_of_an_unknown_id_is_reported(checked, tmp_path):
    _round(tmp_path, "130000", ["130000-p1"], ["130000-p9"])
    findings = checked._decision_rejects_only_ids_it_filed_unbound(tmp_path)
    assert len(findings) == 1
    assert "130000" in findings[0] and "130000-p9" in findings[0]


def test_every_unknown_id_is_reported(checked, tmp_path):
    _round(tmp_path, "130000", ["130000-p1"], ["130000-p8", "130000-p9"])
    assert len(checked._decision_rejects_only_ids_it_filed_unbound(tmp_path)) == 2


def test_a_round_without_rejections_is_green(checked, tmp_path):
    _round(tmp_path, "130000", ["130000-p1"], [])
    assert checked._decision_rejects_only_ids_it_filed_unbound(tmp_path) == []


def test_a_decision_without_a_filed_list_is_not_judged(checked, tmp_path):
    _decision(tmp_path, "130000", {"run_id": "130000", "rejected": [{"id": "x"}]})
    assert checked._decision_rejects_only_ids_it_filed_unbound(tmp_path) == []


def test_a_decision_without_a_rejected_list_is_not_judged(checked, tmp_path):
    _decision(tmp_path, "130000", {"run_id": "130000", "filed": ["130000-p1"]})
    assert checked._decision_rejects_only_ids_it_filed_unbound(tmp_path) == []


def test_an_entry_without_a_string_id_is_not_judged(checked, tmp_path):
    _decision(
        tmp_path,
        "130000",
        {"run_id": "130000", "filed": ["130000-p1"], "rejected": [{"reason": "no id"}, 7]},
    )
    assert checked._decision_rejects_only_ids_it_filed_unbound(tmp_path) == []


def test_a_non_string_filed_entry_does_not_count(checked, tmp_path):
    _decision(
        tmp_path,
        "130000",
        {"run_id": "130000", "filed": [7, "130000-p1"], "rejected": [{"id": "130000-p1"}]},
    )
    assert checked._decision_rejects_only_ids_it_filed_unbound(tmp_path) == []


def test_the_grandfathered_round_is_read_as_itself(checked, tmp_path):
    _round(tmp_path, "073020", ["073020-l1"], ["m2bytes:head-blocking"])
    assert checked._decision_rejects_only_ids_it_filed_unbound(tmp_path) == []


def test_the_grandfather_names_one_round_only(checked, tmp_path):
    _round(tmp_path, "073021", ["073021-l1"], ["m2bytes:head-blocking"])
    assert len(checked._decision_rejects_only_ids_it_filed_unbound(tmp_path)) == 1


def test_two_rounds_are_judged_on_their_own(checked, tmp_path):
    _round(tmp_path, "130000", ["130000-p1"], ["130000-p1"])
    _round(tmp_path, "140000", ["140000-p1"], ["140000-p2"])
    findings = checked._decision_rejects_only_ids_it_filed_unbound(tmp_path)
    assert len(findings) == 1 and "140000" in findings[0]


def test_a_decision_that_will_not_parse_is_not_judged(checked, tmp_path):
    _decision(tmp_path, "130000", "{not json")
    assert checked._decision_rejects_only_ids_it_filed_unbound(tmp_path) == []


def test_the_real_archive_still_passes(checked):
    assert checked._decision_rejects_only_ids_it_filed_unbound(ROOT) == []

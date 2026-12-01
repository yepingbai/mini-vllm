"""Pin the G1 reader that ``record_ledger.tests_passed`` does not have.

Measured on this tree: ``benchmarks/results/gates/*/pytest.json`` ships in two
shapes -- 6 ``{"passed": true}`` bool stamps and **98** count payloads
``{"passed": N, "failed": M, "errors": K, "result": "..."}``.  ``tests_passed``
(``record_ledger.py:153-174``) honours only the bool, so all 98 count payloads
answer ``None`` -- including the six whose own numbers say ``1 failed`` (104950,
105920, 110939, 112435, 113341, 114408).  ``None`` is legal for an ``accepted``
row (``record_ledger.py:301`` refuses only ``is False``), and the dashboard
predicate (``benchmarks/make_dashboard.py:145``) and
``scripts/check_release_state.py:188`` likewise treat it as a blank square, so a
red suite is certified accepted with every consumer silent.  Running the real
CLI with 114408's byte-identical ``pytest.json`` beside a passing comparison
records ``decision: accepted`` / ``G1_tests: null`` and exits 0.

``scripts/check_g1_binding.py`` derives the verdict from the counts.  These
tests hold it to three things: the derivation table, zero false positives on the
152-row archive (the six red rows are ``rejected`` and must stay reported, not
refused), and a refusal the moment an accepted row keeps a ``null`` G1 while its
own evidence is red.

No model, no server, no git, no network: the archive under test is the real
``benchmarks/`` tree, read-only.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "check_g1_binding.py"
REPO = SCRIPT.parent.parent
GATES = REPO / "benchmarks" / "results" / "gates"
LEDGER = REPO / "benchmarks" / "ledger"

spec = importlib.util.spec_from_file_location("check_g1_binding", SCRIPT)
g1 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g1)

if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from scripts import record_ledger  # noqa: E402

#: The six dirs whose own ``pytest.json`` says ``1 failed``.
RED_RUNS = ("104950", "105920", "110939", "112435", "113341", "114408")


def _payload(run_id: str) -> dict:
    return json.loads((GATES / run_id / "pytest.json").read_text())


# --------------------------------------------------------------------------- #
# the derivation itself
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "payload, expected",
    [
        ({"passed": True}, True),
        ({"passed": False}, False),
        ({"passed": 905, "failed": 1, "errors": 0}, False),
        ({"passed": 905, "failed": 0, "errors": 0}, True),
        ({"passed": 242, "summary": "242 passed, 1 warning in 3.74s"}, True),
        ({"passed": 671, "summary": "1 failed, 671 passed in 24.4s"}, False),
        # a red count outranks a green flag: the recorder's bool short-circuit
        ({"passed": True, "failed": 1}, False),
        ({"passed": 0, "failed": 0, "errors": 0}, False),
        ({"passed": None, "skipped": True}, None),
        ({}, None),
        (None, None),
        ("true", None),
        ({"passed": "false"}, None),
    ],
)
def test_derive_reads_the_count_shape(payload, expected):
    assert g1.derive(payload) is expected


def test_record_ledger_cannot_read_a_single_red_count_payload():
    """The contradiction this cycle closes, measured on the six real dirs.

    When ``record_ledger.py`` learns the count shape this test must be deleted
    (not relaxed): its job is to be the measurement, not the ceiling.
    """
    blind = 0
    for run_id in RED_RUNS:
        payload = _payload(run_id)
        assert payload["failed"] > 0, run_id
        assert record_ledger.tests_passed(payload) is None, (
            f"{run_id}: record_ledger.tests_passed read a red count payload as a "
            f"verdict; this test's premise has changed"
        )
        assert g1.derive(payload) is False, run_id
        blind += 1
    assert blind == 6


def test_every_count_payload_now_has_a_verdict():
    """98 of 105 payloads were 'not assessed' by construction; 0 stay unread."""
    payloads = [json.loads(p.read_text()) for p in sorted(GATES.glob("*/pytest.json"))]
    counts = [p for p in payloads if isinstance(p.get("passed"), int)
              and not isinstance(p.get("passed"), bool)]
    assert len(counts) == 98
    unreadable = [p for p in counts if g1.derive(p) is None]
    assert unreadable == []


# --------------------------------------------------------------------------- #
# archive mode: zero false positives, loud on the laundering event
# --------------------------------------------------------------------------- #


def test_archive_is_clean_on_todays_tree():
    """7 historical accepted rows ship no evidence; 6 red rows are rejected."""
    assert len(list(LEDGER.glob("*.json"))) == 152
    assert g1.archive(LEDGER, GATES) == []


def test_archive_refuses_an_accepted_row_with_a_red_but_unread_pytest_json(tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates"
    ledger = tmp_path / "benchmarks" / "ledger"
    (gates / "990001").mkdir(parents=True)
    ledger.mkdir(parents=True)
    (gates / "990001" / "pytest.json").write_text(json.dumps(_payload("114408")))
    (ledger / "990001.json").write_text(json.dumps({
        "run_id": "990001",
        "decision": "accepted",
        "gates": {"G1_tests": None, "G2_accuracy": True, "G3_performance": True},
    }))
    problems = g1.archive(ledger, gates)
    assert [code for _level, code, _msg in problems] == ["G1-accepted-unbound"]
    assert "verdict is False" in problems[0][2]


def test_prospective_mode_flags_the_real_red_dir():
    codes = [code for _level, code, _msg in g1.check_dir(GATES / "114408")]
    assert codes == ["G1-red-suite"]


def test_prospective_mode_keeps_a_green_dir_quiet():
    assert g1.check_dir(GATES / "115006") == []
    assert g1.check_dir(GATES / "104009") == []

"""Pin the writer's half of the ``changed_files`` rule (RELEASE_STANDARD.md 10.1).

A gate record's ``changed_files`` is written before the artifacts commit exists,
so it is honest only if it declares what the round *will ship*: its own
``gates/<run_id>/`` artifacts, its own ledger row and the runbook section.  The
archive pays for the other reading: ``gates/083433`` declared 4 paths and
shipped 27, ``gates/084039`` the same, and A317 reported 23 absent paths one
cycle later -- after the row had already become immutable.

``changed_files_gaps`` refuses those omissions while they can still be fixed.
The last two cases pin the two shapes it must NOT judge: a comparison with no
list at all (a gated round passes ``comparison.json``, whose ``changed_files``
is A3's business, not this function's) and a declaration that is complete.
"""

from __future__ import annotations

from scripts import record_ledger

RUN = "091920"


def _comparison(*names):
    return {"changed_files": list(names)}


def test_a_declaration_that_names_the_round_is_clean():
    payload = _comparison(
        "benchmarks/results/gates/%s/no_gate.json" % RUN,
        "benchmarks/ledger/%s.json" % RUN,
        "docs/CYCLE_RUNBOOK.md",
        "scripts/record_ledger.py",
    )
    assert record_ledger.changed_files_gaps(payload, RUN) is None


def test_a_code_only_declaration_names_what_it_forgot():
    payload = _comparison("scripts/check_evidence.py", "README.md")
    message = record_ledger.changed_files_gaps(payload, RUN)
    assert message.startswith("error: "), message
    assert "benchmarks/ledger/%s.json" % RUN in message
    assert "docs/CYCLE_RUNBOOK.md" in message
    assert "benchmarks/results/gates/%s/" % RUN in message


def test_a_comparison_without_a_list_is_not_judged():
    assert record_ledger.changed_files_gaps({"kind": "comparison"}, RUN) is None


def test_a_gate_path_without_the_ledger_row_names_only_the_row():
    payload = _comparison(
        "benchmarks/results/gates/%s/pytest.json" % RUN,
        "docs/CYCLE_RUNBOOK.md",
    )
    message = record_ledger.changed_files_gaps(payload, RUN)
    assert message is not None
    assert "benchmarks/ledger/%s.json" % RUN in message
    assert "docs/CYCLE_RUNBOOK.md" not in message

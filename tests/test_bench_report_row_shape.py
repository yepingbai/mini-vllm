"""The two report writers must survive a row field whose *shape* is wrong.

Both readers trust a hand-authorable field to have the type the writer that
usually fills it happens to produce, and both then crash with a bare
``TypeError``/``AttributeError`` that names neither the row nor the field:

* ``benchmarks/make_dashboard.py:185`` read ``(entry.get("metrics") or {}).get(case)``.
  ``or {}`` covers an absent key, a ``null`` and an empty ``{}`` -- but a *truthy*
  non-dict (``"metrics": "none"``, ``"metrics": ["decode_b1"]``, ``"metrics": 1``)
  reaches ``.get`` and raises ``AttributeError: 'str' object has no attribute 'get'``
  out of the whole board build.  ``metrics`` is not machine-owned: ``record_ledger.py:973``
  copies ``comparison["metrics"]`` verbatim into the row, and the ``no_gate``
  comparison is written by hand (``docs/CYCLE_RUNBOOK.md`` records that path), so a
  human typo is enough.  The twelve ``metrics`` readers in ``scripts/check_evidence.py``
  already read the field the way this test now requires -- ``row.get("metrics") if
  isinstance(row.get("metrics"), dict) else {}`` -- so this is house style being
  applied to the one reader that missed it, not a new convention.
* ``benchmarks/make_trend.py:219`` sliced ``entry.get("created_at", '')[:19]``.
  The default only covers an *absent* key: a present ``null`` returns ``None`` and
  ``None[:19]`` raises ``TypeError``.  The same file already guards the field twice
  (``:34`` sorts on ``e.get("created_at") or ""``, ``:182`` renders
  ``str(latest.get("created_at") or "")[:10]``), and ``make_dashboard`` guards it
  three times (``:221``, ``:222`` via ``_stamp``, ``:753``) -- so ``:219`` was the
  outlier, not the rule.

Neither shape occurs in the archive today (0 rows), which is why neither crash has
ever fired.  That is the reason these tests build the row by hand and assert on the
rendered output rather than on the archive: the guard is for a shape the writers
permit but no cycle has produced yet, and the honest claim is "the reader no longer
dies", never "this crash happened".
"""

from __future__ import annotations

import json

import pytest

from benchmarks import make_dashboard, make_trend


def _write(tmp_path, rows):
    ledger = tmp_path / "ledger"
    ledger.mkdir(exist_ok=True)
    for row in rows:
        (ledger / f"{row['run_id']}.json").write_text(json.dumps(row), encoding="utf-8")
    return ledger


def _row(run_id, **overrides):
    row = {
        "run_id": run_id,
        "created_at": "2026-12-19T11:18:15+0800",
        "decision": "rejected",
        "kind": "no_gate",
        "perf_index": 1.0,
        "reason": "no construction",
        "accuracy": {"exact": None, "total": None},
        "metrics": None,
        "failure_reasons": [],
    }
    row.update(overrides)
    return row


# Shapes a hand-authored row can carry that are *not* mappings, and that ``or {}``
# does not cover because all of them are truthy.  Shared by every shape test below.
_NOT_A_MAPPING = ["none", ["exact"], 1, True, "4/4"]


# --------------------------------------------------------------------------- #
# make_dashboard: a truthy non-dict ``metrics`` carries no cases
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "bad",
    [
        "none",
        ["decode_b1"],
        1,
        True,
        {"decode_b1": "skipped"},  # a mapping, but the case value is not
        {"decode_b1": 3},
        {"decode_b8": ["a"]},
    ],
)
def test_a_truthy_non_dict_metrics_is_read_as_no_cases(tmp_path, bad):
    """``metrics`` that is not a mapping must not take the board down.

    ``or {}`` is not enough: a non-empty string, a non-empty list, a non-zero
    number and ``True`` are all truthy, so they reach ``.get``.  The row itself
    must still appear -- dropping it would hide a cycle from the board, which is
    the failure mode ``load_versions`` explicitly refuses.
    """
    ledger = _write(tmp_path, [_row("120000", metrics=bad)])

    cycles = make_dashboard.load_cycles(ledger)

    assert [c["run_id"] for c in cycles] == ["120000"], (
        f"the row with metrics={bad!r} vanished from the board; a shape error must "
        f"not hide a cycle"
    )
    assert cycles[0]["cases"] == {} or all(
        case["baseline"] is None and case["candidate"] is None
        for case in cycles[0]["cases"].values()
    ), f"metrics={bad!r} was read as if it carried cases: {cycles[0]['cases']}"


def test_a_null_metrics_still_reads_as_no_cases(tmp_path):
    """The shape ``or {}`` already covered must keep working (no regression)."""
    ledger = _write(tmp_path, [_row("120001", metrics=None)])
    cycles = make_dashboard.load_cycles(ledger)
    assert [c["run_id"] for c in cycles] == ["120001"]


@pytest.mark.parametrize("side", ["baseline", "candidate"])
@pytest.mark.parametrize("bad", _NOT_A_MAPPING)
def test_a_truthy_non_dict_side_is_read_as_no_measurement(tmp_path, side, bad):
    """One level further down: ``metrics[case][side]`` is a mapping or nothing.

    ``{"decode_b1": "skipped"}`` was the case-value instance fixed earlier; the
    value *inside* a well-formed case block has the same problem, and reaches the
    same board build through ``make_trend.load``.
    """
    block = {"baseline": {"primary_tok_s": 80.0}, "candidate": {"primary_tok_s": 84.0}}
    block[side] = bad
    ledger = _write(tmp_path, [_row("120016", metrics={"decode_b8": block})])

    cycle = make_dashboard.load_cycles(ledger)[0]

    case = next(c for c in cycle["cases"].values() if c["case"] == "decode_b8")
    assert case[side] is None, f"{side}={bad!r} was read as a measurement"


def test_a_dict_metrics_still_carries_its_cases(tmp_path):
    """The real shape must be untouched -- the guard is a type test, not a drop."""
    metrics = {"decode_b8": {"baseline": {"primary_tok_s": 80.0},
                             "candidate": {"primary_tok_s": 84.0}}}
    ledger = _write(tmp_path, [_row("120002", metrics=metrics)])
    cycles = make_dashboard.load_cycles(ledger)
    case = next(c for c in cycles[0]["cases"].values() if c["case"] == "decode_b8")
    assert case["baseline"] == pytest.approx(80.0)
    assert case["candidate"] == pytest.approx(84.0)


# --------------------------------------------------------------------------- #
# make_trend: a present-but-null ``created_at`` renders a blank cell
# --------------------------------------------------------------------------- #


def _render_trend(tmp_path, monkeypatch, rows):
    ledger = _write(tmp_path, rows)
    results = tmp_path / "results"
    results.mkdir(exist_ok=True)
    monkeypatch.setattr(make_trend, "LEDGER", ledger)
    monkeypatch.setattr(make_trend, "line_chart", lambda series, **kw: "<svg/>")
    make_trend.main(out_dir=results)
    return (results / "PERF_TREND.md").read_text(encoding="utf-8")


def test_a_null_created_at_renders_a_blank_cell_not_a_crash(tmp_path, monkeypatch):
    """``entry.get("created_at", '')`` defaults only the *absent* key.

    A present ``null`` returns ``None`` and ``None[:19]`` is a ``TypeError``, so
    one hand-edited row takes down the whole trend report.  The row must stay
    listed -- with an empty date cell -- because a report that silently loses a
    cycle is worse than one that shows a blank date.
    """
    report = _render_trend(
        tmp_path,
        monkeypatch,
        [
            _row("120003", created_at=None, decision="timeout", reason="construction_timeout"),
            _row("120004"),
        ],
    )

    assert "120003" in report, "the row with a null created_at was dropped from the table"
    assert "120004" in report
    row = next(line for line in report.splitlines() if "120003" in line)
    cells = [cell.strip() for cell in row.strip("|").split("|")]
    assert cells[2] == "", f"expected an empty date cell, got {cells[2]!r} in {row!r}"


# --------------------------------------------------------------------------- #
# The same rule on the other hand-authorable fields of a ledger row.
#
# ``metrics`` was one instance of one rule: *a field whose shape is not the one
# the writers produce carries nothing*.  Four more readers trust the shape and
# each dies with a bare ``AttributeError``/``TypeError`` that names neither the
# row nor the field:
#
# * ``make_dashboard.py:229`` -- ``accuracy`` (``accuracy.get("exact")`` ...)
# * ``make_dashboard.py:262-268`` -- ``candidate`` / ``baseline`` (``.get("sha")``)
# * ``make_dashboard.py:272`` -- ``gates``, copied into the board record verbatim
# * ``make_trend.py:209`` -- ``accuracy`` (``acc.get('exact')``)
# * ``scripts/gate_registry.py:174`` -- ``gates`` (``.get("G4_reproducibility")``)
#
# None of these shapes occurs in the archive today (0 rows of 1370), and that is
# the honest claim here as well: the guards are for shapes the writers permit --
# ``record_ledger.py:973`` copies fields verbatim, and the ``no_gate`` comparison
# is authored by hand -- not for a crash this archive has produced.
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("bad", _NOT_A_MAPPING)
def test_a_truthy_non_dict_accuracy_is_read_as_no_accuracy(tmp_path, bad):
    ledger = _write(tmp_path, [_row("120010", accuracy=bad)])

    cycles = make_dashboard.load_cycles(ledger)

    assert [c["run_id"] for c in cycles] == ["120010"]
    assert cycles[0]["accuracy"] == {"exact": None, "total": None, "passed": None}, (
        f"accuracy={bad!r} was read as if it carried a result"
    )


@pytest.mark.parametrize("field", ["candidate", "baseline"])
@pytest.mark.parametrize("bad", _NOT_A_MAPPING)
def test_a_truthy_non_dict_sha_block_is_read_as_no_sha(tmp_path, field, bad):
    """``candidate``/``baseline`` hold the measured commits; a bad shape is no sha."""
    blocks = {"candidate": {"sha": "a" * 40}, "baseline": {"sha": "b" * 40}}
    blocks[field] = bad  # the field under test overrides the valid shape
    ledger = _write(tmp_path, [_row("120011", **blocks)])

    cycle = make_dashboard.load_cycles(ledger)[0]

    # ``_short_sha`` renders an absent sha as an em dash, never an empty cell.
    got_sha, got_full = (
        (cycle["sha"], cycle["sha_full"])
        if field == "candidate"
        else (cycle["base_sha"], cycle["base_sha_full"])
    )
    assert got_sha == "\u2014", f"{field}={bad!r} produced a sha: {got_sha!r}"
    assert got_full == "", f"{field}={bad!r} produced a full sha: {got_full!r}"


@pytest.mark.parametrize("bad", _NOT_A_MAPPING)
def test_a_truthy_non_dict_gates_is_read_as_no_gates(tmp_path, bad):
    """``gates`` is copied into the board record, so a bad shape must not leak."""
    ledger = _write(tmp_path, [_row("120012", gates=bad)])

    cycle = make_dashboard.load_cycles(ledger)[0]

    assert cycle["gates"] == {}, f"gates={bad!r} leaked into the board record"


def test_the_guarded_fields_keep_their_real_shape(tmp_path):
    """The guards are type tests, not drops: the written shape must survive."""
    row = _row(
        "120013",
        accuracy={"exact": 12, "total": 12, "passed": True},
        candidate={"sha": "76826272" + "0" * 32},
        baseline={"sha": "882232ae" + "0" * 32},
        gates={"G4_reproducibility": "pass"},
    )
    cycle = make_dashboard.load_cycles(_write(tmp_path, [row]))[0]

    assert cycle["accuracy"] == {"exact": 12, "total": 12, "passed": True}
    assert cycle["sha"] == "76826272" and cycle["sha_full"].startswith("76826272")
    assert cycle["base_sha"] == "882232ae"
    assert cycle["gates"] == {"G4_reproducibility": "pass"}


@pytest.mark.parametrize("bad", _NOT_A_MAPPING)
def test_trend_survives_a_truthy_non_dict_accuracy(tmp_path, monkeypatch, bad):
    report = _render_trend(tmp_path, monkeypatch, [_row("120014", accuracy=bad)])
    assert "120014" in report, "the row vanished from the trend report"


@pytest.mark.parametrize("bad", _NOT_A_MAPPING)
def test_registry_survives_a_truthy_non_dict_gates(tmp_path, bad):
    """The registry reads ``gates.G4_reproducibility``; a bad shape is 'not recorded'."""
    from scripts import gate_registry

    ledger = _write(tmp_path, [_row("120015", gates=bad)])

    registry = gate_registry.build_registry(ledger_dir=ledger, gates_dir=tmp_path / "gates")

    row = next(e for e in registry["entries"] if e["run_id"] == "120015")
    assert row["recorded_g4"] is None, (
        f"gates={bad!r} was read as if it carried a gate result: {row['recorded_g4']!r}"
    )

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
from scripts import gate_registry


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
# make_dashboard: a truthy non-dict ``accuracy`` carries no verdict
# --------------------------------------------------------------------------- #


def _cycles_in(tmp_path, rows):
    """``load_cycles`` over a hand-built ledger, so each test gets its own board."""
    ledger = tmp_path / "ledger"
    ledger.mkdir()
    for row in rows:
        (ledger / f"{row['run_id']}.json").write_text(json.dumps(row), encoding="utf-8")
    return make_dashboard.load_cycles(ledger)


@pytest.mark.parametrize("bad", ["12/12", [12], 1, True])
def test_a_truthy_non_dict_accuracy_is_read_as_no_verdict(tmp_path, bad):
    """``accuracy`` is hand-authorable, and ``or {}`` covers only the falsy shapes.

    ``record_ledger`` copies ``comparison["accuracy"]`` into the row and the
    ``no_gate`` comparison is written by hand, so ``"accuracy": "12/12"`` -- the
    exact spelling the runbook quotes for an exact-match verdict -- reaches
    ``accuracy.get("exact")`` and raises ``AttributeError: 'str' object has no
    attribute 'get'`` out of ``load_cycles``, the one loader behind the board,
    ``dashboard.json``, ``make_trend`` and ``prelease_publish``'s
    rebuild-and-compare.  The cycle must stay listed with an empty verdict:
    dropping it hides a cycle, and guessing a verdict is worse than both.
    """
    cycle = _cycles_in(tmp_path, [_row("120005", accuracy=bad)])[0]

    assert cycle["run_id"] == "120005", (
        f"the row with accuracy={bad!r} vanished from the board; a shape error "
        f"must not hide a cycle"
    )
    assert cycle["accuracy"] == {"exact": None, "total": None, "passed": None}, (
        f"accuracy={bad!r} was read as a verdict: {cycle['accuracy']}"
    )
    assert cycle["accepted"] is False


@pytest.mark.parametrize("safe", [[], 0, "", {}, None])
def test_a_falsy_accuracy_stays_safe(tmp_path, safe):
    """The shapes ``or {}`` already covered must keep working (no regression)."""
    cycle = _cycles_in(tmp_path, [_row("120006", accuracy=safe)])[0]
    assert cycle["accuracy"] == {"exact": None, "total": None, "passed": None}


def test_a_dict_accuracy_still_carries_its_verdict(tmp_path):
    """The real shape must be untouched -- the guard is a type test, not a drop."""
    cycle = _cycles_in(
        tmp_path,
        [_row("120007", accuracy={"exact": 12, "total": 12, "passed": True})],
    )[0]
    assert cycle["accuracy"] == {"exact": 12, "total": 12, "passed": True}


# --------------------------------------------------------------------------- #
# make_dashboard: a truthy non-dict row-level ``candidate``/``baseline``
# --------------------------------------------------------------------------- #

#: row field -> the two cycle keys it feeds (short sha, full sha)
_SIDE_KEYS = {
    "candidate": ("sha", "sha_full"),
    "baseline": ("base_sha", "base_sha_full"),
}


@pytest.mark.parametrize("field", ["candidate", "baseline"])
@pytest.mark.parametrize("bad", ["none", 3, [1], True])
def test_a_truthy_non_dict_row_side_carries_no_sha(tmp_path, field, bad):
    """``(entry.get(field) or {}).get("sha")`` covers absent/null/{} only.

    ``"candidate": "none"`` (a hand-written placeholder) or ``"baseline": 3``
    reaches ``.get`` and raises ``AttributeError`` out of the same loader, so a
    single hand-edited row takes the whole board down.  No sha is the honest
    reading: the row names no commit on that side, and the display already has a
    placeholder (``—``) for exactly that.
    """
    cycle = _cycles_in(tmp_path, [_row("120008", **{field: bad})])[0]
    short_key, full_key = _SIDE_KEYS[field]

    assert cycle[short_key] == "—", f"{field}={bad!r} produced a sha: {cycle[short_key]!r}"
    assert cycle[full_key] == "", f"{field}={bad!r} produced a full sha: {cycle[full_key]!r}"


def test_dict_row_sides_still_carry_their_sha(tmp_path):
    """The real shape must be untouched -- the guard is a type test, not a drop."""
    cycle = _cycles_in(
        tmp_path,
        [_row("120009",
              candidate={"sha": "b5cb80b1deadbeef"},
              baseline={"sha": "bc0da9d8cafebabe"})],
    )[0]
    assert (cycle["sha"], cycle["sha_full"]) == ("b5cb80b1", "b5cb80b1deadbeef")
    assert (cycle["base_sha"], cycle["base_sha_full"]) == ("bc0da9d8", "bc0da9d8cafebabe")


# --------------------------------------------------------------------------- #
# make_dashboard: the same rule one level down, per case side
# --------------------------------------------------------------------------- #

#: the healthy decode_b1 block both sides of the next two tests lean on
_MEASURED = {"baseline": {"primary_tok_s": 80.0}, "candidate": {"primary_tok_s": 84.0}}


@pytest.mark.parametrize("side", ["baseline", "candidate"])
@pytest.mark.parametrize("bad", ["skipped", 3, [1.0], True])
def test_a_non_dict_case_side_carries_no_measurement(tmp_path, side, bad):
    """A case side that is not a mapping carries no measurement -- and no more.

    ``{"decode_b1": {"baseline": "skipped"}}`` is the shape a human writes when
    a case did not run; ``base = block.get("baseline") or {}`` lets it through to
    ``base.get("primary_tok_s")``.  The other side must still be read: a shape
    error on one arm may not erase the measurement on the other.
    """
    other = "candidate" if side == "baseline" else "baseline"
    metrics = {"decode_b1": {side: bad, other: _MEASURED[other]}}
    cycle = _cycles_in(tmp_path, [_row("120010", metrics=metrics)])[0]
    case = next(c for c in cycle["cases"].values() if c["case"] == "decode_b1")

    assert case[side] is None, f"{side}={bad!r} was read as a measurement: {case[side]!r}"
    assert case[other] == pytest.approx(_MEASURED[other]["primary_tok_s"]), (
        f"the healthy {other} side was lost along with the bad {side} shape: {case!r}"
    )
    assert case["cv"] is None


@pytest.mark.parametrize("side", ["baseline", "candidate"])
@pytest.mark.parametrize("safe", [[], {}, 0, None])
def test_a_falsy_case_side_stays_safe(tmp_path, side, safe):
    """The shapes ``or {}`` already covered must keep working (no regression)."""
    other = "candidate" if side == "baseline" else "baseline"
    metrics = {"decode_b1": {side: safe, other: _MEASURED[other]}}
    cycle = _cycles_in(tmp_path, [_row("120011", metrics=metrics)])[0]
    case = next(c for c in cycle["cases"].values() if c["case"] == "decode_b1")
    assert case[side] is None
    assert case[other] == pytest.approx(_MEASURED[other]["primary_tok_s"])


# --------------------------------------------------------------------------- #
# gate_registry: a truthy non-dict ``gates`` records no G4 verdict
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("bad", ["x", ["G4_reproducibility"], 1, True])
def test_a_truthy_non_dict_gates_reads_as_unrecorded(tmp_path, bad):
    """``(entry.get("gates") or {}).get("G4_reproducibility")`` is the registry's
    only read of the field, and ``or {}`` covers absent/null/{} only.

    A non-empty list, a string or a number reaches ``.get`` and raises
    ``AttributeError`` out of ``build_registry``, so neither published artifact
    (``gate_registry.json`` / ``GATE_REGISTRY.md``) is ever written.  The entry
    must still get a row -- with no recorded verdict -- because a registry that
    drops an entry is the failure mode the whole module exists to prevent.
    """
    ledger = tmp_path / "ledger"
    ledger.mkdir()
    (ledger / "120012.json").write_text(json.dumps(_row("120012", gates=bad)), encoding="utf-8")

    registry = gate_registry.build_registry(ledger, tmp_path / "gates")

    rows = registry["entries"]
    assert [r["run_id"] for r in rows] == ["120012"], (
        f"the row with gates={bad!r} vanished from the registry"
    )
    assert rows[0]["recorded_g4"] is None, f"gates={bad!r} was read as a verdict"
    assert registry["summary"]["entries"] == 1
    assert "120012" in gate_registry.render_markdown(registry)


@pytest.mark.parametrize("safe", [[], {}, None, 0, False])
def test_a_falsy_gates_stays_safe(tmp_path, safe):
    """``[]``/``{}``/``None`` are already handled by ``or {}`` (no regression)."""
    ledger = tmp_path / "ledger"
    ledger.mkdir()
    (ledger / "120013.json").write_text(json.dumps(_row("120013", gates=safe)), encoding="utf-8")
    registry = gate_registry.build_registry(ledger, tmp_path / "gates")
    assert [r["run_id"] for r in registry["entries"]] == ["120013"]
    assert registry["entries"][0]["recorded_g4"] is None


def test_a_dict_gates_still_records_its_verdict(tmp_path):
    """The real shape must be untouched -- the guard is a type test, not a drop."""
    ledger = tmp_path / "ledger"
    ledger.mkdir()
    (ledger / "120014.json").write_text(
        json.dumps(_row("120014", gates={"G4_reproducibility": True})), encoding="utf-8"
    )
    registry = gate_registry.build_registry(ledger, tmp_path / "gates")
    assert registry["entries"][0]["recorded_g4"] is True


# --------------------------------------------------------------------------- #
# make_dashboard: a non-dict ``gates`` must at least reach the cycle as a mapping
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("bad", [[], "x", ["G4_reproducibility"], 1])
def test_a_non_dict_gates_is_carried_as_a_mapping_on_the_cycle(tmp_path, bad):
    """Not a crash today: ``accepted_cycle`` type-tests the field itself.

    ``load_cycles`` still carried the *raw* value into the cycle record -- the
    shape ``make_live_cycles``, ``check_release_state`` and ``prelease_publish``
    all consume -- so a str/list sat where every reader expects a mapping and
    only the readers that happened to repeat the ``isinstance`` test survived.
    The record must carry a mapping, the way it already does for ``config`` and
    ``provenance``.
    """
    cycle = _cycles_in(tmp_path, [_row("120015", gates=bad)])[0]
    assert isinstance(cycle["gates"], dict), (
        f"gates={bad!r} was carried to the board as {type(cycle['gates']).__name__}"
    )
    assert cycle["accepted"] is False


# --------------------------------------------------------------------------- #
# make_trend: the same ``accuracy`` field, read a second time
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("bad", ["12/12", [12], 1, True])
def test_trend_survives_a_truthy_non_dict_accuracy(tmp_path, monkeypatch, bad):
    """``make_trend.py:209`` reads ``accuracy`` a second time, after ``load()``.

    Guarding only ``load_cycles`` moves the crash instead of ending it: the row
    renders its figures and then ``acc.get('exact')`` raises at ``:210``, so the
    trend report is lost *and* the board dies on the same row.  Both readers need
    the same type test, which is why this rule is pinned in one file rather than
    one file per module.
    """
    report = _render_trend(tmp_path, monkeypatch, [_row("120016", accuracy=bad)])

    assert "120016" in report, "the row vanished from the trend report"
    row = next(line for line in report.splitlines() if "120016" in line)
    cells = [cell.strip() for cell in row.strip("|").split("|")]
    assert cells[8] == "None/None", (
        f"expected the absent-verdict cell, got {cells[8]!r} in {row!r}"
    )

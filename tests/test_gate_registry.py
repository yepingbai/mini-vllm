"""Pin the derived G4 registry to the immutable ledger.

``benchmarks/ledger`` is append-only, so 23 historical entries keep
``G4_reproducibility: true`` although they carry no gate evidence at all
(``metrics`` is ``null`` or ``{}``).  ``scripts/gate_registry.py`` re-derives
every entry with the current structural rule and publishes the difference as
``benchmarks/results/GATE_REGISTRY.md`` + ``gate_registry.json``.

What is pinned here:

* the artifact is byte-for-byte reproducible and the committed copy is not
  stale (regenerate into ``tmp_path`` and compare);
* the 23 moved entries are exactly the frozen historical exemption set, and
  every one of them is a pre-``131730`` six-digit run id;
* no entry with ``metrics`` moves, and no clean measurement becomes ``false``;
* the invariant bites: a fabricated *future* entry that records
  ``G4_reproducibility: true`` with empty metrics is reported as a violation,
  while the historical 23 stay exempt;
* generating the artifact never touches the ledger.

No model, no server, no git; the whole file runs in well under a second.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import gate_registry as reg  # noqa: E402
from scripts import record_ledger  # noqa: E402

LEDGER = ROOT / "benchmarks" / "ledger"
GATES = ROOT / "benchmarks" / "results" / "gates"
COMMITTED_JSON = ROOT / "benchmarks" / "results" / "gate_registry.json"
COMMITTED_MD = ROOT / "benchmarks" / "results" / "GATE_REGISTRY.md"
DOCS = ROOT / "docs" / "CLOSED_DOORS.md"

#: The exact 23 run ids that recorded a green square without evidence.  Frozen
#: here on purpose: this tuple is the audit contract, not a convenience.
HISTORICAL_VOID_GREENS = (
    "052008", "060012", "061009", "065006", "070004", "071008", "072008",
    "073004", "083006", "084008", "090005", "091006", "093004", "100041",
    "101004", "102001", "103009", "110009", "113036", "114011", "115006",
    "125347", "130009",
)

#: Cycles that really did measure an unstable verdict (``structural_g4 is False``
#: with ``metrics == "measured"``).  Append-only: a new member must be a gate
#: that ran and failed the consistency rule, never a guessed failure -- 113627
#: is the 9th same-sha A/A null and its rounds 3-4 fell together (0.963/0.967)
#: as the box loaded up inside the window.  122003 is the low-load null: it ran
#: alone on a quiet box and still moved 1.0394/0.9668 between rounds, which is
#: why the contention hypothesis was retired rather than re-tested.  210135 is
#: the first member whose perf_index CLEARED the bar (1.03113) and was still
#: refused: prefill_512 CV 8.42%/8.17% and ttft CV 8.09%/7.38% breached the
#: 0.08 ceiling on both sides and the rounds ran 1.0076/0.9718/1.0693/0.9921,
#: so the draw certified nothing.  The member predicate is unchanged -- a gate
#: that ran and failed the consistency rule -- and this row is the clearest
#: illustration of why the rule exists.  212458 is the steady-state case: a
#: bit-exact, red-first-proven allocation removal whose targeted case
#: (prefill_512) came back flat at ratio 0.9976, with three CV guards at
#: 8.12-8.73% and rounds 0.992/1.025/0.946/0.968.  The list growing by one a
#: cycle is itself the measurement history: at 8 samples per side this harness
#: cannot resolve the size of change the remaining levers produce.  215701 is
#: the second member whose perf_index cleared the bar and was still refused for
#: a reason other than the index alone: 1.06094 with the targeted case
#: (prefill_512) moving 1.2005, refused on decode_b8 0.9764 against its 0.98
#: floor -- a floor breach the four round ratios 0.9637/0.9586/0.9596/0.9809
#: agree on, unlike 210135's CV-only refusal -- plus a baseline ttft CV of
#: 8.3%.  It is a member because the consistency rule is what the member
#: predicate measures, and G4 is false for any run the harness cannot certify.
MEASURED_UNSTABLE = (
    "010008", "015004", "021011", "023005", "113627", "122003", "210135",
    "212458", "215701", "001005", "002004",
    "004224",
    "010202",
    "011837",
    "013045",
    "014232",
    "015313",
    "021313",
    "022341",
    "023149",
    "030001",
    "031012",
    "035008",
    "053002",
    # 061001: perf_index 1.0016 with the targeted case (decode_b1) at a 1.016
    # median over rounds 1.059/1.020/1.017/1.012 -- a real, if small, b1 move
    # the 1.03 bar cannot see -- plus a *baseline-arm* decode_b1 ttft_cv=0.090
    # veto, the same self-inflicted refusal 053002 recorded.
    "061001",
    # 111224: the same-sha A/A that cleared the bar with no code change.
    # perf_index 1.0316 with a 1.0205 round median cleared both the bar and the
    # consistency rule on a tree with *no code change*; the sole veto was
    # decode_b1.baseline
    # ttft_cv=0.090. It is a member because the harness refused it and G4 is
    # false for any run the harness cannot certify -- and because it is the
    # clearest recorded case that the 1.03 bar sits inside the null band.
    "111224",
    # 122008: the tenth same-code A/A, spent deliberately instead of a doomed
    # candidate. perf_index 0.99534 (rounds 1.0079/1.0097/0.9961/0.9955) with
    # 12/12 exact accuracy; refused on perf_index < 1.03 and a *baseline-arm*
    # decode_b1 ttft_cv=0.081 -- the same self-inflicted refusal 061001/111224
    # recorded, and the draw that made the CV census 5-of-12.
    "122008",
    # 123009: the eleventh same-code A/A and it produced the *worst* CV yet --
    # decode_b1 candidate tok_s cv 0.105 with baseline 0.086 on the same sha,
    # which is impossible except as 8-sample noise. perf_index 1.00432, acc
    # 12/12. (Earlier text called this "the quietest host in the archive, start
    # loadavg 1.30"; that loadavg came from the gate's own end-of-run reading,
    # not from provenance.env_start -- see docs/ANALYSIS_LOAD_PROVENANCE. The
    # point stands differently: there is no quiet/busy axis at all.)
    "123009",
    # 125002: the twelfth same-code A/A, refused by baseline-arm
    # decode_b1.ttft_cv=0.092 (perf_index 1.0124, acc 12/12). It is the draw
    # that made the CV census 7-of-14 = 50% -- see docs/ANALYSIS_CV_FALSE_REJECT.
    "125002",
    # 191509: the round that closed as a rejected perf claim with a *measured*
    # reason -- decode_b8.baseline.ttft_cv=0.107 and
    # decode_b8.candidate.ttft_cv=0.090 (both over the 0.08 guard) plus a
    # decode_b1 regression at 0.940.  G4 is false because the harness could not
    # certify the measurement, which is exactly what this list means.  It was
    # omitted when 191509 published: its second full-suite pass ran *before*
    # `prelease_publish.py` rebuilt gate_registry.json, so the row entered the
    # registry after the only suite that could have caught the stale literal.
    # 203837's suite is what surfaced it (1 failed, 4945 passed).
    "191509",
    # 225740: a correctness-only round whose bool prompt-token guard is a real
    # fix with accuracy 12/12, but the perf claim resolved nothing --
    # perf_index 0.9952 (b8 82.7785->81.8926) sits inside the A/A null band and
    # three ttft CV guards fired on a rising load (b8 baseline 0.089, b1
    # baseline 0.083, b1 candidate 0.082, all over 0.08), with rounds
    # 1.000/1.031/0.981/0.971 not consistent.  G4 is false for a *measured*
    # reason, which is what this list means.  Same publish-ordering bug as
    # 191509 above: `prelease_publish.py` rebuilds gate_registry.json after the
    # suite has already run, so a cycle that lands a G4=false row reds the next
    # cycle's suite.  cycle 000158's second full-suite pass surfaced it.
    "225740",
    # 105932: the *second* draw of 225740's exact change.  TL approved a lane
    # that reproduces `mini_vllm/engine/sequence.py`'s bool prompt-token guard
    # byte-for-byte (only the comment wording differs), so this row is a
    # re-filing the archive should have refused at proposal time -- the first
    # recorded case of a rejected correctness lane being re-proposed instead of
    # being read out of MEASURED_UNSTABLE itself.  It resolved nothing, as the
    # archive predicts: perf_index 1.00683 (rounds 1.031/1.009/0.999/0.998,
    # median 1.004) against 225740's 0.9952 for the same bytes -- a 1.2% spread
    # between two draws of an identical tree-level change, which is the noise
    # floor this list is a history of.  Refused on perf_index < 1.03 and
    # decode_b1.candidate.ttft_cv=0.087.  G4 is false for a measured reason.
    "105932",
)


@pytest.fixture(scope="module")
def registry() -> dict:
    return reg.build_registry()


def _is_six_digit(run_id: str) -> bool:
    return len(run_id) == 6 and run_id.isdigit()


def _ledger_fingerprint(ledger_dir: Path = LEDGER) -> str:
    sha = hashlib.sha256()
    for path in sorted(ledger_dir.glob("*.json")):
        sha.update(path.name.encode())
        sha.update(path.read_bytes())
    return sha.hexdigest()


# --------------------------------------------------------------------------- #
# The artifact exists, is current, and is reproducible
# --------------------------------------------------------------------------- #


def test_generated_artifacts_are_committed():
    assert COMMITTED_JSON.is_file(), "run: python scripts/gate_registry.py"
    assert COMMITTED_MD.is_file(), "run: python scripts/gate_registry.py"


def test_regeneration_matches_committed_bytes(tmp_path: Path):
    reg.write_registry(
        out_json=tmp_path / "gate_registry.json",
        out_md=tmp_path / "GATE_REGISTRY.md",
    )
    assert (tmp_path / "gate_registry.json").read_bytes() == COMMITTED_JSON.read_bytes()
    assert (tmp_path / "GATE_REGISTRY.md").read_bytes() == COMMITTED_MD.read_bytes()


def test_build_is_deterministic(tmp_path: Path):
    """Two builds must agree byte-for-byte: no clock, no set ordering, no git."""
    first, second = tmp_path / "a", tmp_path / "b"
    for out in (first, second):
        reg.write_registry(out_json=out / "g.json", out_md=out / "g.md")
    assert (first / "g.json").read_bytes() == (second / "g.json").read_bytes()
    assert (first / "g.md").read_bytes() == (second / "g.md").read_bytes()


def test_generation_does_not_touch_the_ledger(tmp_path: Path):
    before = _ledger_fingerprint()
    reg.write_registry(out_json=tmp_path / "g.json", out_md=tmp_path / "g.md")
    assert _ledger_fingerprint() == before


def test_check_mode_passes_on_the_committed_artifact(capsys):
    assert reg.main(["--check"]) == 0
    assert "up to date" in capsys.readouterr().out


# --------------------------------------------------------------------------- #
# The authoritative table: 23 moves, all historical, none measured
# --------------------------------------------------------------------------- #


def test_the_void_greens_are_exactly_the_frozen_historical_list(registry):
    derived = {
        row["run_id"]
        for row in registry["entries"]
        if row["recorded_g4"] is True and row["metrics"] != "measured"
    }
    assert derived == set(HISTORICAL_VOID_GREENS)
    assert len(HISTORICAL_VOID_GREENS) == 23
    assert registry["summary"]["recorded_true_unmeasured"] == 23


def test_every_void_green_is_a_pre_boundary_six_digit_run(registry):
    """`recorded after 131730` is expressed as a six-digit id strictly greater
    than the boundary; every exempt id must be strictly smaller."""
    assert reg.BOUNDARY_RUN_ID == "131730"
    for run_id in HISTORICAL_VOID_GREENS:
        assert _is_six_digit(run_id), run_id
        assert run_id < reg.BOUNDARY_RUN_ID, run_id
    assert max(HISTORICAL_VOID_GREENS) == "130009"


def test_no_measured_entry_moves(registry):
    measured = [row for row in registry["entries"] if row["metrics"] == "measured"]
    # Derived, never pinned: the ledger is append-only, so every legitimate
    # measured cycle moves this count.  ``== 29`` (172002 added the first
    # accepted gate since v007) therefore went red on the 152nd row at
    # 81e6fc6 and stayed red -- a tripwire that fires on correct work is a
    # tripwire everyone learns to ignore.  The count is still bounded from
    # below, which is the property the literal was protecting: rows may only
    # be added, never deleted.
    assert len(measured) == registry["summary"]["measured_entries"]
    assert registry["summary"]["measured_entries"] >= 29
    assert [row["run_id"] for row in measured if row["recorded_g4"] != row["structural_g4"]] == []
    assert registry["summary"]["measured_entries_that_move"] == 0
    assert registry["summary"]["true_to_false"] == 0


def test_recorded_false_entries_are_real_measured_failures(registry):
    """G4=false must stay something that was measured, never a guessed failure."""
    unstable = [row["run_id"] for row in registry["entries"] if row["structural_g4"] is False]
    assert unstable == list(MEASURED_UNSTABLE)
    for row in registry["entries"]:
        if row["structural_g4"] is False:
            assert row["metrics"] == "measured"
            assert row["recorded_g4"] is False


def test_status_taxonomy_is_exhaustive_and_consistent(registry):
    for row in registry["entries"]:
        recorded, structural, metrics = row["recorded_g4"], row["structural_g4"], row["metrics"]
        expected = (
            row["status"]
            if row["status"] == "contradiction"
            else reg._status(recorded, structural, metrics)
        )
        assert row["status"] == expected
        assert row["status"] in reg.STATUS_LABELS
        # A green square is quotable only when it was measured.
        if row["status"] == "measured_clean":
            assert recorded is True and structural is True and metrics == "measured"
    # Every measured row is either clean or unstable: derived from the table
    # itself, so a row that silently changes status (e.g. a clean square that
    # becomes a `contradiction`) still breaks the sum instead of the constant.
    assert (
        registry["summary"]["gates_assessed_clean"]
        + registry["summary"]["measured_unstable"]
        == registry["summary"]["measured_entries"]
    )
    assert (
        registry["summary"]["gates_assessed_clean"]
        + registry["summary"]["measured_unstable"]
        + registry["summary"]["recorded_true_unmeasured"]
        + registry["summary"]["not_assessed"]
        == registry["summary"]["entries"]
    )


def test_every_ledger_entry_is_in_the_table(registry):
    on_disk = sorted(path.stem for path in LEDGER.glob("*.json"))
    assert sorted(row["run_id"] for row in registry["entries"]) == on_disk


# --------------------------------------------------------------------------- #
# The invariant: this must fail for any *future* fabricated green
# --------------------------------------------------------------------------- #


def test_invariant_holds_today(registry):
    assert registry["invariant"]["violations"] == []
    assert set(registry["invariant"]["exempt_run_ids"]) == set(HISTORICAL_VOID_GREENS)


def test_no_entry_after_the_boundary_records_true_without_metrics(registry):
    """The pinned rule, stated over the real archive.

    Exemption is an explicit frozen set, not an id comparison, so a future entry
    cannot inherit it by accident; the six-digit check is a second lock.
    """
    for row in registry["entries"]:
        if row["run_id"] in HISTORICAL_VOID_GREENS:
            continue
        if not (row["recorded_g4"] is True and row["metrics"] != "measured"):
            continue
        pytest.fail(
            f"{row['run_id']} recorded G4_reproducibility=true with metrics="
            f"{row['metrics']}: unmeasured green squares are not allowed after "
            f"{reg.BOUNDARY_RUN_ID}"
        )


def test_a_new_fabricated_green_is_reported_as_a_violation(tmp_path: Path):
    """Prove the detector bites without editing the real ledger."""
    ledger = tmp_path / "ledger"
    shutil.copytree(LEDGER, ledger)
    fabricated = {
        "schema_version": 1,
        "run_id": "235959",
        "created_at": "2026-12-01T00:00:00+0800",
        "decision": "rejected",
        "metrics": {},
        "failure_reasons": ["no approved perf variable"],
        "gates": {"G2_accuracy": None, "G3_performance": False, "G4_reproducibility": True},
    }
    (ledger / "235959.json").write_text(json.dumps(fabricated, indent=2) + "\n")

    caught = reg.build_registry(ledger_dir=ledger, gates_dir=tmp_path / "gates")
    assert "235959" in caught["invariant"]["violations"]
    row = next(r for r in caught["entries"] if r["run_id"] == "235959")
    assert row["status"] == "recorded_true_unmeasured"
    assert row["exempt"] is False

    # ...and --check refuses to certify such an archive.
    out = tmp_path / "out"
    reg.write_registry(ledger_dir=ledger, gates_dir=tmp_path / "gates",
                       out_json=out / "g.json", out_md=out / "g.md")
    assert reg.main([
        "--ledger-dir", str(ledger),
        "--gates-dir", str(tmp_path / "gates"),
        "--out-json", str(out / "g.json"),
        "--out-md", str(out / "g.md"),
        "--check",
    ]) == 1


def test_stale_artifact_is_rejected(tmp_path: Path):
    stale = tmp_path / "g.md"
    stale.write_text("# hand edited\n")
    assert reg.main([
        "--out-json", str(tmp_path / "g.json"),
        "--out-md", str(stale),
        "--check",
    ]) == 1


# --------------------------------------------------------------------------- #
# House style: the void register points at this artifact
# --------------------------------------------------------------------------- #


def test_closed_doors_void_register_points_at_the_registry():
    text = DOCS.read_text()
    assert "GATE_REGISTRY" in text
    assert "G4-E1" in text


def test_the_structural_rule_is_reused_not_reimplemented():
    """The registry must call the shipped rule, not a copy that can drift."""
    assert reg.reproducibility is record_ledger.reproducibility


def test_integer_one_is_not_a_true_verdict():
    """A non-boolean G4 verdict must not borrow the green it looks like.

    ``1 == True`` in Python, so a value comparison in ``_status`` published an
    integer ``1`` as ``measured_clean`` while the same file's violation reader
    (``is True``) refused to count it.  The row and the summary disagreed about
    the same entry: the registry must read the type, not the value.
    """
    # (a) the integer is refused, and lands on the honest non-boolean verdict
    assert reg._status(1, True, "measured") != "measured_clean"
    assert reg._status(1, True, "measured") == "contradiction"
    assert reg._status(0, False, "measured") == "contradiction"
    # (b) real booleans are untouched
    assert reg._status(True, True, "measured") == "measured_clean"
    assert reg._status(False, False, "measured") == "measured_unstable"
    assert reg._status(None, None, "null") == "not_assessed"


# --- the evidence column must only vouch for what it can still read -------- #

def _gate(tmp_path: Path, comparison: str | None = None, no_gate: str | None = None) -> Path:
    gate = tmp_path / "123456"
    gate.mkdir()
    if comparison is not None:
        (gate / "comparison.json").write_text(comparison)
    if no_gate is not None:
        (gate / "no_gate.json").write_text(no_gate)
    return gate


def test_a_readable_artifact_is_listed_plainly(tmp_path: Path):
    gate = _gate(tmp_path, comparison='{"run_id": "123456"}')
    assert reg._evidence(gate) == "comparison.json"


def test_a_truncated_artifact_is_marked_not_vouched_for(tmp_path: Path):
    """A half-written comparison.json used to be printed as archived evidence."""
    gate = _gate(tmp_path, comparison='{"run_id": "123456"', no_gate='{"kind": "no_gate"}')
    assert reg._evidence(gate) == "comparison.json (unreadable)+no_gate.json"


def test_an_empty_object_is_not_evidence(tmp_path: Path):
    """``echo {} > comparison.json`` parses and carries nothing."""
    gate = _gate(tmp_path, comparison="{}", no_gate="[]")
    assert reg._evidence(gate) == "comparison.json (unreadable)+no_gate.json (unreadable)"


def test_a_missing_record_is_still_only_a_dash(tmp_path: Path):
    gate = tmp_path / "123456"
    gate.mkdir()
    assert reg._evidence(gate) == "—"

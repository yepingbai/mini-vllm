"""Pins who declares the artifacts publication itself regenerates.

A317 exempts publish-rendered projections from what a round's ``changed_files``
must cover, but it reads that exemption from the *record*'s own
``regenerated_artifacts_by_publish`` (``scripts/check_evidence.py:19963``), not
from the paths the scan can identify as projections.  So a record that never
states the field is judged against files its cycle could not have declared:
``085005`` declared 16 paths and was told 9 were missing, and all nine were
projections the publisher had just rendered from the ledger.

The publisher is the only writer that knows what it rewrote, so it states it.
These tests pin the three properties that make the field trustworthy:

* only projections are stamped -- the round's own gate artifacts, the ledger row
  and the runbook stay the operator's job;
* the list is what is dirty *now*, so a second publish of the same tree stamps
  the same list and reports no change;
* an unreadable or absent record is reported, never raised -- publish must not
  fail over an advisory field.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import prelease_publish as pp  # noqa: E402


def write_record(gates_dir: Path, run_id: str, name: str = "no_gate.json", **fields) -> Path:
    """Write a minimal gate record, so the stamp has a file to edit."""
    directory = gates_dir / run_id
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_text(json.dumps({"run_id": run_id, **fields}, indent=2) + "\n", encoding="utf-8")
    return path


DIRTY = "\n".join(
    [
        " M benchmarks/results/GATE_REGISTRY.md",
        " M benchmarks/results/dashboard/index.html",
        "A  benchmarks/results/dashboard/live.html",
        " M benchmarks/results/PERF_TREND.md",
        " M benchmarks/ledger/093047.json",
        " M docs/CYCLE_RUNBOOK.md",
        "?? benchmarks/results/gates/093047/no_gate.json",
        "",
    ]
)


def test_is_projection_accepts_rendered_paths_and_rejects_authored_ones():
    assert pp.is_projection("benchmarks/results/GATE_REGISTRY.md")
    assert pp.is_projection("benchmarks/results/gate_registry.json")
    assert pp.is_projection("benchmarks/results/PERF_TREND.md")
    assert pp.is_projection("benchmarks/results/versions/v012/manifest.json")
    for authored in (
        "benchmarks/ledger/093047.json",
        "docs/CYCLE_RUNBOOK.md",
        "benchmarks/results/gates/093047/no_gate.json",
        "benchmarks/results/gates/093047/proposals_decision.json",
        "scripts/prelease_publish.py",
    ):
        assert not pp.is_projection(authored), authored


def test_dirty_paths_reads_both_sides_of_a_rename():
    assert pp._dirty_paths("R  old.html -> new.html\n") == ["old.html", "new.html"]
    assert pp._dirty_paths(' M "docs/a b.md"\n') == ["docs/a b.md"]
    assert pp._dirty_paths("") == []
    # A porcelain line is "XY path"; only a space in the second column is legal
    # for these, and a short line must not be sliced into nonsense.
    assert pp._dirty_paths("garbage\n") == []


def test_dirty_paths_keeps_a_first_line_whose_leading_space_was_stripped():
    """`git()` strips its stdout, so the first porcelain line loses one space."""
    stripped = "M benchmarks/results/GATE_REGISTRY.md\n M benchmarks/results/PERF_TREND.md\n"
    assert pp._dirty_paths(stripped) == [
        "benchmarks/results/GATE_REGISTRY.md",
        "benchmarks/results/PERF_TREND.md",
    ]
    # A genuinely staged entry ("M  path", worktree clean) must not be mangled
    # by the same repair: its third character is the separator, not the path.
    assert pp._dirty_paths("M  docs/CYCLE_RUNBOOK.md\n") == ["docs/CYCLE_RUNBOOK.md"]


def test_stamp_records_only_the_projections_that_are_dirty(tmp_path):
    gates = tmp_path / "gates"
    path = write_record(gates, "093047")

    paths, why = pp.stamp_regenerated_artifacts("093047", gates_dir=gates, porcelain=DIRTY)

    assert why is None
    assert paths == [
        "benchmarks/results/GATE_REGISTRY.md",
        "benchmarks/results/PERF_TREND.md",
        "benchmarks/results/dashboard/index.html",
        "benchmarks/results/dashboard/live.html",
    ]
    record = json.loads(path.read_text(encoding="utf-8"))
    assert record["regenerated_artifacts_by_publish"] == paths
    # Everything the operator authored is untouched and still declared nowhere
    # but ``changed_files`` -- the field is an exemption list, not a catch-all.
    assert record["run_id"] == "093047"


def test_stamp_is_idempotent_and_prefers_the_no_gate_record(tmp_path):
    gates = tmp_path / "gates"
    no_gate = write_record(gates, "093047")
    gate = write_record(gates, "093047", name="gate.json")

    first, why = pp.stamp_regenerated_artifacts("093047", gates_dir=gates, porcelain=DIRTY)
    assert (first, why) == (first, None)
    again, why = pp.stamp_regenerated_artifacts("093047", gates_dir=gates, porcelain=DIRTY)
    assert (again, why) == ([], None)
    assert json.loads(no_gate.read_text(encoding="utf-8"))["regenerated_artifacts_by_publish"]
    # The round that has both files is a gated round; A317 reads whichever
    # record it is given, and stamping the unused one would exempt nothing.
    assert "regenerated_artifacts_by_publish" not in json.loads(gate.read_text(encoding="utf-8"))


def test_stamp_writes_nothing_when_no_projection_is_dirty(tmp_path):
    gates = tmp_path / "gates"
    path = write_record(gates, "093047")
    before = path.read_text(encoding="utf-8")

    paths, why = pp.stamp_regenerated_artifacts("093047", gates_dir=gates, porcelain=" M docs/CYCLE_RUNBOOK.md\n")

    assert (paths, why) == ([], None)
    assert path.read_text(encoding="utf-8") == before


def test_stamp_reports_a_missing_or_unreadable_record_instead_of_raising(tmp_path):
    gates = tmp_path / "gates"
    paths, why = pp.stamp_regenerated_artifacts("093047", gates_dir=gates, porcelain=DIRTY)
    assert paths == []
    assert why and "no gate record" in why

    broken = write_record(gates, "093047")
    broken.write_text("{not json", encoding="utf-8")
    paths, why = pp.stamp_regenerated_artifacts("093047", gates_dir=gates, porcelain=DIRTY)
    assert paths == []
    assert why and "cannot be read" in why

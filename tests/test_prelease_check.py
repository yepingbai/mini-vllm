"""Pins the contract of ``scripts/prelease_publish.py --check``.

``--check`` is documented as "verify only, write nothing" (module docstring and
``--help``).  It used to render ``make_dashboard.py`` straight into
``benchmarks/results/dashboard`` and always return 0, so a clean tree turned
dirty on ``--check`` and a stale dashboard was never reported.  These tests pin
the three properties that make the flag honest:

* no write into the working tree;
* exit 0 when the committed artifacts match a fresh render;
* exit 1 and a ``stale: <path>`` line when they do not.

The fresh render is produced from the *ledger*, so a drifted ledger shows up as
a stale dashboard.  The provenance header (branch, short sha, subject) and the
``generated_at`` stamp legitimately differ between the commit that recorded the
dashboard and whatever is checked out later -- including a bench branch -- and
must not be mistaken for staleness.

The gate registry is the second derived artifact (``gate_registry.json`` +
``GATE_REGISTRY.md``).  It is a pure function of the ledger and the archived gate
directories -- no clock, no git -- so it is compared byte for byte, with no
masking, and publication owns rewriting it: every recorded cycle invalidates it.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import prelease_publish as pp  # noqa: E402


@pytest.fixture()
def dashboard_copy(tmp_path, monkeypatch):
    """Point the checker at a throwaway copy of the committed dashboard."""
    for name in (*pp.DASHBOARD_FILES, *pp.LIVE_FILES):
        source = pp.DASHBOARD / name
        if not source.exists():  # pragma: no cover - artifacts are committed
            pytest.skip(f"benchmarks/results/dashboard/{name} is missing")
        (tmp_path / name).write_text(source.read_text())
    monkeypatch.setattr(pp, "DASHBOARD", tmp_path)
    return tmp_path


@pytest.fixture()
def registry_copy(tmp_path, monkeypatch):
    """Point the registry check at a throwaway copy of the committed artifacts."""
    root = tmp_path / "results"
    root.mkdir()
    for name in pp.REGISTRY_FILES:
        source = pp.RESULTS / name
        if not source.exists():  # pragma: no cover - artifacts are committed
            pytest.skip(f"benchmarks/results/{name} is missing")
        (root / name).write_text(source.read_text())
    monkeypatch.setattr(pp, "RESULTS", root)
    return root


def test_mask_volatile_blanks_the_stamp_and_every_provenance_value():
    subject = "release: something long enough to be truncated somewhere downstream"
    text = (
        f"badge: {subject[: pp._SUBJECT_WIDTH]} | {subject} | "
        f"bench-x @ deadbeef | 2026-11-30T16:21:36+0800 | 2026-11-30T08:21:36Z"
    )
    masked = pp.mask_volatile(text, [("bench-x", "deadbeef", subject)])

    assert "2026-11-30T16:21:36+0800" not in masked
    assert "2026-11-30T08:21:36Z" not in masked
    assert "deadbeef" not in masked
    assert "bench-x" not in masked
    assert subject not in masked
    assert "| |" not in masked  # the values were replaced, not deleted
    assert masked.count("<TIMESTAMP>") == 2

def test_mask_volatile_blanks_the_html_escaped_provenance_header():
    # index.html escapes the header, so a commit subject containing a plain
    # double quote reaches the file as ``&quot;``.  Masking only the raw form
    # left such a subject in place and made --check call a fresh dashboard stale
    # (and these provenance tests fail on any branch whose subject has a quote).
    subject = 'docs(runbook): P7 超时不是"先释放锁"，锁是记账与 publish 的凭据'
    branch = "bench-dev-improved-162508-agent1"
    html = (
        '<div class="kpi-value">deadbeef</div>'
        f'<div class="kpi-note">{subject.replace(chr(34), "&quot;")}</div>'
        f'<div class="badge">{branch} @ deadbeef</div>'
    )
    masked = pp.mask_volatile(html, [(branch, "deadbeef", subject)])

    assert "&quot;" not in masked
    assert subject not in masked
    assert branch not in masked
    assert "deadbeef" not in masked


def test_mask_volatile_blanks_a_committed_subject_naming_the_branch():
    # The dashboard records the commit that was HEAD when it was published, so a
    # committed subject can itself name the branch ("release: cycle 144718
    # prerelease snapshot ...").  Replacing the current provenance's branch
    # before trying that older subject rewrote it into "<BRANCH>" and left its
    # truncated form unmatchable, so --check called a fresh dashboard stale on
    # every tree whose previous commit subject names the branch.
    old = "release: cycle 144718 prerelease snapshot (§7.275 BlockManager ledger)"
    new = "release: cycle 151356 prerelease snapshot (§7.276 request schema ledger)"
    html = (
        '<div class="kpi-value">047b0179</div>'
        f'<div class="kpi-note">{old[: pp._SUBJECT_WIDTH]}</div>'
        '<span class="badge">prerelease @ 047b0179</span>'
    )
    masked = pp.mask_volatile(
        html, [("prerelease", "56313b30", new), ("prerelease", "047b0179", old)]
    )

    assert old[: pp._SUBJECT_WIDTH] not in masked
    assert "prerelease" not in masked
    assert "047b0179" not in masked
    assert masked.count("<SUBJECT>") == 1


def test_fresh_dashboard_is_not_reported_stale(dashboard_copy):
    # The committed artifacts are exactly what the ledger's render produces, so
    # only the (masked) provenance header may differ.
    assert pp.stale_dashboard_paths([pp.git_provenance()]) == []


def test_a_drifted_dashboard_is_reported_stale(dashboard_copy):
    path = dashboard_copy / "dashboard.json"
    data = json.loads(path.read_text())
    data.setdefault("summary", {})["cumulative_speedup"] = 9.99
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False))

    stale = pp.stale_dashboard_paths([pp.git_provenance()])

    assert stale == ["benchmarks/results/dashboard/dashboard.json"]


def test_check_never_writes_into_the_working_tree(dashboard_copy):
    before = {name: (dashboard_copy / name).read_bytes() for name in pp.LIVE_FILES}

    pp.stale_dashboard_paths([pp.git_provenance()])

    after = {name: (dashboard_copy / name).read_bytes() for name in pp.LIVE_FILES}
    assert after == before
    assert sorted(p.name for p in dashboard_copy.iterdir()) == sorted(
        (*pp.DASHBOARD_FILES, *pp.LIVE_FILES)
    )


def test_cli_exits_zero_on_a_clean_tree_and_one_when_stale(dashboard_copy, registry_copy, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["prelease_publish.py", "--check"])

    assert pp.main() == 0

    path = dashboard_copy / "dashboard.json"
    data = json.loads(path.read_text())
    data["summary"]["accepted"] = -1
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False))

    assert pp.main() == 1


def test_fresh_registry_is_not_reported_stale(registry_copy):
    # No provenance and no clock in the registry: identical inputs, identical bytes.
    assert pp.stale_registry_paths() == []


def test_a_drifted_registry_is_reported_stale(registry_copy):
    path = registry_copy / "GATE_REGISTRY.md"
    path.write_text(path.read_text() + "\n")  # a single stray byte is staleness

    assert pp.stale_registry_paths() == ["benchmarks/results/GATE_REGISTRY.md"]


def test_a_missing_registry_artifact_is_reported_stale(registry_copy):
    (registry_copy / "gate_registry.json").unlink()

    assert pp.stale_registry_paths() == ["benchmarks/results/gate_registry.json (missing)"]


def test_a_missing_live_page_is_reported_stale(dashboard_copy):
    (dashboard_copy / pp.LIVE_FILE).unlink()

    assert pp.stale_live_paths([pp.git_provenance()]) == [
        f"benchmarks/results/dashboard/{pp.LIVE_FILE} (missing)"
    ]


def test_a_drifted_live_page_is_reported_stale(dashboard_copy):
    path = dashboard_copy / pp.LIVE_FILE
    path.write_text(path.read_text().replace("</body>", "<!-- drifted --></body>"))

    assert pp.stale_live_paths([pp.git_provenance()]) == [
        f"benchmarks/results/dashboard/{pp.LIVE_FILE}"
    ]


def test_a_missing_cycle_page_is_reported_stale(dashboard_copy):
    (dashboard_copy / pp.LIVE_CYCLES_FILE).unlink()

    assert pp.stale_live_paths([pp.git_provenance()]) == [
        f"benchmarks/results/dashboard/{pp.LIVE_CYCLES_FILE} (missing)"
    ]


def test_a_drifted_cycle_bundle_is_reported_stale(dashboard_copy):
    """The shell is static, so the bundle is what carries the ledger's numbers."""
    path = dashboard_copy / pp.LIVE_CYCLES_DATA_FILE
    path.write_text(path.read_text().replace('"gate":1.03', '"gate":1.5'))

    assert pp.stale_live_paths([pp.git_provenance()]) == [
        f"benchmarks/results/dashboard/{pp.LIVE_CYCLES_DATA_FILE}"
    ]


def test_a_drifted_cycle_index_is_reported_stale(dashboard_copy):
    path = dashboard_copy / pp.LEDGER_INDEX_FILE
    payload = json.loads(path.read_text())
    payload["runs"] = payload["runs"][:-1]
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n")

    assert pp.stale_live_paths([pp.git_provenance()]) == [
        f"benchmarks/results/dashboard/{pp.LEDGER_INDEX_FILE}"
    ]


def test_every_missing_live_file_is_named(dashboard_copy):
    """One round-trip should tell the operator everything that needs rebuilding."""
    for name in pp.LIVE_FILES:
        (dashboard_copy / name).unlink()

    stale = pp.stale_live_paths([pp.git_provenance()])

    assert sorted(stale) == sorted(
        f"benchmarks/results/dashboard/{name} (missing)" for name in pp.LIVE_FILES
    )
    assert len(pp.LIVE_FILES) == 4  # live.html, live-cycles.html, live-cycles-data.js, ledger-index.json


def test_stale_derived_paths_covers_the_dashboard_and_the_registry(dashboard_copy, registry_copy):
    (registry_copy / "gate_registry.json").write_text("{}\n")
    path = dashboard_copy / "dashboard.json"
    data = json.loads(path.read_text())
    data["summary"]["accepted"] = -1
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False))

    stale = pp.stale_derived_paths([pp.git_provenance()])

    assert stale == [
        "benchmarks/results/dashboard/dashboard.json",
        "benchmarks/results/gate_registry.json",
    ]


def test_registry_blocks_publish_only_for_this_runs_own_violation():
    registry = {"invariant": {"violations": ["123839", "130523"]}}

    assert pp.registry_blocks_publish("123839", registry) is True
    assert pp.registry_blocks_publish("182109", registry) is False
    # No run id (a hand publish) or no registry (--no-registry) never blocks.
    assert pp.registry_blocks_publish("", registry) is False
    assert pp.registry_blocks_publish("123839", {}) is False


def test_registry_file_count_matches_what_the_writer_emits():
    from scripts import gate_registry as gr

    assert tuple(sorted(gr.render_artifacts(gr.build_registry()))) == tuple(sorted(pp.REGISTRY_FILES))


def test_cli_exits_one_when_only_the_registry_is_stale(dashboard_copy, registry_copy, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["prelease_publish.py", "--check", "--quiet"])
    assert pp.main() == 0

    (registry_copy / "gate_registry.json").write_text("{}\n")

    assert pp.main() == 1


def test_cli_leaves_the_working_tree_clean():
    """The regression that motivated the fix: --check must not dirty the tree."""
    repo = Path(__file__).resolve().parent.parent
    if not (repo / ".git").exists():  # pragma: no cover - archive copies
        pytest.skip("not a git checkout")

    def dirty() -> str:
        return subprocess.run(
            ["git", "status", "--porcelain", "--", "benchmarks/results/dashboard"],
            cwd=repo,
            capture_output=True,
            text=True,
            check=True,
        ).stdout

    before = dirty()
    subprocess.run(
        [sys.executable, "scripts/prelease_publish.py", "--check", "--quiet"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    assert dirty() == before


# ------------------------------------------------------- append-only ledger --
def test_a_modified_tracked_ledger_row_is_a_history_violation(monkeypatch):
    """The append-only rule is a hard failure, not a console warning.

    ``--diff-filter=MDR`` keeps the check to modification/deletion/rename of
    *tracked* rows: every normal cycle adds an untracked ``ledger/<run_id>.json``
    and must not trip this.
    """
    seen = []

    def fake_git(*args, check=True):
        seen.append(args)
        return "benchmarks/ledger/120804.json\n" if "--cached" in args else ""

    monkeypatch.setattr(pp, "git", fake_git)
    assert pp.ledger_history_violations() == ["benchmarks/ledger/120804.json"]
    assert len(seen) == 2
    assert all("--diff-filter=MDR" in args for args in seen)
    assert all("benchmarks/ledger" in args for args in seen)


def test_no_violation_when_only_new_rows_were_added(monkeypatch):
    monkeypatch.setattr(pp, "git", lambda *args, check=True: "")
    assert pp.ledger_history_violations() == []


def test_cli_refuses_to_publish_over_a_rewritten_ledger_row(
    dashboard_copy, registry_copy, monkeypatch
):
    monkeypatch.setattr(sys, "argv", ["prelease_publish.py", "--check"])
    monkeypatch.setattr(
        pp, "ledger_history_violations", lambda: ["benchmarks/ledger/120804.json"]
    )
    assert pp.main() == 1


# --------------------------------------------------------------------------- #
# --run-id must name a ledger row that exists, exactly
# --------------------------------------------------------------------------- #
# The publisher used to accept any ``--run-id``: the absence of a matching row
# was printed by ``summarise`` but never raised, so ``--check`` certified the
# tree and ``--commit`` would commit artifacts for a cycle that was never
# recorded.  Every published artifact is later read back as that cycle's
# evidence, so the binding has to be fail-closed, by exact filename *and* by
# the ``run_id`` field inside the file.


def _write_row(directory: Path, name: str, row: object) -> Path:
    path = directory / name
    path.write_text(json.dumps(row, ensure_ascii=False), encoding="utf-8")
    return path


def test_unrecorded_run_refuses_an_id_with_no_ledger_file(tmp_path):
    assert pp.unrecorded_run("999999", tmp_path) == f"no ledger file at {tmp_path / '999999.json'}"


def test_unrecorded_run_accepts_an_exact_stem_with_a_matching_field(tmp_path):
    _write_row(tmp_path, "231811.json", {"run_id": "231811", "decision": "rejected"})
    assert pp.unrecorded_run("231811", tmp_path) is None


def test_unrecorded_run_is_bound_by_exact_stem_not_substring(tmp_path):
    # A neighbouring file whose name merely contains the id is another cycle.
    _write_row(tmp_path, "172002-late.json", {"run_id": "172002-late"})
    assert pp.unrecorded_run("172002", tmp_path) is not None
    assert pp.unrecorded_run("172002-late", tmp_path) is None


def test_unrecorded_run_refuses_a_file_whose_body_names_another_cycle(tmp_path):
    _write_row(tmp_path, "888536.json", {"run_id": "777536"})
    assert "records run_id '777536'" in (pp.unrecorded_run("888536", tmp_path) or "")


def test_unrecorded_run_refuses_an_unparseable_file(tmp_path):
    (tmp_path / "555536.json").write_text("{not json", encoding="utf-8")
    assert "unreadable" in (pp.unrecorded_run("555536", tmp_path) or "")


def test_unrecorded_run_refuses_a_non_object_row(tmp_path):
    _write_row(tmp_path, "444536.json", ["run_id", "444536"])
    assert "not a JSON object" in (pp.unrecorded_run("444536", tmp_path) or "")


def test_cli_refuses_an_unrecorded_run_id_before_writing(dashboard_copy, registry_copy, monkeypatch):
    before = {name: (dashboard_copy / name).read_bytes() for name in (*pp.DASHBOARD_FILES, *pp.LIVE_FILES)}
    monkeypatch.setattr(sys, "argv", ["prelease_publish.py", "--check", "--run-id", "999999"])

    assert pp.main() == 1

    after = {name: (dashboard_copy / name).read_bytes() for name in (*pp.DASHBOARD_FILES, *pp.LIVE_FILES)}
    assert after == before


def test_cli_still_accepts_a_recorded_run_id(dashboard_copy, registry_copy, monkeypatch):
    # Positive control: a real cycle must not be wedged by the new guard.
    monkeypatch.setattr(sys, "argv", ["prelease_publish.py", "--check", "--run-id", "230536"])
    assert pp.main() == 0

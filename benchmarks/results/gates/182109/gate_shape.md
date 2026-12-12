# 182109 gate shape — why no gate was run

Single variable: **who owns the derived gate registry at publication time**. No
inference code, no kernel, no scheduling policy was touched.

## The defect

`benchmarks/results/gate_registry.json` and `GATE_REGISTRY.md` are a **pure function
of the append-only ledger** (no clock, no git, no model: see
`scripts/gate_registry.py` docstring). Every cycle that records a run therefore
invalidates them.

`scripts/prelease_publish.py` — the one command the cycle prompt names for step 9 —
regenerated the version bundle (`:250-260`), `PERF_TREND.md` (`:264`) and the
dashboard (`:266-277`), but never the registry. Its docstring advertised a
`scripts/cycle_guard.py` step (`:14-15`) that the code does not invoke, and listed
five steps of which only four existed.

The result was silently reproducible in this repo: after the 180002 and 181001
publishes, `python scripts/gate_registry.py --check` exited 1 and the two files had
to be regenerated **by hand** before the cycle commit. The only automated exit-1
path in the publisher was dashboard staleness (`:331-334`), so `--check` — documented
as "verify only, write nothing" — reported a clean tree while a committed derived
artifact was wrong.

## What the change does

* `scripts/gate_registry.py`: new `render_artifacts(registry) -> dict[str, str]`
  returns both payloads from one serializer; `write_registry()` and `main()`
  (`--check` and write paths) all go through it, so writer, checker and the
  publisher can no longer disagree about formatting.
* `scripts/prelease_publish.py`:
  * new stage `2) gate registry`, between the version bundle and the trend figures:
    `--check` rebuilds in memory and writes nothing, the normal path calls
    `gate_registry.write_registry()`;
  * `stale_registry_paths()` — byte-compare against a fresh in-memory build.
    Deliberately **not** masked: unlike the dashboard there is no timestamp or
    provenance header in the registry, so every differing byte is real staleness;
  * `stale_derived_paths()` = dashboard ∪ registry, and `--check` now uses it, so a
    drifted ledger names *all* affected artifacts;
  * `registry_blocks_publish(run_id, registry)` — exit 1 only when **this** run
    appears in the invariant `violations` list. Pre-existing violations live in
    immutable ledger rows and can never be repaired, so they are printed as
    warnings rather than wedging the cycle permanently;
  * new `--no-registry` flag, mirroring `--no-trend` / `--no-dashboard`;
  * docstring step list corrected to the five steps that actually run.
* `tests/test_prelease_check.py`: +7 tests (fresh registry is clean, one stray byte
  is stale, a missing file is `(missing)`, `stale_derived_paths` covers both
  artifacts, the blocking predicate is scoped to one run id, `REGISTRY_FILES`
  matches the writer's output, and the CLI exits 1 when *only* the registry is
  stale).
* docs: `SCHEDULED_CYCLE_PROMPT.md` (step 9 + fallback chain), `CYCLE_RUNBOOK.md`
  (P7 now runs the publisher instead of `git add`-ing a hand-enumerated file list),
  `RELEASE_STANDARD.md` (G6: derived registry must not be hand-edited and `--check`
  must be green on `prerelease`).

## Gate-inertness proof (import graph, not a timing claim)

    grep -n 'gate_registry\|prelease_publish' scripts/run_gate.py benchmarks/bench_gate.py
    -> no match (exit 1)

Neither module is imported anywhere on the timed path; `scripts/run_gate.py` shells
out to `benchmarks/bench_gate.py`, which imports `mini_vllm.LLMEngine` only. The sole
remaining mention in the tree is an HTML string in `benchmarks/make_dashboard.py:637`.
`perf_index` is 1.0000 by construction, not by measurement.

## Bite

    # revert only the --check wiring
    stale = stale_derived_paths([git_provenance()])  ->  stale_dashboard_paths(...)
    pytest tests/test_prelease_check.py -q
    -> 1 failed, 12 passed   (test_cli_exits_one_when_only_the_registry_is_stale)
    restored -> 13 passed

## End-to-end proof on the live tree

    python scripts/record_ledger.py ... --run-id 182109        # ledger grows
    python scripts/prelease_publish.py --check
    -> stale: benchmarks/results/dashboard/dashboard.json
       stale: benchmarks/results/dashboard/index.html
       stale: benchmarks/results/gate_registry.json
       stale: benchmarks/results/GATE_REGISTRY.md      (exit 1)
    python scripts/prelease_publish.py --run-id 182109
    -> gate_registry: 82 entries — 2 files written
    python scripts/prelease_publish.py --check
    -> dashboard: up to date; gate_registry: 82 entries   (exit 0)

Full suite with the fix: **456 passed in 12.07 s**.

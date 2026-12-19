# Cycle 201005 — evidence integrity (no gate)

Branch `bench-dev-improved-201005-agent1` from `prerelease` @ `8f44e4b`.
Approved `docs-201005`, supplement `tool-201005`. Decision: **rejected**,
`perf_index = 1.0000` (sentinel: nothing under `mini_vllm/` changed), 8 versions stand.

## Why no gate

No file under `mini_vllm/` is modified. The diff is docs, two scripts, three tests and
one historical gate dir. A gate run would measure an unchanged engine.

## The three false statements

| site | was | is | how it was found |
| --- | --- | --- | --- |
| `scripts/gate_registry.py` main() | `out_json.write_text(payload)` — a dict, so `python scripts/gate_registry.py` exited 1 | `payload["gate_registry.json"]` | `docs-201005` ran the documented fallback chain |
| `README.md:252`, `:284` | 465 tests | 504 | suite count at `8f44e4b` |
| `gates/192001/` fields | `ratios` 1.037/1.022 (withdrawn first-order form), `perf_index_range` [1.019, 1.026], `pytest.json` 472 vs prose 468 | per-round 1.029–1.056 / 1.021–1.034, range [1.017, 1.030], both counts 468 | `tool-201005`'s validator, and this cycle's own correction |

The first one mattered most: that command is quoted by `GATE_REGISTRY.md:3`, the module
docstring, `--check`'s own stale hint, `CLOSED_DOORS.md:34` and `RELEASE_STANDARD.md:283`.
It did not just fail, it failed *after* the cycle contract told the operator to run it as
the fallback when `prelease_publish.py` is unavailable — so the documented recovery path
was dead. Fixing the one line was cheaper than re-educating six documents, and the
regenerated `gate_registry.json` / `GATE_REGISTRY.md` are **byte-identical** to the
committed ones, so nothing downstream moved.

## The validator

`scripts/check_evidence.py`: 200 lines, stdlib only, read-only. Required keys for cycles
≥ 180002; `decision` vs `passed` vs the 1.03 bar; prose `perf_index`/range vs the fields;
prose dispatch counts vs `delta`/`per_step`; `test_suite.result` and `pytest.json.summary`
vs `pytest.json.passed`; advisory prose ratios. Prints `file:line`.

| run | result |
| --- | --- |
| this tree | 0 errors, 4 warnings (three pre-202002 dirs record `pytest.passed: true` instead of a count), exit 0 |
| 43 dirs, all eras | 1 dir flagged before this cycle's fix — 192001, both findings true positives |
| mutation: restore `d10c6ce`'s "14/392" prose | exit 1, `D1-delta` + `D1-per_step` |

Its grandfather baseline ships **empty**. A baseline that starts non-empty is a baseline
that starts hiding things; the two findings it first raised are fixed in this same cycle
instead. It is wired into the cycle contract (step 9) and the runbook, so the check runs
before the commit rather than during the next audit — which is where the last three
findings all came from.

## Supplement: KV mirror budget pin (test-only, 6 tests)

Pins the mirror at its exact b8 boundary: 300 MiB and stride 160 give 8 rows of
36,700,160 B; 280 MiB is exactly 8 rows; 279 MiB is one MiB short, gives 7, and 8
sequences on 7 rows must plan no mirror at all (the code bails wholesale rather than
truncating, so a future partial mirror is a deliberate change). Mutants: budget 300→279
kills 1 test, stride 160→144 kills 5, per_token/2 kills 4, bail→partial-truncate kills 1.

Honest verdict: **zero historical preventive value**. `git log -S` shows the constant,
the formula and the bail were written once in `28873c6` and never edited. This guards a
plausible future edit; it is not evidence of a past defect and not a perf claim.

## Proposals (8) and what was not approved

| lane | outcome |
| --- | --- |
| `docs` | approved; the three edits above, each verified in a `/tmp` copy |
| `tool` | approved as supplement; validator + baseline + 8 tests |
| `mem` | approved as test-only supplement; budget pin |
| `corr` | real defect, patch written and verified (row click leaves the 产物清单 on v008), **deferred**: its own variable, and it edits a file under active work. Carries a node-vm DOM shim that fails the current page and passes the patched one |
| `perf` | lever set empty; b1 `bmm` 45.45 ms in-engine vs 45.63 ms isolated (97.4% of the read wall), so no open change reaches `b1*b8 >= 1.0926` |
| `mth` | `2.112x` is a chain of eight same-run gate ratios, not an end-to-end speed-up; wants one base↔tip A/B (~235 s) instead of `--reps` 3 |
| `gov` | reopen rule 2's normalizer is ambiguous; same-run wording drafted, verdict-preserving |
| `seed` | landed last cycle as `9c755dc`; re-verified here as unchanged |

## Friction worth recording

Mid-cycle a concurrent actor outside this cycle stashed this worktree's uncommitted
changes and checked the clone out to `main`/`882232a`, which removed `scripts/` and
`benchmarks/` from the tree for several minutes. Nothing was lost — the work was recovered
from `stash@{0}` and no commit was affected — but two lanes had to fall back to
`git archive 8f44e4b`, and the cycle ran past its time box. The lock protects the branch,
not the worktree; a cycle that holds the lock can still have its tree moved underneath it.

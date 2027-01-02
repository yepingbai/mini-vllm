# Cycle 203001 — the dashboard panel that didn't follow the click (no gate)

Branch `bench-dev-improved-203001-agent1` from `prerelease` @ `139ce54`.
Approved `corr-201005`. Decision: **rejected**, `perf_index = 1.0000` (sentinel: nothing
under `mini_vllm/` changed), 8 versions stand.

## The defect

`live.html`'s version-row handler set `S.selected`, then repainted the versions table and
the two compare panels by name:

```js
S.selected = tr.dataset.v;
renderTable(); renderCompareOptions(); renderCompare();   // 产物清单 not on the list
```

So clicking v003 left the 产物清单 panel showing v008's manifest — three lines under a
comment promising "下面的对比面板与产物清单会跟着变". A reader asking "what does v003
ship" got v008's answer, and nothing said so.

It shipped green in run 201005 because the dashboard suite only asserted that the
generated page exists and matches a fresh render. **No test ever dispatched a click**, so
a handler that repaints three panels out of four is invisible to CI.

## The fix

The handler now sets the compare pair explicitly and calls `render()`:

- 对比 (`selB`) = the clicked version; 基准 (`selA`) = its predecessor.
- The oldest row has no predecessor, so it compares against the next version.
- `render()` repaints every panel that is a pure function of the selection, so the panel
  an author forgets to add to a list is no longer a way to be wrong. The contract comment
  above `render()` states this.

Selects are retargeted, not reset: :537 promises *both* panels follow the click, and the
pair means 基准 → 对比, so preserving a stale pair would leave 对比 pointing away from the
row the user just clicked.

## Does the test bite

`tests/js/dom_shim.js` (103 lines, node-vm) runs the page's real script, dispatches a
click on a version row, and asserts the artifact panel's text belongs to the clicked
version. On a copy of this tree with **only** `make_live_dashboard.py` reverted and
`live.html` regenerated unfixed:

```
5 failed / 15 passed
FAILED test_row_click_retargets_the_compare_pair
FAILED test_compare_pair_survives_a_rerender
FAILED test_row_click_repaints_the_artifact_panel[v003-v002]
FAILED test_row_click_repaints_the_artifact_panel[v001-v002]
```

With the fix: 20 passed. This is behaviour, not string-matching — the shim executes the
page's own JS, which is the difference between this test and the ones that let the bug
through. Limits, stated plainly: no layout or CSS, no `fetch`, and the shim is only as
faithful as the DOM surface the page actually uses.

## Regeneration

`live.html` regenerated with `benchmarks/make_live_dashboard.py`; the publish step then
rewrote it again with its build stamps and `prelease_publish --check` came back clean.
`file://` still renders from the embedded seed — that path is untouched.

## Proposals

4 lanes dispatched (corr, gov, docs, mem) and 4 carried from run 201005 whose conclusions
do not depend on a dashboard commit (perf, mth, seed, tool). Carrying them is stated
rather than dressed up as eight fresh lanes: perf's "no open lever reaches
`b1*b8 >= 1.0926`" and mth's "`2.112x` is a chain of gate ratios, not an end-to-end gain"
are properties of the engine and the ledger, and neither moved this hour.

Left for next rounds: `:537`'s "下面" is positionally wrong (产物清单 sits above the
table) — a wording fix, kept out of a behavioural change.

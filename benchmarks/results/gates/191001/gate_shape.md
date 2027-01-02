# 191001 gate shape — why no gate was run

Single variable: **which line each governance citation points at.** Docs-only;
`git diff --stat` lists five `.md` files and nothing else.

## Why this is not cosmetic

Twelve citations in the documents that govern this cycle were pointing at the
wrong line, or at a line that no longer contained the thing the sentence
described. Those documents are the contract every future cycle reads before it
acts, so a wrong line number is not a typo — it is an instruction to look at the
wrong code and conclude the wrong thing. The 184940 cycle queued this as

> `docs-184940`: 12 mechanically-applicable citation edits …

and every one of the twelve was re-verified from scratch on this tree before it
was applied.

## The twelve edits

| # | file | old | new | what the new line actually is |
|---|---|---|---|---|
| 1 | CLOSED_DOORS.md | `scheduler.py:144` | `:152` | `if seq.num_completion_tokens < params.min_tokens:` |
| 2 | CLOSED_DOORS.md | `model_runner.py:297` | `:527` | `top_ks = self._to_device([...])` |
| 3 | CLOSED_DOORS.md | `README:24/193/241` | `:26/195/246` | the three `min_tokens` mentions |
| 4 | CLOSED_DOORS.md | `run_gate.py:213-218` | `:243-248` | the per-round consistency block |
| 5 | CLOSED_DOORS.md | `99–107 行` | `109–119 行` | the "why the remaining levers are barred" section |
| 6 | RELEASE_STANDARD.md | `run_gate.py:188-189` | `:213-219` | the CV → failure-reason block |
| 7 | RELEASE_STANDARD.md | `run_gate.py:213-218` | `:243-248` | the median consistency block |
| 8 | RELEASE_STANDARD.md | `run_gate.py:64,213` | `:85,243` | the `--no-consistency` flag + the median block |
| 9 | TEAM_PROTOCOL.md | `run_gate.py:188-189` | `:213-219` | the CV → failure-reason block |
| 10 | OPTIMIZATION_CHARTER.md | `run_gate.py:213-218` | `:243-248` | the median consistency block |
| 11 | SCHEDULED_CYCLE_PROMPT.md | `run_gate.py:205` / `:406` | `:235` / `:454` | both cube roots |
| 12 | SCHEDULED_CYCLE_PROMPT.md | `run_gate.py:378-390` | `:501-511` | the accuracy subprocess |

Edits 6 and 9 originally collapsed three distinct references (`:181-183` the
`verdict()` return, `:528-529` the `SystemExit`) into a single range; the prose
only ever supported the CV range, so the sentence now cites `213-219` and the
other two ranges are left to the sentence that describes them. Recording that
here because it is a *narrowing* of the claim, not just a renumbering.

## Application proof

Every `old_string` was asserted to occur **exactly once** before substitution —
12/12 reported `occ=1`, no blind replacement. Each target line was then read out
of the tree to confirm it contains the construct the sentence describes; that
list is in `no_gate.json.timed_path_proof.bite_proof.target_verification`.

No test can catch a wrong citation: `tests/test_gate_registry.py:265-267` reads
`docs/CLOSED_DOORS.md` as text and only asserts `"GATE_REGISTRY" in text` and
`"G4-E1" in text`. That is exactly why the verification had to be by reading the
cited line rather than by running the suite.

## Gate shape

`perf_index` is 1.0000 **by construction**: no `.py` file changed, so neither
`benchmarks/bench_gate.py` nor `benchmarks/check_accuracy.py` nor
`scripts/run_gate.py` sees a different input. Accuracy was re-run anyway
(12/12 exact, token_agreement 1.0000) so the ledger's `G2_accuracy` is not null.

Gate command, had a perf variable existed:

    python scripts/run_gate.py --baseline-ref prerelease --candidate-repo . \
      --model /home/lucasbai/models/Qwen3-0.6B --reps 1 --rounds 4 \
      --accuracy --out /tmp/gate_191001

Not run. Host was at loadavg 4.40, so a gate *was* feasible this cycle — see the
next section for why that budget went unspent.

## The perf lanes did not all refute

Three of the four closed on standing arithmetic (`attn-191001` 1.0267,
`lin-191001` 1.0244–1.0283, both re-confirmed that HEAD did not move their
paths). The fourth did **not** refute:

`perfb1-191001` measured, with `TorchDispatchMode` on the exact
hidden=1024/head_dim=128 shape, that `Qwen3Attention.forward` issues **32 top-level
ATen dispatches per layer** where **19** suffice: `q` and `k` are the leading
`NH+NKV` row blocks of the same qkv buffer, so the two `RMSNorm` calls and the two
`apply_rotary_emb` calls collapse into one of each over a single
`[1, NH+NKV, D]` view. `torch.equal` was True for q, k and v — all views, no cat,
no copy. 13 dispatches × 28 layers = 364/step ≈ 1.85 ms, plus 0.27 ms from
hoisting the per-layer `block_tables[0].tolist()` / `context_lens[0].item()`.
That is **6.99 ms against the 5.23 ms bar** for a single-case b1 win.

It was **not** constructed this cycle, and the reason is a hard one: `q_norm` and
`k_norm` are separate `RMSNorm` modules with **different** `weight` parameters
(`qwen3.py:64-66`), so "one RMSNorm over the merged block" requires materialising
a combined `[NH+NKV, D]` weight at load time and proving the merged call is
bit-identical — a real refactor of the hot path, not a two-minute edit, and one
that must then face a 4-round gate. Rushing it inside the T+6 construction box
would have produced either a broken branch or a rejected gate.

So it is queued **first** for the next cycle, with the dispatch counts, the
measured `torch.equal` result and the exact call sites preserved in
`.orchestrator/proposals/perfb1-191001.json`. This is the first candidate in many
cycles whose ceiling is above 1.03 rather than below it.

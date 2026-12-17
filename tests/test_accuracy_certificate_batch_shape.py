"""The accuracy certificate must certify the batch shapes the gate times.

``benchmarks/check_accuracy.py`` used to issue one ``generate()`` per golden
case -- twelve batch-1 calls -- while the b8 limb is timed on an eight-deep
decode.  The eight-way path (the dense mirror's slice read in
``mini_vllm/layers/attention.py``) was therefore never certified: a lane-local
fault there could still earn 12/12 and fold to ``perf_index`` 1.03.

The certificate is now a shape matrix (batch-12 frozen limb, three batch-1
anchors, eight batch-1 references over the timed ``decode_b8`` prompts, and one
batch-8 call compared lane by lane against them).  These tests pin that shape
and the red semantics of its helpers without loading a model and without
building an engine -- ``check_accuracy.py`` calls ``parse_args()`` at import
time, so everything here is either an AST reading of the script or a pure
helper from ``benchmarks/accuracy_lanes.py``.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

from benchmarks import accuracy_lanes as L

ROOT = Path(__file__).resolve().parent.parent
ACCURACY = ROOT / "benchmarks" / "check_accuracy.py"
GOLDEN = ROOT / "benchmarks" / "golden" / "golden.json"


def _tree() -> ast.Module:
    return ast.parse(ACCURACY.read_text(encoding="utf-8"))


def _calls_named(node: ast.AST, attr: str) -> list[ast.Call]:
    out = []
    for child in ast.walk(node):
        if isinstance(child, ast.Call) and isinstance(child.func, ast.Attribute):
            if child.func.attr == attr:
                out.append(child)
    return out


def _constant_assignment(name: str) -> ast.expr | None:
    """The right-hand side of the (single) assignment to ``name``, if any."""
    for node in ast.walk(_tree()):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == name:
                    return node.value
    return None


def test_the_certificate_has_exactly_one_generate_call_site():
    """The twelve sequential batch-1 ``generate()`` calls must be gone."""
    calls = _calls_named(_tree(), "generate")
    assert len(calls) == 1, [ast.unparse(call) for call in calls]
    source = ast.unparse(calls[0])
    # One call site that builds one SamplingParams per prompt (the per-lane
    # budget) -- not a single shared SamplingParams replayed twelve times.
    assert "SamplingParams(" in source
    assert "for budget in budgets" in source


def test_the_mirror_limb_is_eight_timed_decode_prompts():
    """Batch 8 is the only mirror-live decode width at this checkpoint."""
    source = ACCURACY.read_text(encoding="utf-8")
    assert 'golden["perf_cases"]["decode_b8"]["prompt_token_ids"]' in source
    assigned = _constant_assignment("MIRROR_BATCH")
    assert assigned is not None, "MIRROR_BATCH must be assigned, not inlined"
    assert "len(" in ast.unparse(assigned)


def test_the_payload_records_the_batch_shape():
    """A certificate that does not state its shape cannot be audited later."""
    source = ACCURACY.read_text(encoding="utf-8")
    for key in ("batch_size", "generate_calls", "unchecked_tail_tokens",
                "timed_path_untouched", "batch_plan", "mirror_check"):
        assert f'"{key}"' in source, key


def test_a_rolled_mirror_lane_is_named_not_just_counted():
    refs = [[11, 12, 13, 14], [21, 22, 23, 24], [31, 32, 33, 34]]
    probe = [list(refs[1]), list(refs[2]), list(refs[0])]  # lane i reads lane i+1
    report = L.compare_mirror_lanes(refs, probe, ["b8-01", "b8-02", "b8-03"])
    assert report["passed"] is False
    assert report["first_bad"] == "b8-01 lane 0 at 0"
    assert [lane["lane"] for lane in report["lanes"]] == [0, 1, 2]
    assert all(lane["exact"] is False for lane in report["lanes"])


def test_identical_lanes_pass():
    refs = [[1, 2, 3], [4, 5, 6]]
    report = L.compare_mirror_lanes(refs, [list(r) for r in refs], ["b8-01", "b8-02"])
    assert report == {"lanes": [
        {"case": "b8-01", "lane": 0, "exact": True, "first_mismatch": None},
        {"case": "b8-02", "lane": 1, "exact": True, "first_mismatch": None},
    ], "passed": True, "first_bad": None}


def test_the_witness_is_live_only_when_the_plan_was_committed():
    live = L.mirror_witness(rows=8, stride=160, batch=8, prompt_len=128,
                            max_new=16, steps_before=0, steps_after=16)
    assert live["mirror_live"] is True
    assert live["reason"] is None
    assert live["planned_steps"] == 16
    # A prefill-only advance means the decode never took the mirror.
    short = L.mirror_witness(rows=8, stride=160, batch=8, prompt_len=128,
                             max_new=16, steps_before=0, steps_after=1)
    assert short["mirror_live"] is False
    assert short["reason"] == "mirror_not_planned"


def test_the_witness_fails_closed_on_each_guard():
    """A guard change must turn the limb red, never into a silent gather test."""
    too_few_rows = L.mirror_witness(rows=4, stride=160, batch=8, prompt_len=128,
                                    max_new=16, steps_before=0, steps_after=16)
    assert too_few_rows["reason"] == "mirror_rows_too_few"
    small_window = L.mirror_witness(rows=8, stride=128, batch=8, prompt_len=128,
                                    max_new=16, steps_before=0, steps_after=16)
    assert small_window["reason"] == "mirror_window_too_small"
    single_row = L.mirror_witness(rows=8, stride=160, batch=1, prompt_len=128,
                                  max_new=16, steps_before=0, steps_after=0)
    assert single_row["reason"] == "mirror_rows_too_few"


def test_score_lanes_keeps_the_frozen_twelve_case_semantics():
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    cases = golden["accuracy_cases"]
    scored = L.score_lanes(
        [case["id"] for case in cases],
        [case["prompt"] for case in cases],
        [list(case["expected_token_ids"]) for case in cases],
        [list(case["expected_token_ids"]) for case in cases],
        151936,
    )
    assert scored["total"] == 12
    assert scored["exact"] == 12
    assert scored["tail"] == 0
    assert scored["invalid"] == []
    assert [row["id"] for row in scored["cases"]] == [case["id"] for case in cases]
    assert scored["matched"] == scored["denom"]


def test_score_lanes_flags_a_mismatch_at_its_index():
    scored = L.score_lanes(
        ["acc-01"], ["p"], [[5, 6, 7]], [[5, 9, 7]], 10,
    )
    assert scored["exact"] == 0
    assert scored["cases"][0]["first_mismatch"] == 1
    assert scored["cases"][0]["exact"] is False
    assert scored["tail"] == 0


def test_score_lanes_counts_a_widened_budget_as_tail():
    """``unchecked_tail_tokens`` must see a budget that grew, not ignore it."""
    scored = L.score_lanes(["acc-01"], ["p"], [[5, 6]], [[5, 6, 7, 8]], 10)
    # A widened budget already fails the frozen expectation (the historical
    # ``first_mismatch`` counts a length difference as a mismatch); ``tail``
    # exists so the payload states how much was generated past the golden rather
    # than leaving the widening to be inferred from a bare ``exact: false``.
    assert scored["tail"] == 2
    assert scored["cases"][0]["first_mismatch"] == 2
    assert scored["exact"] == 0

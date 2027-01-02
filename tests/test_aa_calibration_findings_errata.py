"""AA1-E1: the numbers that justify the 1.03 bar must be the file's own numbers.

``benchmarks/results/gates/aa_calibration/summary.json`` is archived evidence and
is never edited, but its ``findings`` prose carries four derived statements that
do not follow from the ``estimator_comparison`` block in the same file:

  * "narrows the spread from 6.0 pp to 4.3 pp" -- 6.0 pp is the pooled-median
    min..max range (0.96945..1.02902, 5.96 pp) and is right; the per-round
    geomean range is 1.0204698 - 0.9781045 = 4.2365 pp, i.e. 4.24 pp, not 4.3.
  * "Index null: mean 1.0050, sd 1.8 pp" -- the sd is 0.0189699, i.e. 1.90 pp.
  * "The 1.03 bar is ~1.4 sd above the null mean" -- (1.03 - 1.0050022) / 0.0189699
    = 1.3178, i.e. ~1.3 sd.  1.4 is the ratio of the two spreads (2.60 / 1.90 =
    1.37), which is a different quantity.
  * "a null cycle clears 1.03 roughly 8% of the time" -- the one-sided normal
    tail at z = 1.3178 is 9.38%, so the false-pass rate is understated by 1.4 pp
    in the direction that makes the bar look safer than it is.

The same block is attributed to ``115006`` in two places that cannot be repaired
in place: ``docs/CLOSED_DOORS.md`` (editable, fixed here) and the archived
``benchmarks/results/gates/072010/calibration_options.py:5,63`` (frozen).
``gates/115006`` holds ``no_gate.json`` and ``pytest.json`` and no such key; the
block exists only in the calibration summary, added by ``34e3130e``.

So the correction of record is a registration in ``docs/CLOSED_DOORS.md``
(``AA1-E1``) plus the citation fix, and these four tests recompute the numbers
from the file rather than echoing them: if the archive were ever re-derived, the
registration would go stale and this module would say so.
"""
import json
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUMMARY = ROOT / "benchmarks" / "results" / "gates" / "aa_calibration" / "summary.json"
CLOSED_DOORS = ROOT / "docs" / "CLOSED_DOORS.md"
FROZEN_OPTIONS = ROOT / "benchmarks" / "results" / "gates" / "072010" / "calibration_options.py"

# The four statements the archive still makes and the registration corrects.
# Kept verbatim so the latch fails loudly if the frozen prose ever moves.
SUPERSEDED = ("4.3 pp", "sd 1.8 pp", "~1.4 sd", "roughly 8% of the time")


def _summary():
    return json.loads(SUMMARY.read_text(encoding="utf-8"))


def _pp(value):
    return value * 100.0


def _tail(z):
    return 0.5 * math.erfc(z / math.sqrt(2.0))


def _estimator():
    block = _summary()["estimator_comparison"]
    return block["pooled_median"], block["per_round_geomean"]


def _bullet(text):
    """The 估计量 bullet, as one string (it is wrapped over two lines)."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("- 估计量："):
            return line + " " + lines[i + 1].strip()
    raise AssertionError("no 估计量 bullet in docs/CLOSED_DOORS.md")


def _registration(text):
    """The AA1-E1 block, up to the next top-level heading or bullet."""
    start = text.index("\n- **AA1-E1")
    rest = text[start:]
    end = min((pos for pos in (rest.find("\n## "), rest.find("\n- **", 1)) if pos > 0),
              default=len(rest))
    return rest[:end]


def test_the_archived_prose_still_needs_the_registration():
    """Negative control: if this fails, the frozen findings moved and AA1-E1 is stale."""
    findings = _summary()["findings"]
    prose = "\n".join(findings)
    pooled, paired = _estimator()
    missing = [claim for claim in SUPERSEDED if claim not in prose]
    assert missing == [], f"archived findings no longer carry {missing}"
    # And the values those claims were about are still what this file holds.
    assert round(_pp(pooled["sd"]), 1) == 2.6
    assert round(_pp(paired["sd"]), 1) == 1.9


def test_the_doc_bullet_names_the_source_that_holds_the_block():
    text = CLOSED_DOORS.read_text(encoding="utf-8")
    bullet = _bullet(text)
    assert "aa_calibration/summary.json" in bullet
    assert "estimator_comparison" in bullet
    # The misattribution this round repairs must not survive in the editable copy.
    assert "115006" not in bullet
    # Negative control on the citation itself: the block really is only there.
    assert not (ROOT / "benchmarks" / "results" / "gates" / "115006" / "no_gate.json").read_text(
        encoding="utf-8"
    ).count("estimator_comparison")


def test_the_registration_derives_its_numbers_from_the_file():
    text = CLOSED_DOORS.read_text(encoding="utf-8")
    block = _registration(text)
    pooled, paired = _estimator()
    z = (1.03 - paired["mean"]) / paired["sd"]
    expected = {
        "range": round(_pp(paired["max"] - paired["min"]), 2),
        "sd": round(_pp(paired["sd"]), 2),
        "z": round(z, 2),
        "tail": round(_pp(_tail(z)), 2),
    }
    assert expected == {"range": 4.24, "sd": 1.9, "z": 1.32, "tail": 9.38}
    # The registration states each corrected number, and the stale one beside it.
    for number in ("4.24 pp", "1.90 pp", "1.32", "9.38%"):
        assert number in block, f"registration does not state {number}"
    assert "4.3" in block and "1.8" in block and "1.4 sd" in block and "8%" in block
    # The pooled spread is the one the archive quoted correctly; it must stay.
    assert round(_pp(pooled["min"]), 5) == 96.94504
    assert "2.60 pp" in block or "2.6pp" in block


def test_the_frozen_misattribution_is_registered_not_silently_forgotten():
    text = CLOSED_DOORS.read_text(encoding="utf-8")
    block = _registration(text)
    frozen = FROZEN_OPTIONS.read_text(encoding="utf-8")
    # While the frozen script keeps the wrong attribution, the registration names it.
    assert "115006 estimator_comparison" in frozen
    assert "072010" in block
    assert "115006" in block

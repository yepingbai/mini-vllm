"""Reproduce 190244: an isolated prefix decode must not hide a later stop string.

Run: python benchmarks/results/gates/190244/repro_floor_overshoot.py
Pre-fix (`floor = len(decode(ids[:min_tokens]))`) the stop is suppressed and the
caller gets `finish_reason="length"` with the stop marker left in the text.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from mini_vllm.utils.detokenizer import IncrementalDetokenizer


class CleanupTokenizer:
    PIECES = {0: "hello", 1: " world", 2: " ", 3: ".", 4: " again"}

    def decode(self, token_ids, skip_special_tokens=True):
        return "".join(self.PIECES[i] for i in token_ids).replace(" .", ".")


ids = [0, 1, 2, 3]
detok = IncrementalDetokenizer(CleanupTokenizer(), stop=["."], min_tokens=3)
for i in range(len(ids)):
    detok.update(ids[:i + 1])

print("full decode      :", repr(CleanupTokenizer().decode(ids)))
print("isolated prefix  :", repr(CleanupTokenizer().decode(ids[:3])))
print("protected floor  :", len(detok._floor_prefix), "-> common prefix 11 is required")
print("finished_by_stop :", detok.finished_by_stop)
print("emitted          :", repr(detok.emitted))

assert detok.finished_by_stop, "BUG: a legal stop after the window was suppressed"
assert detok.emitted == "hello world", detok.emitted
print("OK: the stop after the min_tokens window is honoured")

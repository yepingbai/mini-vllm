"""The gate must persist its acceptance function, not just its numbers.

Motivation (cycle 144001): ``comparison.json`` recorded the measurement but no
threshold, and ``record_ledger.py`` dropped ``kind``/``config``/``rounds``
entirely.  Two historical consequences:

* ledger ``011820`` is an *accepted* cycle whose ``decode_b8`` CVs are 0.128 /
  0.115 against the 0.08 default; it only passes because ``decode_b8`` was
  declared a ``--sentinel-cases`` entry, and that declaration survives nowhere
  but a sentence in the free-form ``reason`` prose;
* ledger ``023005``'s prose cites the documented all-rounds rule while the
  implemented median rule passed, and ``failure_reasons`` holds only the CV
  breach -- the rule that judged it is not recorded.

These tests pin the two halves of the fix:

* ``scripts/run_gate.py`` writes every verdict-influencing parameter plus a
  ``provenance`` block (``argv`` captures any CLI override);
* ``scripts/record_ledger.py`` carries ``kind``/``config``/``rounds``/``model``
  and the ``gate_artifact`` path into the ledger entry.

They are source/artifact pins, not a gate run: no model, no server, no git.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

#: Parameters `decide()` reads that used to be invisible in the artifact.
ACCEPTANCE_KEYS = (
    "min_perf_index",
    "max_cv",
    "sentinel_min_ratio",
    "sentinel_max_cv",
    "floors",
    "consistency",
    "burn_in",
    "cooldown",
    "golden",
    "accuracy",
)

PROVENANCE_KEYS = (
    "argv",
    "gate_script_sha256",
    "python_version",
    "torch_version",
    "platform",
    "cpu_count",
    "env_start",
    "env_end",
)


def test_run_gate_records_the_acceptance_function():
    """Every threshold `decide()` reads must be echoed into `config`."""
    source = (ROOT / "scripts" / "run_gate.py").read_text()
    # The `config` dict is built in one literal; slice from its opening brace to
    # the `rounds` key that follows it so prose elsewhere cannot satisfy this.
    start = source.index('"config": {')
    end = source.index('"rounds": []', start)
    literal = source[start:end]
    for key in ACCEPTANCE_KEYS:
        assert f'"{key}"' in literal, f"comparison.json config is missing {key!r}"


def test_run_gate_records_provenance():
    """argv + gate script hash make the recorded config auditable."""
    source = (ROOT / "scripts" / "run_gate.py").read_text()
    assert '"provenance"' in source
    for key in PROVENANCE_KEYS:
        assert f'"{key}"' in source, f"provenance block is missing {key!r}"


def test_loadavg_is_sampled_at_both_ends_of_the_window():
    """G4 needs a start AND an end sample; one post-hoc number cannot answer a CV failure.

    Positional pin: `env_start` must be captured before the comparison dict is
    built (i.e. before any round runs) and `env_end` must be read after the
    rounds, so an artifact can distinguish "already loaded" from "became loaded".
    """
    source = (ROOT / "scripts" / "run_gate.py").read_text()
    open_at = source.index("env_start = _loadavg()")
    window_at = source.index('"rounds": []')
    close_at = source.index('"env_end":')
    assert open_at < window_at < close_at, "loadavg is not sampled at both ends of the window"
    assert source.count("_loadavg()") >= 3, "the helper must be the single sampling path"
    assert 'comparison["loadavg"] = _loadavg()' in source, "the close sample must be recorded too"


def test_decide_uses_the_recorded_floor_table():
    """The recorded floors must be the table `decide()` actually applies."""
    source = (ROOT / "scripts" / "run_gate.py").read_text()
    assert "floors = CASE_FLOORS" in source
    assert 'CASE_FLOORS = {"decode_b1": 0.98, "decode_b8": 0.98, "prefill_512": 0.95}' in source


def test_record_ledger_carries_kind_config_rounds_model_and_artifact(tmp_path):
    """A ledger entry must name the rule that judged it, not only the number."""
    gate_dir = tmp_path / "gates" / "999999"
    gate_dir.mkdir(parents=True)
    comparison = {
        "schema_version": 2,
        "kind": "gate_comparison",
        "run_id": "999999",
        "model": "/models/synthetic",
        "model_sha256": "0" * 64,
        "config": {
            "threads": 8,
            "reps": 1,
            "rounds": 4,
            "min_perf_index": 1.03,
            "max_cv": 0.08,
            "sentinel_cases": ["decode_b8"],
        },
        "provenance": {
            "argv": ["--min-perf-index", "1.03"],
            "gate_script_sha256": "a" * 64,
            "python": "3.11.9",
            "torch": "2.5.0",
            "platform": "Linux-x86_64",
            "cpu_count": 8,
        },
        "rounds": [{"perf_index": 1.05}],
        "metrics": {},
        "perf_index": 1.05,
        "failure_reasons": [],
    }
    (gate_dir / "comparison.json").write_text(json.dumps(comparison))
    (gate_dir / "pytest.json").write_text(json.dumps({"passed": True}))

    ledger_dir = tmp_path / "ledger"
    proc = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "record_ledger.py"),
            "--run-id",
            "999999",
            "--branch",
            "bench-dev-improved-999999-agent1",
            "--decision",
            "rejected",
            "--comparison",
            str(gate_dir / "comparison.json"),
            "--out-dir",
            str(ledger_dir),
        ],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    entry = json.loads((ledger_dir / "999999.json").read_text())

    assert entry["kind"] == "gate_comparison"
    assert entry["config"]["min_perf_index"] == 1.03
    assert entry["config"]["sentinel_cases"] == ["decode_b8"]
    # run_gate.py computes this block and comparison.json carries it; the ledger
    # used to drop it, so no archived entry could say which interpreter, torch
    # build or command line actually produced its number.
    assert entry["provenance"]["argv"] == ["--min-perf-index", "1.03"]
    assert entry["provenance"]["gate_script_sha256"] == "a" * 64
    assert entry["provenance"]["cpu_count"] == 8
    assert entry["rounds"] == [{"perf_index": 1.05}]
    assert entry["model"] == {"path": "/models/synthetic", "sha256": "0" * 64}
    # The artifact path is what makes ledger <-> evidence join unambiguous: nine
    # archived comparisons carry an internal run_id that differs from the ledger one.
    assert entry["gate_artifact"].endswith("comparison.json")
    assert "999999" in entry["gate_artifact"]

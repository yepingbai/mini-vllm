"""Red-first ordering contract for ``scripts/prelease_publish.py``.

``ledger_history_violations()`` used to be evaluated at step 5 of ``main()`` --
*after* step 1 had frozen an immutable ``benchmarks/results/versions/vNNN`` from
the poisoned chain and steps 2-4 had rewritten ``gate_registry.json`` /
``GATE_REGISTRY.md`` / ``PERF_TREND.md`` / ``figs/*.svg`` / the dashboards.  The
refusal was therefore a receipt for publication already performed: on a clone
with one edited tracked ledger row plus a pending accepted cycle, the process
printed ``refusing to publish`` and exit 1 *with* ``v009`` on disk.

These tests pin the order, not the wording: with a rewritten tracked row,
``main()`` must return 1 having invoked **zero** writers.  They fail on the
pre-fix tree (writers run, then the refusal) and pass once the same preflight,
same rule and same exit code, is hoisted above ``read_ledger()``.

``tests/test_prelease_check.py::test_cli_refuses_to_publish_over_a_rewritten_ledger_row``
only covers ``--check``, which writes nothing on either tree, so it could not
have caught this.
"""

import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import prelease_publish as pp  # noqa: E402


class _Wired:
    """Every side effect ``main()`` can reach, turned into a recorded name."""

    def __init__(self, monkeypatch, tmp_path, violations):
        self.calls: list[str] = []
        self.violations = list(violations)
        empty_versions = tmp_path / "versions"
        empty_versions.mkdir()

        monkeypatch.setattr(pp, "VERSIONS", empty_versions)
        monkeypatch.setattr(pp, "ledger_history_violations", lambda: list(self.violations))
        monkeypatch.setattr(pp, "read_ledger", lambda: [])
        # The --run-id binding is a *different* preflight with its own tests.
        monkeypatch.setattr(pp, "unrecorded_run", lambda run_id: None)
        monkeypatch.setattr(pp, "git", lambda *args, check=True: "")

        def fake_py(*args):
            self.calls.append(Path(args[0]).name)

        def fake_run(cmd, check=True):
            script = cmd[1] if cmd[0] == sys.executable else cmd[0]
            self.calls.append(Path(str(script)).name)
            return types.SimpleNamespace(stdout="", stderr="", returncode=0)

        monkeypatch.setattr(pp, "py", fake_py)
        monkeypatch.setattr(pp, "run", fake_run)

        registry = {
            "summary": {"entries": 0},
            "invariant": {"violations": list(self.violations)},
        }

        def fake_write_registry(*args, **kwargs):
            self.calls.append("gate_registry.write_registry")
            return registry

        monkeypatch.setattr(pp.gate_registry, "write_registry", fake_write_registry)

    def writers(self) -> list[str]:
        return [name for name in self.calls if name != ""]


@pytest.fixture()
def wiring(tmp_path, monkeypatch):
    def build(violations):
        monkeypatch.setattr(sys, "argv", ["prelease_publish.py", "--run-id", "210400"])
        return _Wired(monkeypatch, tmp_path, violations)

    return build


def test_a_rewritten_ledger_row_refuses_before_any_writer_runs(wiring, capsys):
    """The regression: refusal must precede the freeze, not follow it."""
    wire = wiring(["benchmarks/ledger/172002.json"])

    assert pp.main() == 1

    # Pre-fix this list is ["version_snapshot.py", "gate_registry.write_registry",
    # "make_trend.py", "make_dashboard.py", "make_live_dashboard.py",
    # "make_live_cycles.py"] -- i.e. the refusal fired after publishing.
    assert wire.writers() == []


def test_the_refusal_says_the_nothing_written_part_out_loud(wiring, capsys):
    """A ticket that reads exactly like the old one must say it did no harm."""
    wiring(["benchmarks/ledger/172002.json"])

    assert pp.main() == 1

    out = capsys.readouterr().out
    assert "benchmarks/ledger/172002.json" in out
    assert "refusing to publish (nothing was written)" in out


def test_a_clean_ledger_history_still_publishes_and_never_refuses(wiring):
    """Positive control: a normal cycle (new untracked row) must not be wedged."""
    wire = wiring([])

    assert pp.main() == 0

    writers = wire.writers()
    assert "version_snapshot.py" in writers
    assert "gate_registry.write_registry" in writers
    assert "make_trend.py" in writers
    assert writers.index("version_snapshot.py") < writers.index("gate_registry.write_registry")


def test_only_the_first_three_offending_rows_are_printed(wiring, capsys):
    """The message stays bounded; the count and the exit code do not."""
    wiring([f"benchmarks/ledger/{run}.json" for run in ("1", "2", "3", "4", "5")])

    assert pp.main() == 1

    out = capsys.readouterr().out
    assert out.count("! ledger 行被改写") == 3
    assert "5 tracked row(s) modified/deleted" in out

"""A281: ``--keep-servers`` must actually keep the gate's warm servers.

The flag was declared at ``scripts/run_gate.py:135`` with the help text
"debug: leave server logs open" and then never read: the per-pass teardown
closed every ``BenchServer`` unconditionally, so a failed or timed-out gate
threw away the only server-side log the flag promises to preserve.  The fix
routes the teardown through :func:`run_gate.close_servers`, which is inert on
the default path (``store_true`` -> False) and skips the close loop when asked.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import run_gate  # noqa: E402


class FakeServer:
    def __init__(self):
        self.closed = 0

    def close(self):
        self.closed += 1


def _servers(*tags):
    return {tag: FakeServer() for tag in tags}


def test_default_teardown_closes_every_server():
    servers = _servers("baseline", "candidate")
    closed = run_gate.close_servers(servers)
    assert closed == ["baseline", "candidate"]
    assert [s.closed for s in servers.values()] == [1, 1]


def test_keep_servers_leaves_the_servers_open():
    servers = _servers("baseline", "candidate")
    closed = run_gate.close_servers(servers, keep=True)
    assert closed == []
    assert [s.closed for s in servers.values()] == [0, 0]


def test_flag_reaches_the_teardown_as_true(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["run_gate.py", "--out", "/tmp/gate-argv", "--keep-servers"])
    assert run_gate.parse_args().keep_servers is True


def test_flag_defaults_to_false(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["run_gate.py", "--out", "/tmp/gate-argv"])
    assert run_gate.parse_args().keep_servers is False


def test_teardown_is_guarded_in_the_gate_body():
    """The guard must be wired in, not merely available."""
    source = (Path(run_gate.__file__)).read_text()
    assert "close_servers(servers, args.keep_servers)" in source
    assert "                for server in servers.values():\n                    server.close()\n" not in source


def test_close_servers_tolerates_an_empty_plan():
    assert run_gate.close_servers({}) == []
    assert run_gate.close_servers({}, keep=True) == []

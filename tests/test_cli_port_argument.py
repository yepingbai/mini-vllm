"""``--port`` must name a port the process can actually bind, or refuse to start.

``uvicorn`` hands the integer straight to ``loop.create_server()``, and
``getaddrinfo`` reduces it modulo 65536, so the old bare ``type=int`` let the
server advertise one port in its log line and serve on another:

    70000  -> logs 70000, binds 4464, serves until killed
    65536  -> logs 65536, binds an ephemeral port, serves until killed

Both are worse than a startup error, because nothing in the log says the port
moved.  ``-1`` failed later still, with ``Errno -8`` after the engine had been
built.  Port ``0`` is legal and must stay legal: it is how a caller asks the OS
for an ephemeral port.
"""

import subprocess
import sys

import pytest

from mini_vllm.server.cli import build_parser

MAX_PORT = 65535


def parse(*port_args):
    return build_parser().parse_args(["serve", "--model", "STUB", *port_args])


@pytest.mark.parametrize("value", [0, 1, 8000, 65535])
def test_every_port_in_range_is_an_int(value):
    args = parse("--port", str(value))
    assert args.port == value
    assert type(args.port) is int


def test_zero_stays_legal_because_ephemeral_is_a_real_request():
    """Port 0 means "any port"; rejecting it would remove a feature, not a bug."""
    assert parse("--port", "0").port == 0
    assert parse().port == 8000, "the documented default moved"


@pytest.mark.parametrize("value", [65536, 70000, -1, -65536])
def test_out_of_range_is_refused_by_the_parser(value):
    with pytest.raises(SystemExit) as caught:
        parse("--port", str(value))
    assert caught.value.code == 2, "argparse refusals exit 2"


@pytest.mark.parametrize("value", ["abc", "8000.5", "", "8o00"])
def test_a_non_integer_is_refused_by_the_parser(value):
    with pytest.raises(SystemExit) as caught:
        parse("--port", value)
    assert caught.value.code == 2


@pytest.mark.parametrize("value", ["65536", "70000", "-1"])
def test_the_refusal_names_the_value_and_the_range(value, capsys):
    with pytest.raises(SystemExit):
        parse("--port", value)
    err = capsys.readouterr().err
    assert value in err, f"the message hides which value was rejected: {err!r}"
    assert "0..65535" in err, f"the message hides the legal range: {err!r}"


@pytest.mark.parametrize("value", ["65536", "70000", "-1"])
def test_the_refusal_happens_before_any_model_load(value):
    """The point of a parser guard is that it fires before the expensive work.

    ``--model /nonexistent`` would fail later with a traceback if the port were
    validated anywhere downstream, so a clean exit 2 with no traceback is the
    observable proof of ordering.
    """
    done = subprocess.run(
        [sys.executable, "-m", "mini_vllm", "serve", "--model", "/nonexistent",
         "--port", value],
        capture_output=True, text=True, timeout=180,
    )
    assert done.returncode == 2, f"--port {value} exited {done.returncode}: {done.stderr[-400:]}"
    assert "Traceback" not in done.stderr, "the port guard fired after the traceback machinery"
    assert value in done.stderr


def test_help_still_documents_the_flag(capsys):
    """``serve --help`` is where the flag is documented; the top-level help only lists commands."""
    with pytest.raises(SystemExit) as caught:
        parse("--help")
    assert caught.value.code == 0
    assert "--port" in capsys.readouterr().out

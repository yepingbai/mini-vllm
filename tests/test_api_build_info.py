"""The served process must say which tree it is actually executing.

A console script installed with ``pip install -e`` puts its own directory at
``sys.path[0]`` and never consults the cwd, so a server launched beside a
patched checkout can serve the *installed* package instead.  Both processes
report the same version string, so the drift is invisible from a socket; these
tests pin the identity that makes it visible.
"""

import hashlib
import os
import shutil

import pytest
from fastapi.testclient import TestClient

import mini_vllm
from mini_vllm.server.api_server import create_app
from tests.test_api_server import make_engine

pytestmark = pytest.mark.usefixtures("tiny_model")


@pytest.fixture(scope="module")
def client(tiny_model):
    engine = make_engine(tiny_model)
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=8)
    with TestClient(app) as test_client:
        yield test_client


def recompute(package_dir):
    """Independent re-implementation of the digest, so a constant cannot pass."""
    digest = hashlib.sha256()
    for root, dirs, files in os.walk(package_dir):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for name in sorted(files):
            if not name.endswith(".py"):
                continue
            path = os.path.join(root, name)
            rel = os.path.relpath(path, package_dir).replace(os.sep, "/")
            digest.update(rel.encode())
            digest.update(b"\0")
            with open(path, "rb") as handle:
                digest.update(handle.read())
            digest.update(b"\0")
    return digest.hexdigest()


def test_version_reports_the_package_it_actually_serves(client):
    body = client.get("/version").json()
    expected = os.path.dirname(os.path.abspath(mini_vllm.__file__))
    assert body["package_path"] == expected
    assert body["source_sha256"] == recompute(expected)
    assert len(body["source_sha256"]) == 64


def test_metrics_carries_the_build_identity(client):
    text = client.get("/metrics").text
    lines = [line for line in text.splitlines() if line.startswith("mini_vllm_build_info{")]
    assert len(lines) == 1, "the build identity must be published exactly once"
    assert lines[0].endswith("} 1")
    assert 'package_path="' in lines[0]
    body = client.get("/version").json()
    assert 'source_sha256="%s"' % body["source_sha256"] in lines[0]


def test_the_digest_is_content_and_name_sensitive(tmp_path):
    from mini_vllm.server.api_server import _source_sha256

    src = os.path.dirname(os.path.abspath(mini_vllm.__file__))
    base = tmp_path / "base" / "mini_vllm"
    copy = tmp_path / "copy" / "mini_vllm"
    shutil.copytree(src, base, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(src, copy, ignore=shutil.ignore_patterns("__pycache__"))
    assert _source_sha256(str(base)) == _source_sha256(str(copy))

    with open(copy / "config.py", "a") as handle:
        handle.write("\nSTALE = True\n")
    assert _source_sha256(str(base)) != _source_sha256(str(copy)), (
        "a one-byte edit must move the identity"
    )

    os.rename(copy / "config.py", copy / "config_renamed.py")
    assert _source_sha256(str(base)) != _source_sha256(str(copy)), (
        "the relative path is part of the identity, not just the bytes"
    )

"""Isolate each xdist worker before fixtures load."""

import os
import tempfile
from pathlib import Path

import pytest


@pytest.hookimpl(tryfirst=True)
def pytest_load_initial_conftests(early_config, parser, args):
    worker = os.environ.get("PYTEST_XDIST_WORKER")
    if worker is None:
        return
    if worker not in {"gw0", "gw1"}:
        raise pytest.UsageError("Unexpected xdist worker")
    base = Path(os.environ["CI_XDIST_ROOT"]).resolve() / worker
    temporary, cache = base / "t", base / "c"
    temporary.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    if len(os.fsencode(temporary / "wh-12345678" / "web.sock")) + 1 > 108:
        raise pytest.UsageError("Worker socket path exceeds Linux limit")
    os.environ.update(
        TMPDIR=str(temporary), SQLITE_TMPDIR=str(temporary), XDG_CACHE_HOME=str(cache)
    )
    tempfile.tempdir = str(temporary)
    print(f"CI worker {worker} temporary={temporary} cache={cache}")

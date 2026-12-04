"""Bind xdist worker collections and completion to the full CI inventory."""

import json
import os
from pathlib import Path

import pytest

from scripts.ci_partition_identity import PROPERTY, check_collection
from scripts.ci_partition_worker import (
    pytest_load_initial_conftests as pytest_load_initial_conftests,
)

_WORKERS = []


def pytest_collection_finish(session):
    config = session.config
    if hasattr(config, "workerinput"):
        for item in session.items:
            item.user_properties.append((PROPERTY, item.nodeid))
    elif config.option.collectonly:
        ids = check_collection([item.nodeid for item in session.items])
        with Path(os.environ["CI_XDIST_IDS"]).open("x", encoding="utf-8") as handle:
            json.dump(ids, handle)


def pytest_xdist_node_collection_finished(node, ids):
    with Path(os.environ["CI_XDIST_IDS"]).open(encoding="utf-8") as handle:
        if ids != json.load(handle):
            raise pytest.UsageError("Worker collection differs from manifest")


def pytest_testnodedown(node, error):
    worker, output = node.gateway.id, getattr(node, "workeroutput", {})
    if (
        error is not None
        or output.get("exitstatus") != 0
        or output.get("cov_worker_node_id") != worker
    ):
        raise pytest.UsageError("Worker or coverage did not complete cleanly")
    _WORKERS.append(worker)


def pytest_sessionfinish(session):
    if (
        os.environ.get("CI_XDIST_RUN") == "1"
        and not hasattr(session.config, "workerinput")
        and sorted(_WORKERS) != ["gw0", "gw1"]
    ):
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
        print("CI xdist worker coverage confirmation failed")

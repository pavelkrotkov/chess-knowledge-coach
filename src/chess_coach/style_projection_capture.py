"""Capture a source binding and optional offline report in one read snapshot."""

import os
from types import SimpleNamespace

from .style_projection_budget import Unavailable
from .style_projection_graph import graph_scope
from .style_projection_snapshot import snapshot
from .style_projection_source import external, fingerprint
from .style_projection_view import project


def _identity(path):
    info = os.stat(path)
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def capture(db, learner, budget, *, prepare=False):
    before = _identity(db.path)
    with snapshot(db.connection, budget.deadline, budget=budget) as (connection, _):
        data, environment, engines, graphs = fingerprint(connection, learner, budget)
        report = None
        if prepare:
            from .style_report import style_report

            bounded_db = SimpleNamespace(connection=connection, path=db.path)
            with graph_scope(connection, graphs, budget):
                report = project(style_report(bounded_db, learner, max_games=10))
            if budget.failed:
                raise Unavailable("report source limit")
        if external(connection, engines, budget) != environment:
            raise Unavailable("environment changed")
    if _identity(db.path) != before or (
        budget.row(db.connection.execute("PRAGMA data_version").fetchone())[0]
        != budget.snapshot_version
    ):
        raise Unavailable("database changed")
    binding = {
        "data": data,
        "environment": environment,
        "database": [str(db.path), before[0], before[1]],
    }
    return binding, report, engines, budget.snapshot_version, before

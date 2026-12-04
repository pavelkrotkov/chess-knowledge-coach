"""Render checked private opening contexts while their database remains open."""

import json
import sqlite3
import time
from pathlib import Path

from .opening_context_cli_source import encode, select
from .opening_context_inventory import SECONDS
from .opening_integrated_database import database as open_database
from .tactical_course_budget import PreviewUnavailable
from .tactical_course_deadline import DeadlineConflict, PreviewDeadline


def rendered(root, learner, database, *, choice=None, teaching=False, preference=None):
    if root is None:
        raise ValueError("project root required")
    deadline = time.monotonic() + SECONDS
    try:
        with open_database(root, learner, selected=database) as (db, identity):
            generation = db.connection.execute("PRAGMA data_version").fetchone()[0]
            if database is not None and Path(database).resolve(strict=True) != db.path.resolve(
                strict=True
            ):
                raise ValueError("selected database differs")
            value, state = select(db, root, learner, deadline, choice, teaching, preference)
            return encode(db, root, learner, deadline, identity, generation, choice, value, state)
    except (
        OSError,
        ValueError,
        TypeError,
        TimeoutError,
        sqlite3.Error,
        PreviewUnavailable,
        PreviewDeadline,
        DeadlineConflict,
    ):
        return json.dumps(
            {"status": "unavailable", "reason": "source_or_deadline", "contexts": None}, indent=2
        )


def report(root, learner, database, *, choice=None, teaching=False, preference=None):
    return json.loads(
        rendered(root, learner, database, choice=choice, teaching=teaching, preference=preference)
    )

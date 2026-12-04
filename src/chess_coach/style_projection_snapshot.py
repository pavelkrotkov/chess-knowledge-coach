"""Establish and restore the bounded read-only snapshot."""

import sqlite3
import time
from contextlib import contextmanager

from .style_projection_budget import FIELD_BYTES, Budget, Unavailable
from .style_projection_connection import Connection


@contextmanager
def snapshot(connection, deadline, *, budget=None):
    if connection.in_transaction:
        raise Unavailable("connection in transaction")
    budget = budget if budget is not None else Budget(deadline)
    old_limit = connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, FIELD_BYTES)
    try:
        connection.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
        before = budget.row(connection.execute("PRAGMA data_version").fetchone())[0]
        budget.snapshot_version = before
        connection.execute("BEGIN")
        try:
            yield Connection(connection, budget), budget
            budget.check()
            if budget.failed:
                raise Unavailable("source limit")
        finally:
            connection.rollback()
        if budget.row(connection.execute("PRAGMA data_version").fetchone())[0] != before:
            raise Unavailable("source changed")
        budget.check()
    finally:
        connection.set_progress_handler(None, 0)
        connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, old_limit)

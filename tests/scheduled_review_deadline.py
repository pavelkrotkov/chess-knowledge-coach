"""Exercise lock contention and publication boundaries on isolated databases."""

import sqlite3
import time
from contextlib import closing
from types import SimpleNamespace

from chess_coach import web_capture_plan as plan
from tests.scheduled_review_cases import OWNER, client_for
from tests.scheduled_review_exclusions import pair


def locked(db, patch):
    pair(db, patch)
    conn = db.connection
    # Use a non-default timeout longer than the whole slice. A progress
    # callback alone cannot interrupt an exclusive rollback-journal lock.
    conn.execute("PRAGMA busy_timeout=4321")
    before = plan.version(db)
    with closing(sqlite3.connect(db.path)) as other:
        other.execute("BEGIN EXCLUSIVE")
        started = time.monotonic()
        assert plan.version(db) is None
        assert plan.panel(db, OWNER, before) is None
        assert time.monotonic() - started < plan.SLICE_SECONDS
    assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 4321
    assert not conn.in_transaction
    assert plan.panel(db, OWNER, before)["on_time"] == 1


def caller(db, patch):
    pair(db, patch)
    conn = db.connection
    # A successful read must leave the handler in place. A second attempt
    # with caller-owned work must neither read through it nor roll it back.
    hits = []
    conn.set_progress_handler(lambda: hits.append(True) or 0, 1)
    try:
        before = plan.version(db)
        assert plan.panel(db, OWNER, before)["on_time"] == 1
        conn.execute("BEGIN")
        assert plan.panel(db, OWNER, before) is None
        assert conn.in_transaction
        conn.rollback()
        hits.clear()
        conn.execute("SELECT 1").fetchone()
        assert hits
    finally:
        conn.set_progress_handler(None, 0)


def _expire(db, patch, boundary):
    pair(db, patch)
    read = client_for(db.path)
    clock = SimpleNamespace(monotonic=lambda: 0.0)
    for module in ("web_capture_plan", "opening_queue_budget", "tactical_course_budget"):
        patch.setattr("chess_coach." + module + ".time", clock)
    original = plan.version
    calls = []

    # Expire inside the selected read. Checking only before the SQL or
    # creating a fresh deadline after capture would still publish the pair.
    def advance(database):
        value = original(database)
        calls.append(value)
        if len(calls) == boundary:
            clock.monotonic = lambda: 2.1
        return value

    patch.setattr(plan, "version", advance)
    page = read()
    assert len(calls) == boundary
    assert "Scheduled review timing is temporarily unavailable" in page
    assert "No usable capture source" in page and "/unified/" not in page


def initial_read(db, patch):
    _expire(db, patch, 1)


def final_read(db, patch):
    _expire(db, patch, 2)

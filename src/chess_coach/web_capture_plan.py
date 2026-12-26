"""Compose the capture recommendation and the optional private timing panel."""

import sqlite3
import time
from contextlib import closing
from copy import copy

from flask import current_app, has_request_context, render_template, request

from .learner_identity import normalize_identity
from .opening_queue_budget import BrowserBudget
from .scheduled_review_owned import recheck
from .scheduled_review_sources import Lookups
from .scheduled_review_timing import INVALID
from .scheduled_review_timing import report as timing_report
from .tactical_course_budget import SLICE_SECONDS, PreviewUnavailable
from .web_db import database


def version(db):
    # SQLite does not run progress callbacks while waiting for a file lock.
    # Change only this connection's wait and restore it before capture work.
    conn = db.connection
    try:
        timeout = conn.execute("PRAGMA busy_timeout").fetchone()[0]
        try:
            conn.execute("PRAGMA busy_timeout=0")
            return conn.execute("PRAGMA data_version").fetchone()[0]
        finally:
            conn.execute(f"PRAGMA busy_timeout={int(timeout)}")
    except sqlite3.Error:
        return None


def _reader(db):
    # A progress handler has no getter in sqlite3. Own the connection on
    # which BrowserBudget installs one. Never displace a caller's handler.
    reader = copy(db)
    uri = db.path.absolute().as_uri() + "?mode=ro"
    reader.connection = sqlite3.connect(uri, uri=True, timeout=0)
    reader.connection.row_factory = sqlite3.Row
    return reader


def _read(db, subject, deadline):
    def check():
        if time.monotonic() >= deadline:
            raise PreviewUnavailable("timing deadline reached")

    check()
    with closing(_reader(db)) as reader:
        check()
        budget = BrowserBudget(reader)
        budget.expires = min(budget.expires, deadline)
        points = Lookups(reader, check)
        with budget.publication():
            requested = request.args.getlist("check_first") if has_request_context() else ()
            result = timing_report(points, subject, requested)
            recheck(points)
        budget.check()
    check()
    return result


def _measure(db, subject, before, deadline):
    try:
        if before is None or db.compat32 or db.connection.in_transaction:
            return None
        if normalize_identity(subject):
            return _read(db, subject, deadline)
    except (*INVALID, sqlite3.Error, PreviewUnavailable, RuntimeError):
        return None
    return None


def _publish(db, subject, before, deadline):
    # data_version values are connection-local. Bracket the entire read on
    # the original connection, including the independent reader's lifetime.
    timing = _measure(db, subject, before, deadline)
    after = version(db) if before is not None and time.monotonic() < deadline else None
    changed = after is not None and before != after
    if changed or after is None or time.monotonic() >= deadline:
        timing = None
    return timing, changed


def panel(db, subject, before):
    return _publish(db, subject, before, time.monotonic() + SLICE_SECONDS)[0]


def page():
    from .capture_plan import report

    try:
        db = database()
        subject, corpus = current_app.config["SUBJECT"], current_app.config["CORPUS"]
    except (sqlite3.Error, ValueError, TypeError, KeyError, IndexError):
        return render_template("capture_plan.html", report=None, error=True)
    # Start before the very first version read. Capture retains its original
    # limits and optional harder branch even if timing has already expired.
    deadline = time.monotonic() + SLICE_SECONDS
    before = version(db)
    try:
        result = report(db, subject, corpus)
    except (sqlite3.Error, ValueError, TypeError, KeyError, IndexError):
        result = None
    timing, changed = _publish(db, subject, before, deadline)
    if changed or (subject, corpus) != (
        current_app.config["SUBJECT"],
        current_app.config["CORPUS"],
    ):
        result = timing = None
    return render_template("capture_plan.html", report=result, error=result is None, timing=timing)

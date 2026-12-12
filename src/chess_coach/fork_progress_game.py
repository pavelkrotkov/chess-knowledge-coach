"""Combine verified fork practice and current cached game windows."""

import sqlite3
import time
from contextlib import contextmanager
from datetime import UTC, datetime

from .capture_compare_game import relation
from .fork_game_trend_paths import location
from .fork_game_trend_report import report as game_report
from .fork_miss_store import location as miss_location
from .fork_progress_repeat import example
from .fork_progress_report import SECONDS
from .fork_progress_report import report as practice_report
from .fork_repeat_game import later
from .opening_queue_budget import BrowserBudget
from .opening_study_source import fingerprint
from .style_schedule_budget import BudgetExceeded
from .style_schedule_clock import DEADLINE
from .tactical_course_budget import SLICE_SECONDS, PreviewUnavailable

UNAVAILABLE = (
    OSError,
    sqlite3.Error,
    ValueError,
    TypeError,
    KeyError,
    IndexError,
    AttributeError,
    OverflowError,
    PreviewUnavailable,
    BudgetExceeded,
)


@contextmanager
def _read(budget):
    # The same deadline also bounds PGN parsing and replay between SQL calls.
    token = DEADLINE.set(min(budget.expires, time.monotonic() + SLICE_SECONDS))
    try:
        with budget.publication():
            yield
    finally:
        DEADLINE.reset(token)


def _examples(db, subject, root, budget, cutoff):
    try:
        with _read(budget):
            repeat = example(db, subject, cutoff, budget.check)
    except UNAVAILABLE:
        return None, None
    if not repeat or not repeat["ordered"]:
        return repeat, None
    try:
        with _read(budget):
            paths = [location(db, root), miss_location(db, root)]
            if None in paths:
                return repeat, None
            before = fingerprint(paths)
            games = game_report(db, subject, root, check=budget.check, as_of=cutoff.isoformat())
            turn = later(db, subject, repeat, games, cutoff, budget.check)
            if fingerprint(paths) != before:
                return repeat, None
        return {**repeat, "later": turn}, games
    except UNAVAILABLE:
        # An unavailable example must not erase independent practice or windows.
        return repeat, None


def report(db, subject, corpus, root):
    budget = BrowserBudget(db)
    budget.expires = min(budget.expires, time.monotonic() + SECONDS)
    cutoff = datetime.now(UTC)
    practice = practice_report(db, subject, corpus)
    repeat, games = _examples(db, subject, root, budget, cutoff)
    if games is None:
        games = game_report(db, subject, root)
    if db.connection.execute("PRAGMA data_version").fetchone()[0] != budget.version:
        return {"status": "incomplete", "largest": 0}, None, "source_changed"
    game_ready = bool(
        games
        and not games.get("historical")
        and games.get("comparison")
        and games["comparison"]["qualified"]
    )
    checked_games = {**games, "comparable": game_ready} if games else None
    checked_practice = {
        "status": "comparable" if practice.get("answer_end") else "unavailable",
        "answer_end": practice.get("answer_end"),
    }
    return {**practice, "repeat": repeat}, games, relation(checked_practice, checked_games)

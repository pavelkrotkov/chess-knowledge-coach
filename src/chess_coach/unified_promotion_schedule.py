"""One scheduled canonical promotion per due interval, across both policies."""

from .mastery_time import parse_utc
from .unified_training_canonical_promotion import (
    FORCED_SOURCE,
    SOURCE,
    binding,
    is_forced_source,
    is_source,
)

SOURCES = {SOURCE, FORCED_SOURCE}


def _latest(db, item_id):
    # Enrollments are append-only. Use insertion order, even when two starts
    # share a timestamp. Rehearsals never enter this history.
    return db.connection.execute(
        """SELECT e.attempt_id, s.started_at, c.attempt_id AS receipt
        FROM unified_training_enrollments e JOIN unified_sessions s USING(attempt_id)
        LEFT JOIN unified_training_completions c USING(attempt_id)
        WHERE e.item_id=? ORDER BY e.rowid DESC LIMIT 1""",
        (item_id,),
    ).fetchone()


def _time(value):
    stamp = parse_utc(value)
    if stamp is None:
        raise ValueError("invalid promotion review time")
    return stamp


def _due(db, item_id, started):
    card = db.connection.execute(
        "SELECT due,last_review FROM training_items WHERE id=?", (item_id,)
    ).fetchone()
    available, due = review_window(card, started)
    if not available:
        raise ValueError("promotion review is not due")
    return due


def review_window(card, started):
    """Use the same exact UTC boundary for the offer and locked admission."""
    # A new card is created just after its session starts. Only an actual
    # review establishes the lower bound for the next attempt.
    due = _time(card["due"])
    if card["last_review"] is None:
        return True, None
    if due <= _time(card["last_review"]):
        raise ValueError("promotion review is not due")
    return _time(started) >= due, due


def authorize(db, row, item_id, event=None):
    # Recheck under the caller's write lock. A delayed worker or explicit
    # retry cannot spend a later interval with an earlier attempt.
    latest = _latest(db, item_id)
    if latest is None or latest["attempt_id"] != row["attempt_id"] or latest["receipt"]:
        raise ValueError("promotion attempt is no longer current")
    _due(db, item_id, row["started_at"])
    if event is not None and _time(event["created_at"]) < _time(row["started_at"]):
        raise ValueError("promotion answer precedes enrollment")


def reopen(db, row):
    from .unified_session_events import show

    if not (is_source(row) or is_forced_source(row)):
        return None
    item = binding(db, row, forced=is_forced_source(row))
    if item is None:
        raise ValueError("promotion training item changed")
    state = show(db, row["attempt_id"], row["subject"])
    if state["learning"]["state"] not in {"completed", "unresolved"}:
        authorize(db, row, item["item_id"])
    return state


def admit(db, row, item_id):
    from .plan_promotion_catalog import collection
    from .unified_session_state import session_row

    collection(db)
    due = _due(db, item_id, row["started_at"])
    previous = _latest(db, item_id)
    if previous is None or previous["receipt"]:
        return None
    if due and _time(previous["started_at"]) < due:
        return None
    # A normalized owner in source_ref does not grant access to a different
    # session spelling. Load the exact owner and revalidate the saved proof.
    saved = session_row(db, previous["attempt_id"], row["subject"])
    if saved["snapshot_hash"] != row["snapshot_hash"]:
        raise ValueError("promotion source changed")
    state = reopen(db, saved)
    if state is None:
        raise ValueError("promotion policy changed")
    if state["learning"]["state"] == "unresolved":
        return None
    return state

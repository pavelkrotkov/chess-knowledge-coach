"""Choose one optional canonical promotion practice without writing progress."""

import sqlite3

from .learner_identity import normalize_identity
from .objective_promotion_contract import FORCE, NOW
from .opening_queue_budget import BrowserBudget
from .plan_promotion_catalog import VERSION, collection
from .plan_promotion_history import completed
from .unified_promotion_schedule import review_window
from .unified_session_state import now
from .unified_source_current import snapshot_hash
from .unified_sources import resolve_source
from .unified_training_canonical_promotion import FORCED_SOURCE, SOURCE
from .unified_training_item import source_ref

IMMEDIATE = {
    "white": ("direct-white", "capture-white", "stalemate-white"),
    "black": ("direct-black", "capture-black", "stalemate-black"),
}


def _next(done):
    for color in ("white", "black"):
        if not any(key in done for key in IMMEDIATE[color]):
            return "direct-" + color, color, NOW
    for color in ("white", "black"):
        if "forced-" + color not in done:
            return "forced-" + color, color, FORCE
    return None


def recommendation(db, subject):
    try:
        with BrowserBudget(db).scope(snapshot=True):
            tasks = collection(db)
            chosen = _next(completed(db, subject, [item["task_id"] for item in tasks]))
            if chosen is None:
                return {"status": "complete"}
            key, color, objective = chosen
            source = resolve_source(db, "public", VERSION, key, subject=subject)
            if (source["learner_color"], source["objective"]) != (color, objective):
                raise ValueError("canonical promotion task changed")
            return {
                "status": "ready",
                "version": VERSION,
                "key": key,
                "color": color,
                "objective": objective,
                **_schedule(db, subject, key, source),
            }
    except Exception:
        return {"status": "unavailable"}


def _schedule(db, subject, key, source):
    if db.compat32:
        return {"learning_available": False}
    # Use the same unique key as enrollment. Reading a recommendation must
    # never create a card or depend on an unrelated attempt or rehearsal.
    try:
        if not normalize_identity(subject):
            raise ValueError("missing learner")
        policy = FORCED_SOURCE if source["objective"] == FORCE else SOURCE
        ref = source_ref(subject, VERSION, key, snapshot_hash(source))
        card = db.connection.execute(
            """SELECT due,last_review FROM training_items WHERE source_type=?
            AND source_ref=? AND skill='promotion' AND operation='execute'""",
            (policy, ref),
        ).fetchone()
        return review_offer(card) if card is not None else {"learning_available": True}
    except (ValueError, sqlite3.Error):
        return {"learning_available": False, "schedule_unknown": True}


def review_offer(card):
    """Describe a bound card at request time, independent of past receipts."""
    available, due = review_window(card, now())
    if available:
        return {"learning_available": True}
    return {
        "learning_available": False,
        "review_due": due.replace(tzinfo=None).isoformat(sep=" "),
    }

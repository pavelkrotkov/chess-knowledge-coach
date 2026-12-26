"""Guard browser turns and retry offers for scheduled promotions."""

import secrets
import sqlite3

from .objective_promotion_contract import FORCE
from .opening_queue_budget import BrowserBudget
from .plan_promotion import review_offer
from .plan_promotion_catalog import VERSION
from .tactical_course_budget import PreviewUnavailable
from .unified_promotion_schedule import authorize
from .unified_session_state import session_row
from .unified_training_canonical_promotion import binding, is_forced_source, is_source
from .unified_training_dispatch import policy


def browser_event(state):
    token = secrets.token_urlsafe(24)
    if state["source_version"] == VERSION and state["objective"] == FORCE and state.get("learning"):
        # A king move may be legal on both boards. A stale root form must
        # never turn into an incorrect final answer after verification.
        turn = "reply" if state.get("promotion_continuation") else "root"
        return f"promotion:{turn}:{token}"
    return token


def before_event(db, row, event_id):
    if db.compat32 or not (is_source(row) or is_forced_source(row)):
        return
    enrolled = db.connection.execute(
        "SELECT item_id FROM unified_training_enrollments WHERE attempt_id=?", (row["attempt_id"],)
    ).fetchone()
    if enrolled is None:
        return
    item = binding(db, row, forced=is_forced_source(row))
    if item is None:
        raise ValueError("promotion training item changed")
    authorize(db, row, item["item_id"])
    if event_id.startswith("promotion:root:") and row["status"] != "active":
        raise ValueError("promotion turn changed")


def retry_offer(db, subject, state):
    """An assisted receipt records the old due time. Only the card can offer a retry."""
    receipt = state.get("learning") or {}
    if (
        state["source_type"] != "public"
        or state["source_version"] != VERSION
        or receipt.get("state") != "completed"
        or receipt.get("evidence_id") is not None
    ):
        return None
    try:
        with BrowserBudget(db).scope(snapshot=True):
            row = session_row(db, state["attempt_id"], subject)
            return review_offer(_retry_card(db, row, receipt))
    except (ValueError, PreviewUnavailable, sqlite3.Error):
        return {"learning_available": False, "schedule_unknown": True}


def _retry_card(db, row, receipt):
    # The enrollment must still bind this owner, policy and source snapshot.
    # Never fall back to a new card when replaying an old result.
    item = binding(db, row, forced=is_forced_source(row))
    if item is None or item["item_id"] != receipt.get("item_id"):
        raise ValueError("promotion training item changed")
    expected = policy(row)
    if (
        expected is None
        or receipt.get("policy_version") != expected.POLICY
        or receipt.get("assistance") != "assisted"
    ):
        raise ValueError("promotion policy changed")
    return item

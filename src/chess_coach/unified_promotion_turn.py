"""Keep the two browser turns of a scheduled promotion distinct."""

import secrets

from .objective_promotion_contract import FORCE
from .plan_promotion_catalog import VERSION
from .unified_promotion_schedule import authorize
from .unified_training_canonical_promotion import binding, is_forced_source, is_source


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

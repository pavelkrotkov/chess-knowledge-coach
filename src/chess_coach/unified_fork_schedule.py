"""Authorize scheduled execution only. All mutations already hold BEGIN IMMEDIATE."""

import sqlite3

from .objective_fork_contract import is_miss_source
from .unified_fork_history import ScheduledElsewhere, history
from .unified_fork_receipt import timestamp
from .unified_session_state import now, view
from .unified_training_owned_fork import binding


class ForkUnavailable(ValueError):
    """Safe scheduling guidance for the exact learner."""


RECONCILE = "Fork history is incomplete or overlaps. Ask for reconciliation before retrying."
NOT_DUE = "This fork is not due. Return to the plan when the next review is due."


def inspect_card(db, item_id, *, start=None, as_of=None, grading=False):
    try:
        card = db.connection.execute(
            "SELECT * FROM training_items WHERE id=?", (item_id,)
        ).fetchone()
        active, previous = history(db, card, creating=start is not None, grading=grading)
        due = timestamp(card["due"])
        current = as_of if as_of is not None else timestamp(now())
        if active and active[2] < due:
            raise ValueError("attempt opened early")
        opened = timestamp(start) if start else current
    except ScheduledElsewhere as error:
        raise ForkUnavailable(str(error)) from None
    except TimeoutError:
        raise ForkUnavailable("Fork history check timed out. Refresh and retry.") from None
    except (ValueError, TypeError, AttributeError, KeyError, IndexError, sqlite3.Error):
        raise ForkUnavailable(RECONCILE) from None
    _check_due(due, current, opened, previous)
    return active


def _check_due(due, current, opened, previous):
    # A new item's initial due is assigned just after session creation.
    # For repeat reviews the session itself must already have been due.
    if due > current or (previous and opened < due):
        raise ForkUnavailable(NOT_DUE)
    if previous and opened <= previous.saved:
        raise ForkUnavailable("The prior grade just settled. Refresh the plan and retry.")


def reopen(db, row):
    # Reusing an attempt ID must not bypass the checks for fresh starts.
    item = binding(db, row)
    if item is None:
        raise ForkUnavailable(RECONCILE)
    return admit(db, row, item["item_id"], created=False)


def admit(db, row, item_id, *, created):
    active = inspect_card(db, item_id, start=row["started_at"] if created else None)
    if not active:
        if not created:
            raise ForkUnavailable("This attempt ended. Return to the plan for the next due review.")
        return None
    original, action, _ = active
    # Enrollment identity is canonical. The session capability also
    # requires the exact subject spelling, including for CLI resumption.
    if original["subject"] != row["subject"]:
        raise ForkUnavailable("Reopen the scheduled fork with the original learner spelling.")
    if not created and original["attempt_id"] != row["attempt_id"]:
        raise ForkUnavailable("Return to the plan to reopen the current fork.")
    return {**view(original), "scheduled_action": action}


def authorize(db, row, action, grading=False):
    item = binding(db, row)
    if not item:
        raise ForkUnavailable(RECONCILE)
    active = inspect_card(db, item["item_id"], grading=grading)
    if not active or (active[0]["attempt_id"], active[1]) != (row["attempt_id"], action):
        raise ForkUnavailable("Return to the plan to reopen the current fork.")


def before_event(db, row):
    # Rehearsals have no enrollment and never compete for the card.
    if db.compat32 or not is_miss_source(row):
        return
    if db.connection.execute(
        "SELECT 1 FROM unified_training_enrollments WHERE attempt_id=?", (row["attempt_id"],)
    ).fetchone():
        authorize(db, row, "resume")

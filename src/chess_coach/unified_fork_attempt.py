"""Distinguish open execution attempts from immutable outcomes."""

from datetime import datetime
from typing import NamedTuple

from .fork_history_result import details
from .mate_assessment_events import replay
from .unified_fork_learning_events import answer
from .unified_fork_receipt import checked, timestamp
from .unified_training_owned_fork import binding


class Grade(NamedTuple):
    started: datetime
    reviewed: datetime
    saved: datetime
    due: datetime


def _terminal(db, row, enrolled, receipt):
    request = db.connection.execute(
        """SELECT q.event_id,q.requested_at,r.completed_at FROM objective_requests q
        LEFT JOIN objective_results r USING(attempt_id,event_id) WHERE q.attempt_id=? LIMIT 2""",
        (row["attempt_id"],),
    ).fetchall()
    # A checked receipt already replays the complete history through proof().
    # Unsettled attempts need the same event consistency check here.
    if receipt is None:
        replay(db, row)
    if not request and row["status"] == "active":
        return "resume", None, None
    if len(request) != 1:
        raise ValueError("ambiguous fork requests")
    return _result(db, row, enrolled, request[0], receipt)


def _result(db, row, enrolled, request, receipt):
    # A request alone can still publish. Only a bound durable unresolved
    # result releases this enrollment without a learning receipt.
    event = answer(db, row, request["event_id"])
    requested = timestamp(request["requested_at"])
    if not enrolled <= timestamp(event["created_at"]) <= requested:
        raise ValueError("fork request out of order")
    if receipt is not None:
        completed = timestamp(request["completed_at"])
        if completed < requested:
            raise ValueError("fork result predates request")
        return "settled", event, completed
    return _unsettled(db, row, request, requested, event)


def _unsettled(db, row, request, requested, event):
    status, _ = details(db, row, check=None)
    if status == "pending":
        return "wait", event, None
    completed = timestamp(request["completed_at"])
    if status not in {"correct", "incorrect", "unresolved"} or completed < requested:
        raise ValueError("invalid fork result")
    return ("retry" if status == "unresolved" else "recover"), event, completed


def classify(db, enrollment):
    row = db.connection.execute(
        "SELECT * FROM unified_sessions WHERE attempt_id=?", (enrollment["attempt_id"],)
    ).fetchone()
    if row is None or binding(db, row) is None:
        raise ValueError("fork enrollment changed")
    started = timestamp(row["started_at"])
    enrolled = timestamp(enrollment["created_at"])
    if started > enrolled:
        raise ValueError("invalid fork enrollment")
    receipt = db.connection.execute(
        "SELECT * FROM unified_training_completions WHERE attempt_id=?", (row["attempt_id"],)
    ).fetchone()
    action, event, completed = _terminal(db, row, enrolled, receipt)
    if not receipt:
        return None, None if action == "retry" else (row, action, enrolled)
    return _settled(db, row, enrollment["item_id"], receipt, action, event, completed), None


def _settled(db, row, item_id, receipt, action, event, completed):
    # Session finished_at precedes the immutable move, and raw status can
    # still say needs_verification even after the schedule advanced.
    if action != "settled" or receipt["event_id"] != event["event_id"]:
        raise ValueError("fork receipt does not match answer")
    saved = timestamp(receipt["created_at"])
    if saved < completed:
        raise ValueError("fork completion out of order")
    result = checked(db, row, item_id, receipt)
    if result["rating"] is None:
        return None
    reviewed = timestamp(event["created_at"])
    return Grade(timestamp(row["started_at"]), reviewed, saved, timestamp(result["due"]))

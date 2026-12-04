"""Attach the shared target snapshot and legacy fork nomination."""

import sqlite3

from .opening_branch_targets import prepare as targets
from .opening_fork_nomination import nomination
from .tactical_course_budget import PreviewUnavailable
from .tactical_course_deadline import PreviewDeadline


def attach(db, root, learner, result):
    confirm = result["_budget"].check
    checked_items = None
    try:
        result["branch_targets"], confirm, checked_items = targets(db, root, learner, result)
    except (
        sqlite3.Error,
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        TimeoutError,
        PreviewUnavailable,
        PreviewDeadline,
    ):
        result["branch_targets"] = {"status": "withheld", "reason": "source_or_deadline"}
        result["fork_nomination"] = {"status": "withheld", "reason": "source_or_deadline"}
        return confirm
    result["fork_nomination"] = nomination(
        db, root, learner, result, shared=True, checked_items=checked_items
    )
    return confirm

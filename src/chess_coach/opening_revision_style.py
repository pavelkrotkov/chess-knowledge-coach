"""Read current prepared owned style alongside checked public center sources."""

import sqlite3
import time

from .fact_fingerprint import canonical, digest
from .opening_revision_inputs import center
from .style_projection_read import read as projection_read
from .style_schedule_budget import BudgetExceeded
from .tactical_course_budget import PreviewUnavailable
from .tactical_course_deadline import PreviewDeadline

ERRORS = (
    OSError,
    ValueError,
    TypeError,
    KeyError,
    IndexError,
    sqlite3.Error,
    TimeoutError,
    BudgetExceeded,
    PreviewUnavailable,
    PreviewDeadline,
)


def inputs(db, root, learner, report, decision, moves, nominal):
    budget = report["_budget"]
    deadline = min(budget.expires, time.monotonic() + 12)
    projection = projection_read(root, learner, database=db.path, deadline=deadline)
    report["_style_confirmation"] = (budget.expires, projection)
    if projection is None:
        report["_owned_projection"] = {"status": "unavailable"}
    else:
        profile = projection["profile"]
        report["_owned_projection"] = {
            "status": "prepared",
            "version": projection["version"],
            "prepared_at": projection["prepared_at"],
            "scope": projection["scope"],
            "limits": projection["limits"],
            "content_sha256": digest(canonical(projection)),
            "dimensions": profile["dimensions"],
            "outcome_context": profile["outcome_context"],
            "coverage": profile["coverage"],
        }
    try:
        if projection is None:
            raise ValueError("owned projection unavailable")
        owned, public, index = center(
            db, root, learner, decision, moves, nominal, budget, projection["profile"]
        )
    except ERRORS:
        owned, public, index = {"status": "unavailable"}, {}, None
    return owned, public, index

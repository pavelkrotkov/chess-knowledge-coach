"""Attach bounded source evidence and preparation to admitted choices."""

import sqlite3

from .opening_preparation import report as preparation
from .opening_preparation_history import sampled
from .opening_revision_development import development
from .opening_revision_rank import fit
from .opening_revision_style import inputs as style_inputs
from .style_schedule_budget import BudgetExceeded, history_budget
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


def inventory(db, root, learner, decision, row, budget, sample):
    try:
        _, _, _, result = preparation(
            db,
            root,
            learner,
            decision["game_id"],
            decision["position_id"],
            row["choice"]["uci"],
            deadline=budget.expires,
            sample=sample,
        )
        return result
    except ERRORS:
        return {"status": "unknown", "reason": "preparation_unavailable"}


def annotate(db, root, learner, report, decision, rows):
    budget = report["_budget"]
    eligible = [row for row in rows if row["admission"]["status"] == "eligible"]
    moves = [decision["played_uci"], *(row["choice"]["uci"] for row in eligible)]
    nominal = report["branch_targets"]["nominal_control"]
    owned, public, index = style_inputs(db, root, learner, report, decision, moves, nominal)
    sample = _sample(db, learner, decision["color"], budget)
    for row in eligible:
        row["fit"] = fit(decision, row, owned, public, nominal)
        row["development"] = development(db, root, learner, report, row)
        row["preparation"] = (
            inventory(db, root, learner, decision, row, budget, sample)
            if sample is not None
            else {"status": "unknown", "reason": "history_unavailable"}
        )
    return owned, public, index


def _sample(db, learner, color, budget):
    try:
        with budget.scope(snapshot=False), history_budget(deadline=budget.expires):
            return sampled(db, learner, color, partial=True)
    except ERRORS:
        return None

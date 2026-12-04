"""Select a source-checked target as an ungraded new-line experiment."""

import sqlite3

from .opening_revision_priority import choose
from .opening_revision_targets import candidate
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


def development(db, root, learner, report, row):
    try:
        targets = candidate(db, root, learner, report, row["choice"]["uci"])
    except ERRORS:
        return {"status": "unknown", "reason": "current_candidate_source_unavailable"}
    result = choose(targets)
    if result["status"] == "unknown":
        _compact(targets)
        return result
    result.update(
        selection=row["choice"]["uci"],
        basis="verified_targeted_experiment",
        comparative_value="unknown",
    )
    material = targets[result["selected_indices"][0]]["material"]
    if material and "detail" in material:
        result["source"] = material["detail"]
    _compact(targets)
    return result


def _compact(targets):
    for item in targets:
        if item["material"] is not None:
            item["material"].pop("detail", None)

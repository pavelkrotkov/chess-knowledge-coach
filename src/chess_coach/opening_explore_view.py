"""Build the selected read-only repeated-branch view under one budget."""

import sqlite3

from .opening_branch_targets import prepare as targets
from .opening_explore import explore
from .opening_explore_enrich import enrich
from .opening_fork_nomination import nomination
from .tactical_course_budget import PreviewUnavailable
from .tactical_course_deadline import PreviewDeadline


def report(db, root, learner, *, fork=False, revision=False, deadline=None, render=None):
    revision = revision or fork == "revision"
    options = {"deadline": deadline} if deadline is not None else {}
    result = explore(db, learner, **options)
    if fork in (True, "1", "revision") or revision:
        confirm = _fork_targets(db, root, learner, result)
        if revision:
            from .opening_revision_judgments import judgments

            result["revision_judgments"] = judgments(db, root, learner, result)
    else:
        enrich(db, root, learner, result)
        return render(result) if render is not None else result
    output = render(result) if render is not None else result
    confirm()
    return output


def _fork_targets(db, root, learner, result):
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

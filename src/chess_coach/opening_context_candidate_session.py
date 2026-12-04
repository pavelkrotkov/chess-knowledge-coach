"""Read exact scoped owned and public target opportunities."""

import sqlite3
from copy import deepcopy
from functools import partial

from .opening_branch_target_binding import admit, confirm
from .opening_branch_targets_public import read
from .opening_context_reference import referenced_examples
from .opening_integrated_public_capture import Capture
from .opening_integrated_public_session import Session
from .opening_revision_target_values import describe
from .style_schedule_budget import BudgetExceeded
from .tactical_course_budget import PreviewUnavailable
from .tactical_course_deadline import PreviewDeadline
from .tactical_study_path import planning

ERRORS = (
    PreviewUnavailable,
    PreviewDeadline,
    BudgetExceeded,
    TimeoutError,
    OSError,
    sqlite3.Error,
    ValueError,
    TypeError,
    KeyError,
    IndexError,
    AttributeError,
)


def _candidate(db, learner, scope, item, budget, owned, nominal):
    shared = budget._context816
    exemplar = scope.occurrences[0]
    directory, _ = planning(shared["root"], learner)
    capture = Capture(db, directory)
    shared["finite_checks"].append(partial(capture.check, budget.check))
    try:
        session = Session(
            db,
            shared["root"],
            learner,
            exemplar.game_id,
            exemplar.position_id,
            item["uci"],
            budget.expires,
            finite_capture=capture,
        )
    except ERRORS:
        if any(value is None for value in capture.sources[:3]):
            capture.state = "missing_required"
        else:
            capture.poisoned = True
        raise
    current = admit(db, learner, scope, session, "candidate", budget)
    shared["confirmations"].append(
        partial(confirm, db, learner, scope, session, "candidate", budget)
    )
    if current["control"] != nominal:
        raise ValueError("candidate control changed")
    targets = deepcopy(owned["targets"])
    read(session, targets, budget, branch="candidate", incomplete=owned["incomplete"])
    source = {
        "game_id": session.game_id,
        "position_id": session.position_id,
        "actual_ply": current["ply"],
        "actual_move": current["source"]["played"],
        "candidate": item["uci"],
        "history_fingerprint": current["source"]["history_fingerprint"],
        "index_sha256": current["index_sha256"],
        "reference": current["reference"],
        "control": current["control"],
        "authority": "prepared_family_session",
    }
    described = describe(session, targets, "alternative")
    return referenced_examples(targets, described), source

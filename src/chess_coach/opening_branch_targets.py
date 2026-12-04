"""Join checked later owned observations with current public branch demand."""

import time
from functools import partial

from .opening_branch_scope import exact
from .opening_branch_scope_current import recheck
from .opening_branch_target_binding import admit, confirm
from .opening_branch_targets_owned import collect
from .opening_branch_targets_public import read
from .opening_branch_targets_value import value
from .opening_explore import TOTAL_SECONDS
from .opening_integrated_public_session import Session


def snapshot(db, learner, scope, session, budget, *, branch="played"):
    """Consume a revalidated cohort and one exact source-bound public session."""
    budget.expires = min(budget.expires, time.monotonic() + TOTAL_SECONDS)
    scope, selection = recheck(db, learner, scope, budget)
    result, confirmation, _fork_items = _joined(
        db, learner, scope, session, budget, branch, selection
    )
    return result, confirmation


def _joined(db, learner, scope, session, budget, branch, selection):
    bound = admit(db, learner, scope, session, branch, budget)
    owned, fork_items = collect(db, learner, scope, bound["control"], budget)
    if selection is not None and selection.partial:
        owned["incomplete"] = True
        owned["unknown"]["partial Explorer selection"] = 1
    public = read(session, owned["targets"], budget, branch=branch, incomplete=owned["incomplete"])
    result = value(scope, session, branch, bound, owned, public, selection)

    return result, partial(confirm, db, learner, scope, session, branch, budget), fork_items


def prepare(db, root, learner, report):
    """Create a current-branch session and a final confirmation callback."""
    budget, branch = report["_budget"], report.get("branch")
    if branch is None:
        return {"status": "withheld", "reason": "repeated_branch_unavailable"}, budget.check, None
    selection = report.get("_target_selection")
    if selection is None:
        raise ValueError("canonical opening cohort unavailable")
    scope = exact(db, learner, branch, budget, selection=selection)
    exemplar = branch["exemplar"]
    alternatives = exemplar["catalog"]["items"]
    if not alternatives:
        return (
            {"status": "withheld", "reason": "catalog_alternative_unavailable"},
            budget.check,
            None,
        )
    session = Session(
        db,
        root,
        learner,
        exemplar["game_id"],
        exemplar["position_id"],
        alternatives[0]["uci"],
        budget.expires,
    )
    report["_target_scope"] = scope
    report["_target_session"] = session
    return _joined(db, learner, scope, session, budget, "played", selection)

"""Reuse one checked owned target cohort with exact candidate public sessions."""

from copy import deepcopy
from functools import partial

from .opening_branch_target_binding import admit, confirm
from .opening_branch_targets_public import read
from .opening_integrated_public_session import Session
from .opening_revision_target_values import describe


def reference(report):
    session = report.get("_target_session")
    owned = report.get("branch_targets", {}).get("owned")
    if session is None or not isinstance(owned, dict):
        return []
    result = describe(session, owned["targets"], "played")
    for item in result:
        if item["material"] is not None:
            item["material"].pop("detail", None)
    return result


def candidate(db, root, learner, report, move):
    scope = report["_target_scope"]
    budget = report["_budget"]
    source = report["branch_targets"]["owned"]
    exemplar = report["branch"]["exemplar"]
    session = Session(
        db, root, learner, exemplar["game_id"], exemplar["position_id"], move, budget.expires
    )
    identity = admit(db, learner, scope, session, "candidate", budget)
    if identity["control"] != report["branch_targets"]["nominal_control"]:
        raise ValueError("candidate control changed")
    report.setdefault("_candidate_confirms", []).append(
        partial(confirm, db, learner, scope, session, "candidate", budget)
    )
    targets = deepcopy(source["targets"])
    read(session, targets, budget, branch="candidate", incomplete=source["incomplete"])
    return describe(session, targets, "alternative")

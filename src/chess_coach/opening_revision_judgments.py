"""Join current bounded admission, conditional fit and proved practice evidence."""

from .opening_revision_candidates import initial
from .opening_revision_current import confirm
from .opening_revision_detail import ERRORS, annotate
from .opening_revision_inputs import comparisons
from .opening_revision_rank import selected
from .opening_revision_targets import reference


def judgments(db, root, learner, report):
    nomination = report.get("fork_nomination", {})
    owned_targets = report.get("branch_targets", {}).get("owned")
    if not report.get("branch") or not isinstance(owned_targets, dict):
        return {"status": "withheld", "reason": "current_fork_nomination_unavailable"}
    if not owned_targets["targets"] and nomination.get("status") not in {
        "supported",
        "provisional",
    }:
        return {"status": "withheld", "reason": "current_fork_nomination_unavailable"}
    decision = {**report["branch"]["exemplar"], "color": report["branch"]["color"]}
    budget = report["_budget"]
    reference_targets = []
    try:
        reference_targets = reference(report)
        states = comparisons(db, root, learner, decision, budget)
        rows = initial(decision, states)
        if sum(row["admission"]["status"] == "eligible" for row in rows) < 2:
            return {
                "status": "withheld",
                "reason": "fewer_than_two_admitted_alternatives",
                "alternatives": rows,
                "reference_targets": reference_targets,
                "reference_role": "not_an_alternative_experiment",
                "rationale": "The reference opportunity remains separate from unadmitted new-line experiments.",
            }
        owned, public, index = annotate(db, root, learner, report, decision, rows)
        confirm(db, root, learner, report, nomination, decision, rows, states, index)
        report["_revision_confirmation"] = (nomination, decision, rows, states, index)
        return {
            "status": "checked",
            "alternatives": rows,
            "reference_targets": reference_targets,
            "reference_role": "not_an_alternative_experiment",
            "nominal_control": report["branch_targets"]["nominal_control"],
            "rationale": "Known reference opportunities and eligible new-line experiments are separate; comparative developmental value is unranked.",
            "owned_style": owned,
            "owned_projection": report["_owned_projection"],
            "public_style": public,
            "fit": selected(rows, "fit"),
            "development": selected(rows, "development"),
        }
    except ERRORS:
        return {
            "status": "withheld",
            "reason": "source_or_deadline",
            "reference_targets": reference_targets,
            "reference_role": "not_an_alternative_experiment",
            "rationale": "The reference opportunity remains separate from unavailable comparisons.",
        }

"""Collect checked candidate targets under one shared request."""

from .opening_branch_scope_types import Scope
from .opening_context_candidate_session import ERRORS as ERRORS
from .opening_context_candidate_session import _candidate
from .opening_context_development_owned import collect


def _targets(db, learner, color, group, budget, incomplete):
    shared = budget._context816
    key = color, group["parent"], tuple(group["path"])
    occurrences = shared["occurrences"].get(key, [])
    if not occurrences or shared["account"] is None:
        raise ValueError("early parent cohort unavailable")
    scope = Scope("early_parent_context", color, group["parent"], "", tuple(occurrences), key[2])
    owned, nominal = collect(db, learner, scope, budget, shared["account"])
    if incomplete:
        owned["incomplete"] = True
    results, sources = {}, {}
    for item in group["items"]:
        if group["fit"]["choices"].get(item["uci"]) != "admitted":
            continue
        budget.check()
        previous = len(shared["finite_checks"])
        try:
            results[item["uci"]], sources[item["uci"]] = _candidate(
                db, learner, scope, item, budget, owned, nominal
            )
        except ERRORS:
            budget.check()
            if len(shared["finite_checks"]) == previous:
                shared["finite_unavailable"] = True
            results[item["uci"]] = []
    return results, sources, owned, scope

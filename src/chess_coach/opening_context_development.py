"""Compare scoped qualified targets under one shared request."""

from .opening_context_candidate import ERRORS, _targets
from .opening_context_development_decision import decide
from .opening_context_development_partition import partition


def assess(db, learner, color, games, group, budget, incomplete, owned_cache):
    eligibility = group["fit"]["choices"]
    if sum(value == "admitted" for value in eligibility.values()) < 2:
        return _insufficient(eligibility)
    try:
        candidates, sources, owned, scope = _targets(db, learner, color, group, budget, incomplete)
        result = partition(group["items"], eligibility, candidates, color, owned)
        result.update(
            owned=owned,
            scope=scope.kind,
            candidate_sources=sources,
            scope_binding={
                "parent": scope.parent,
                "path": list(scope.path),
                "occurrences": [vars(item) for item in scope.occurrences],
            },
        )
        return decide(result, group, budget._context816.get("preference"))
    except ERRORS:
        budget.check()
        return {"status": "withheld", "reason": "evidence_unavailable", "eligible": []}


def _insufficient(eligibility):
    return {
        "status": "withheld",
        "reason": "fewer_than_two_admitted",
        "eligible": [],
        "rejected": [move for move, reason in eligibility.items() if reason == "materially_worse"],
        "unknown": [
            {"move": move, "reason": "not_assessed" if reason == "admitted" else reason}
            for move, reason in eligibility.items()
            if reason != "materially_worse"
        ],
    }

"""Bind one Explorer selection to its original request and generation."""

from .fact_fingerprint import canonical, digest
from .opening_branch_occurrence import checked
from .opening_branch_scope_types import Selection


def _identity(branch):
    exemplar = branch["exemplar"]
    move = exemplar["played_uci"]
    selected = tuple(
        (item["game_id"], item["position_id"], item["game_key"], item["ply"], item["played_uci"])
        for item in branch["games"]
        if item["played_uci"] == move
    )
    return (
        branch["color"],
        branch["position"],
        move,
        exemplar["game_id"],
        exemplar["position_id"],
        selected,
    )


def capture(db, learner, report):
    branch = report["branch"]
    if branch is None:
        return None
    budget = report["_budget"]
    coverage = {
        name: report[name]
        for name in (
            "sample",
            "coverage",
            "scanned",
            "nominations",
            "groups_checked",
            "occurrences_checked",
            "duplicates",
            "unavailable",
            "deferred",
            "partial",
        )
    }
    move = branch["exemplar"]["played_uci"]
    occurrences = tuple(
        checked(item, report["_target_histories"])
        for item in branch["games"]
        if item["played_uci"] == move
    )
    return Selection(
        db.connection,
        budget,
        learner,
        budget.version,
        _identity(branch),
        digest(canonical(coverage)),
        report["partial"],
        occurrences,
    )


def check(db, learner, branch, budget, selection=None):
    if selection is None:
        from .opening_explore import explore

        current = explore(db, learner, deadline=budget.expires, _budget=budget)
        selection = current["_target_selection"]
    if not isinstance(selection, Selection):
        raise ValueError("canonical opening cohort unavailable")
    if (
        selection.connection is not db.connection
        or selection.budget is not budget
        or selection.learner != learner
        or selection.version != budget.version
        or selection.identity != _identity(branch)
    ):
        raise ValueError("canonical opening cohort changed")
    budget.check()
    return selection

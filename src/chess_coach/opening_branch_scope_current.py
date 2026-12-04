"""Revalidate closed occurrence scopes before publishing."""

from .opening_branch_canonical import check as canonical_check
from .opening_branch_scope import exact
from .opening_branch_scope_types import Scope


def recheck(db, learner, scope, budget):
    """Reject invented scope tags and revalidate every claimed occurrence."""
    if not isinstance(scope, Scope):
        raise ValueError("target scope unavailable")
    if scope.kind == "early_parent_context":
        from .opening_branch_early_scope import early

        items = [dict(game_id=x.game_id, position_id=x.position_id) for x in scope.occurrences]
        current = early(db, learner, scope.color, scope.parent, scope.path, items, budget)
    elif scope.kind == "exact_branch_occurrences":
        branch = _branch(scope)
        selection = canonical_check(db, learner, branch, budget)
        current = exact(db, learner, branch, budget, selection=selection)
    else:
        raise ValueError("target scope unavailable")
    if current != scope:
        raise ValueError("target scope changed")
    return current, selection if scope.kind == "exact_branch_occurrences" else None


def _branch(scope):
    items = [
        dict(
            game_id=x.game_id,
            position_id=x.position_id,
            game_key=x.game_key,
            played_at=x.played_at,
            played_uci=x.move,
            ply=x.ply,
        )
        for x in scope.occurrences
    ]
    exemplar = next(
        (item for item in items if item["position_id"] == scope.exemplar_position), None
    )
    if exemplar is None:
        raise ValueError("target exemplar unavailable")
    return dict(color=scope.color, position=scope.parent, exemplar=exemplar, games=items)

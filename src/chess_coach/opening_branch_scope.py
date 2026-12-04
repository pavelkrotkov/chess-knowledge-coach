"""Build exact scopes from the actual request-local Explorer selection."""

from .opening_branch_canonical import check as canonical_check
from .opening_branch_scope_types import Scope


def exact(db, learner, branch, budget, *, selection=None):
    """Require the selected cohort and original bounded Explorer request."""
    selection = canonical_check(db, learner, branch, budget, selection)
    color, parent, move, _game, exemplar, _selected = selection.identity
    if not 2 <= len(selection.occurrences) <= 3:
        raise ValueError("repeated branch unavailable")
    return Scope(
        "exact_branch_occurrences",
        color,
        parent,
        move,
        selection.occurrences,
        (),
        exemplar,
    )

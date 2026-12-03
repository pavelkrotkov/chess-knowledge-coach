"""Validate the independently sourced early-parent cohort."""

import time

from .opening_branch_early_cohort import sample_cohort
from .opening_branch_early_occurrence import checked
from .opening_branch_scope_types import Scope
from .opening_context_game import TURNS
from .opening_explore import TOTAL_SECONDS


def early(db, learner, color, parent, path, candidates, budget):
    """Bind actual games to a parent without claiming an unseen move was played."""
    budget.expires = min(budget.expires, time.monotonic() + TOTAL_SECONDS)
    if color not in TURNS or not 1 <= len(candidates) <= 8:
        raise ValueError("early context unavailable")
    eligible = sample_cohort(db, learner, color, parent, path, candidates, budget)
    result, identities = [], set()
    for candidate in candidates:
        budget.check()
        game = eligible.get(candidate["game_id"])
        if game is None:
            raise ValueError("early context game unavailable")
        item = checked(db, learner, game, candidate, color, parent, path, budget)
        if item.game_key in identities:
            raise ValueError("duplicate early game")
        identities.add(item.game_key)
        result.append(item)
    return Scope("early_parent_context", color, parent, "", tuple(result), tuple(path))

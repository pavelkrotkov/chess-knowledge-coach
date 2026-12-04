"""Validate the independently sourced early-parent cohort."""

import time

from .opening_branch_early_cohort import sample_cohort
from .opening_branch_scope_types import Scope
from .opening_context_game import TURNS
from .opening_explore import TOTAL_SECONDS


def early(db, learner, color, parent, path, candidates, budget):
    """Bind actual games to a parent without claiming an unseen move was played."""
    budget.expires = min(budget.expires, time.monotonic() + TOTAL_SECONDS)
    if color not in TURNS or not 1 <= len(candidates) <= 100:
        raise ValueError("early context unavailable")
    values = sample_cohort(db, learner, color, parent, path, candidates, budget)
    return Scope("early_parent_context", color, parent, "", tuple(values), tuple(path))

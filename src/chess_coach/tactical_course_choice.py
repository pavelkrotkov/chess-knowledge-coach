"""Canonical supported choices for an explicitly selected tactical course."""

from .tactical_course_selection_values import BACKRANK_PAIR as BACKRANK_PAIR
from .tactical_course_selection_values import BACKRANK_SELECTION as BACKRANK_SELECTION
from .tactical_course_selection_values import MAX_CHOICES as MAX_CHOICES
from .tactical_course_selection_values import mixed_pairs as mixed_pairs
from .tactical_course_selection_values import normalize as normalize
from .tactical_course_selection_values import pairs as pairs

WORK_POLICY = "selected-tactical-work-v1"
SLICE_SECONDS = 8.0


def request_selection(values):
    if values == BACKRANK_SELECTION:
        return list(BACKRANK_SELECTION)
    if isinstance(values, list) and BACKRANK_SELECTION[0] in values:
        return [":".join(pair) for pair in mixed_pairs(values)]
    return normalize(values)


def request_pairs(values):
    if values == BACKRANK_SELECTION:
        return [BACKRANK_PAIR]
    return pairs(values)


def from_pairs(value, *, backrank=False, mixed_backrank=False):
    try:
        if not isinstance(value, list):
            raise ValueError("invalid tactical weakness selection")
        selection = [":".join(pair) for pair in value]
        if mixed_backrank:
            chosen = mixed_pairs(selection)
        else:
            chosen = request_pairs(selection) if backrank else pairs(selection)
        if [list(pair) for pair in chosen] != value:
            raise ValueError("tactical weakness order changed")
        return chosen
    except TypeError:
        raise ValueError("invalid tactical weakness selection") from None


def check_budget(selected, budget):
    if selected and budget.slice_seconds != SLICE_SECONDS:
        raise ValueError("selected course work policy differs")

"""Canonical supported choices for an explicitly selected tactical course."""

from .tactical_course_selection_values import MAX_CHOICES as MAX_CHOICES
from .tactical_course_selection_values import normalize as normalize
from .tactical_course_selection_values import pairs as pairs

BACKRANK_PAIR = ("back_rank", "prevent")
BACKRANK_SELECTION = ["back_rank:prevent"]
WORK_POLICY = "selected-tactical-work-v1"
SLICE_SECONDS = 8.0


def request_selection(values):
    if values == BACKRANK_SELECTION:
        return list(BACKRANK_SELECTION)
    return normalize(values)


def request_pairs(values):
    if values == BACKRANK_SELECTION:
        return [BACKRANK_PAIR]
    return pairs(values)


def from_pairs(value, *, backrank=False):
    try:
        if not isinstance(value, list):
            raise ValueError("invalid tactical weakness selection")
        selection = [":".join(pair) for pair in value]
        chosen = request_pairs(selection) if backrank else pairs(selection)
        if [list(pair) for pair in chosen] != value:
            raise ValueError("tactical weakness order changed")
        return chosen
    except TypeError:
        raise ValueError("invalid tactical weakness selection") from None


def check_budget(selected, budget):
    if selected and budget.slice_seconds != SLICE_SECONDS:
        raise ValueError("selected course work policy differs")

"""Normalize canonical tactical selection values."""

from .tactical_course_selection import CURRENT_PAIRS

MAX_CHOICES = 3
BACKRANK_PAIR = ("back_rank", "prevent")
BACKRANK_SELECTION = ["back_rank:prevent"]


def normalize(values, *, extra=()):
    if not isinstance(values, list) or not 1 <= len(values) <= MAX_CHOICES:
        raise ValueError("choose one to three tactical weaknesses")
    allowed = [f"{skill}:{operation}" for skill, operation in (*CURRENT_PAIRS, *extra)]
    try:
        chosen = set(values)
        if len(chosen) != len(values) or not chosen.issubset(allowed):
            raise ValueError("unsupported or duplicate tactical weakness")
    except TypeError:
        raise ValueError("unsupported tactical weakness") from None
    return sorted(chosen, key=allowed.index)


def pairs(values):
    return [tuple(value.split(":")) for value in normalize(values)]


def mixed_pairs(values):
    chosen = normalize(values, extra=(BACKRANK_PAIR,))
    if len(chosen) < 2 or BACKRANK_SELECTION[0] not in chosen:
        raise ValueError("mixed back-rank selection requires multiple distinct pairs")
    return [tuple(value.split(":")) for value in chosen]

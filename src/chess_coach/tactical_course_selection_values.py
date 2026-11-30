"""Normalize canonical tactical selection values."""

from .tactical_course_selection import CURRENT_PAIRS

MAX_CHOICES = 3


def normalize(values):
    if not isinstance(values, list) or not 1 <= len(values) <= MAX_CHOICES:
        raise ValueError("choose one to three tactical weaknesses")
    allowed = [f"{skill}:{operation}" for skill, operation in CURRENT_PAIRS]
    try:
        chosen = set(values)
        if len(chosen) != len(values) or not chosen.issubset(allowed):
            raise ValueError("unsupported or duplicate tactical weakness")
    except TypeError:
        raise ValueError("unsupported tactical weakness") from None
    return sorted(chosen, key=allowed.index)


def pairs(values):
    return [tuple(value.split(":")) for value in normalize(values)]

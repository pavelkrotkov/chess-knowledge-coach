"""Recheck every saved supporting observation and independent game."""

from .coaching_practice_source import resolve_example
from .lesson_cues import cues
from .tactical_course_selection import PAIRS
from .tactical_export_binding import example
from .tactical_export_pattern import supports, versions


def lesson(db, subject, pattern, budget, *, pairs=PAIRS):
    saved = supports(pattern, pairs=pairs)
    items = [example(db, subject, pattern, binding, budget) for binding in saved]
    version = versions(pattern, items)
    question, habit, _ = cues(pattern["family"], pattern["operation"])
    return {
        "skill": pattern["skill"],
        "operation": pattern["operation"],
        "family": pattern["family"],
        "source_version": version,
        "examples": items,
        "question": question,
        "habit": habit,
    }


def choice(db, subject, lesson, budget, *, protection=False):
    options = {}
    if protection:
        from .tactical_course_protection import identity

        options["identity_for"] = identity
    for item in lesson["examples"]:
        try:
            with budget.scope(snapshot=True):
                result = resolve_example(db, subject, lesson, item, **options)
        except (ValueError, KeyError, TypeError, IndexError):
            continue
        if result:
            return result
    raise ValueError("owned practice source unavailable")

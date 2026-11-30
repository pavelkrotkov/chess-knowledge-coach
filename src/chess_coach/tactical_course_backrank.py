"""Teach a source-qualified back-rank defense with an unfamiliar rehearsal."""

from .related_backrank_defense import selection
from .tactical_course_backrank_practice import practice, unexposed
from .tactical_course_budget import PreviewUnavailable
from .tactical_course_deadline import PreviewDeadline
from .tactical_course_familiar import familiarity
from .tactical_course_familiar_games import FamiliarityLimit
from .tactical_course_related import GENERAL_EMPTY, HISTORY_LIMIT


def related(db, subject, corpus, choice, budget, *, artifact=None, saved=None):
    try:
        familiar = familiarity(db, subject, budget)
        with budget.scope(snapshot=False):
            selected = selection(db, subject, choice["evidence_id"], corpus, familiar_data=familiar)
            if selected is None:
                return None, GENERAL_EMPTY
            if selected[0]["provenance"]["evidence_id"] != choice["evidence_id"]:
                raise ValueError("related source differs")
            item, reason = unexposed(db, subject, selected[3], budget, artifact, saved)
            if item is None:
                return None, reason
            return practice(db, subject, choice, selected, item), None
    except PreviewDeadline:
        budget.check()
        return None, "related matching deferred: time budget"
    except FamiliarityLimit:
        return None, HISTORY_LIMIT
    except (ValueError, KeyError, TypeError, IndexError):
        raise PreviewUnavailable("related source unavailable or changed") from None

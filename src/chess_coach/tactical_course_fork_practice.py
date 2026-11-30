"""Build and recheck a certified unfamiliar fork course exercise."""

from .related_capture_assessment import setup
from .related_fork_assessment_search import ROWS
from .tactical_course_budget import PreviewUnavailable
from .tactical_course_deadline import PreviewDeadline
from .tactical_course_familiar import familiarity
from .tactical_course_familiar_games import FamiliarityLimit
from .tactical_course_related import FORK_CORPUS, HISTORY_LIMIT
from .tactical_course_thematic_exposure import exposure


def related(db, subject, corpus, choice, budget, *, artifact=None, saved=None, choices=None):
    from .related_fork import selections
    from .tactical_course_fork_batch import scan

    try:
        familiar_data = familiarity(db, subject, budget)
        with budget.scope(snapshot=False):
            selected = selections(db, subject, corpus, choices or [choice], familiar_data)
            if not selected:
                return None, FORK_CORPUS
            return scan(db, subject, selected, budget, artifact=artifact, saved=saved)
    except PreviewDeadline:
        budget.check()
        return None, "related matching deferred: time budget"
    except FamiliarityLimit:
        return None, HISTORY_LIMIT
    except (ValueError, KeyError, TypeError, IndexError):
        raise PreviewUnavailable("related source unavailable or changed") from None


def _candidates(db, subject, ordered, artifact, saved, check):
    for item in ordered[:ROWS]:
        check()
        if item["type"] != "corpus":
            continue
        if saved is not None and (item["version"], item["key"]) != (saved["version"], saved["key"]):
            continue
        if exposure(db, subject, item["prompt_key"], artifact) == "not_recorded":
            try:
                setup(db, item["version"], item["key"])
            except (ValueError, TypeError, KeyError, IndexError):
                continue
            yield item

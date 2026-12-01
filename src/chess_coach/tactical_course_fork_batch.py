"""Round-robin fork sources with one shared candidate and proof bound."""

from collections import deque
from itertools import islice

from .related_fork_assessment_search import PROOFS, ROWS
from .tactical_course_fork_exercise import chapter
from .tactical_course_fork_practice import _candidates
from .tactical_course_related import FORK_EMPTY


def _round_robin(selections):
    queue = deque((choice, selected, iter(selected[3])) for choice, selected in selections)
    while queue:
        choice, selected, items = queue.popleft()
        try:
            item = next(items)
        except StopIteration:
            continue
        queue.append((choice, selected, items))
        yield choice, selected, item


def scan(db, subject, selections, budget, *, artifact=None, saved=None):
    attempts = 0
    for choice, selected, raw in islice(_round_robin(selections), ROWS):
        if attempts >= PROOFS:
            break
        if selected[0]["outcome"] != "failure":
            continue
        item = next(_candidates(db, subject, [raw], artifact, saved, budget.check), None)
        if item is None:
            continue
        attempts += 1
        try:
            return chapter(db, subject, selected, item, choice, saved, budget.check), None
        except (ValueError, TypeError, KeyError, IndexError):
            budget.check()
    return None, FORK_EMPTY

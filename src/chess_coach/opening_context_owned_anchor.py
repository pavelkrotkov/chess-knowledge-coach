"""Find an exact owned comparison from the captured parent census."""

from .opening_decision import inspect
from .opening_measure_source import selection
from .opening_unfamiliar_measure_decision import _choice


def _anchor(db, learner, occurrence, color, board, suggestion, budget):
    with budget.scope(snapshot=False):
        decision = inspect(
            db, occurrence.game_id, occurrence.position_id, learner, alternative=suggestion["uci"]
        )
        if decision["color"] != color or decision["fen"] != board.fen():
            return None
        choice = _choice(decision, suggestion)
        if choice is None:
            return None
        selection(db, occurrence.game_id, occurrence.position_id, learner, choice["uci"])
        return decision, choice


def _find(db, learner, occurrences, color, board, item, budget):
    for occurrence in occurrences:
        budget.check()
        try:
            value = _anchor(db, learner, occurrence, color, board, item, budget)
        except (ValueError, TypeError, IndexError, StopIteration):
            continue
        if value is not None:
            return value
    return None

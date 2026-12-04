"""Read same-parent owned queue results under one request-wide source budget."""

import chess

from .opening_context_owned_anchor import _find
from .opening_storage import position_key
from .opening_unfamiliar_measure_state import checked
from .style_schedule_budget import CURRENT, BudgetExceeded
from .style_schedule_clock import DEADLINE
from .tactical_course_budget import PreviewUnavailable

MAX_GAMES = 20


def enrich(db, root, learner, games, color, parent, path, items, budget):
    board = chess.Board()
    for move in path:
        board.push_uci(move)
    if position_key(board) != parent:
        raise ValueError("owned context parent changed")
    shared = budget._context816
    occurrences = shared["occurrences"].get((color, parent, tuple(path)), [])
    work_token = CURRENT.set(shared["anchor_source_work"])
    deadline_token = DEADLINE.set(budget.expires)
    try:
        for item in items:
            found = _find(db, learner, occurrences, color, board, item, budget)
            item["owned_comparison"] = (
                checked(db, root, learner, *found, budget)
                if found
                else {"status": "no_verified_anchor_in_checked_sample"}
            )
    except (BudgetExceeded, PreviewUnavailable):
        budget.check()
        for item in items:
            item.setdefault(
                "owned_comparison", {"status": "incomplete", "reason": "source_history_limit"}
            )
    finally:
        CURRENT.reset(work_token)
        DEADLINE.reset(deadline_token)

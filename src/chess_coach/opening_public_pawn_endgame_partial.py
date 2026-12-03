"""Retain verified choices if a later bounded calculation reaches its deadline."""

from .mate_proof_moves import move_view
from .opening_public_pawn_endgame_choice import choice


def _unknown(board, move):
    return {
        "move": move_view(board, move),
        "lower": -1,
        "upper": 1,
        "reason": "deadline",
        "status": "unknown",
        "result": "unknown",
    }


def choices(board, moves, tablebase, budget, root, start, deadline):
    completed = []
    for index, move in enumerate(moves):
        try:
            value = choice(board, move, tablebase, budget, root, start, deadline)
            if budget.check is not None:
                budget.check()
        except TimeoutError:
            if not any(item["status"] == "complete" for item in completed):
                raise
            return completed + [_unknown(board, later) for later in moves[index:]], True
        completed.append(value)
    return completed, False

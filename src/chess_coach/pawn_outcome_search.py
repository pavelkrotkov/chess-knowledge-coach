"""Bounded minimax intervals, with draw claims as optional actions."""

from .pawn_outcome_budget import Budget as Budget
from .pawn_outcome_leaf import reset_value, terminal
from .pawn_outcome_walk import moves


def bounds(board, tablebase, budget, depth):
    """Return inclusive WDL bounds for the current player under optimal claims."""
    if not budget.visit():
        return (-1, 1, "node_limit")
    outcome = terminal(board)
    if outcome is not None:
        return outcome
    if board.halfmove_clock == 0:
        result = reset_value(board, tablebase)
        if result[2].startswith("wdl:"):
            budget.native_wdl[result[2]] = budget.native_wdl.get(result[2], 0) + 1
        return result
    if depth == 0:
        if board.can_claim_draw():
            return (0, 1, "draw_claim_and_depth_limit")
        return (-1, 1, "depth_limit")
    return moves(board, tablebase, budget, depth, bounds)

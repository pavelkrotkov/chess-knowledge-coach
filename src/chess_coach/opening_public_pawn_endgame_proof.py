"""Recheck each WDL alternative against the same bounded game account."""

from .opening_public_pawn_endgame_partial import choices
from .pawn_outcome_search import bounds
from .pawn_proof import MAX_PLIES


def compare(board, tablebase, budget, start, deadline):
    first = bounds(board.copy(stack=True), tablebase, budget, MAX_PLIES)
    second = bounds(board.copy(stack=True), tablebase, budget, MAX_PLIES)
    root = first[:2]
    if root[0] != root[1] or root != second[:2]:
        return None
    moves = sorted(board.legal_moves, key=lambda move: (not bool(move.promotion), move.uci()))
    claim_available = board.can_claim_draw()
    alternatives, interrupted = choices(board, moves, tablebase, budget, root, start, deadline)
    return {
        "lower": root[0],
        "upper": root[1],
        "alternatives": alternatives,
        "claim_available": claim_available,
        "interrupted": interrupted,
    }

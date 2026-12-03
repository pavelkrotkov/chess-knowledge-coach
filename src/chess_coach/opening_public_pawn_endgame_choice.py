"""Independently compare one legal pawn-endgame alternative."""

from .mate_proof_moves import move_view
from .opening_public_pawn_endgame_promotion import assess as promotion
from .pawn_proof import MAX_PLIES
from .pawn_proof_report import _alternative


def choice(board, move, tablebase, budget, root, start, deadline):
    if budget.nodes >= budget.limit:
        return {
            "move": move_view(board, move),
            "lower": -1,
            "upper": 1,
            "reason": "node_limit",
            "status": "unknown",
            "result": "unknown",
        }
    item = _alternative(board.copy(stack=True), move, tablebase, budget, MAX_PLIES)
    other = _alternative(board.copy(stack=True), move, tablebase, budget, MAX_PLIES)
    interval = (item["lower"], item["upper"])
    complete = interval[0] == interval[1] and interval == (other["lower"], other["upper"])
    value = {
        **item,
        "status": "complete" if complete else "unknown",
        "result": _result(complete, interval, root),
    }
    promotion(board, move, value, budget, start, deadline)
    return value


def _result(complete, interval, root):
    if complete and interval == root:
        return "preserves"
    if complete and interval[1] < root[0]:
        return "worsens"
    return "unknown"

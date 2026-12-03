"""Independently enumerate all exact royal-skewer defenses and consequences."""

from .material_lines import material
from .material_reply_guard import MAX_REPLIES
from .skewer_game_line import _capture
from .skewer_prevention_types import Reply


def branches(board, after, slider, target, piece, check):
    if after.is_game_over(claim_draw=True):
        return None
    replies = sorted(after.legal_moves, key=lambda move: move.uci())
    if not 0 < len(replies) <= MAX_REPLIES:
        return None
    budget = [0]
    initial = material(board, board.turn)
    result = []
    for reply in replies:
        check()
        values = _capture(
            after,
            reply,
            slider,
            target,
            piece,
            board.turn,
            initial,
            check=check,
            budget=budget,
            detail=True,
        )
        if values is None:
            return None
        result.append(Reply(*values))
    check()
    return tuple(result)

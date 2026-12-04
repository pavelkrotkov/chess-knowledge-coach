"""Validate the named material capture after a single legal defense."""

import chess

from .skewer_game_consequence import consequence


def capture(
    after, reply, slider, target, piece, color, initial, *, check=None, budget=None, detail=False
):
    if check is not None:
        check()
    board = after.copy()
    reply_san = board.san(reply)
    board.push(reply)
    if board.is_game_over(claim_draw=True) or board.piece_at(target) != piece:
        return None
    capture = chess.Move(slider, target)
    if capture not in board.legal_moves:
        return None
    result = consequence(
        board, reply, reply_san, capture, target, color, initial, check, budget, detail
    )
    if result is None:
        return None
    if detail:
        return result
    return result[1], result[3]

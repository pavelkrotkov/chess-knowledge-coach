"""Validate both source roots and their physical binding."""

from .pawn_scope import history_known


def eligible(board, named, bad, good):
    return (
        board.is_valid()
        and history_known(board)
        and bad != good
        and all(move in board.legal_moves and not board.is_castling(move) for move in (bad, good))
        and named.get("bad") == bad.uci()
        and named.get("good") == good.uci()
    )

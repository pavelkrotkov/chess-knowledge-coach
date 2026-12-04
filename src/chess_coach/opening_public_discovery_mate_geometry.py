"""Qualify the stationary revealed checker and its exact king target."""

import chess

from .discovery_proof import prove


def _matches(item, checker, king):
    return (
        item["mate"]
        and not item["double_check"]
        and item["slider"] == checker
        and item["target"] == king
    )


def discovery(board, move, tick):
    tick()
    if not board.gives_check(move):
        return None
    after = board.copy(stack=True)
    after.push(move)
    if not after.is_checkmate():
        return None
    checkers = list(after.checkers())
    if len(checkers) != 1 or checkers[0] == move.to_square:
        return None
    checker = chess.square_name(checkers[0])
    king = chess.square_name(after.king(after.turn))
    proofs = [item for item in prove(board, move, check=tick) if _matches(item, checker, king)]
    tick()
    if not proofs:
        return None
    return checker, proofs

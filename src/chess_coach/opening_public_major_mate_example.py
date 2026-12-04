"""Check major-piece mates on the original board and bounded recorded lines."""

import chess

from .mate_proof_moves import immediate_mates
from .opening_public_mate_policy import check


def major(board):
    return board.is_checkmate() and any(
        board.piece_type_at(square) in {chess.ROOK, chess.QUEEN} for square in board.checkers()
    )


def immediate(board, deadline):
    result = []
    mates = immediate_mates(board)
    check(deadline)
    for mate in mates:
        check(deadline)
        board.push_uci(mate["uci"])
        try:
            if major(board):
                result.append(mate)
        finally:
            board.pop()
    check(deadline)
    return result

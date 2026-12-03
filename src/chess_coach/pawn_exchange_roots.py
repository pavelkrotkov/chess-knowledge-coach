"""Apply one legal quiet root while retaining tracked piece identities."""

import chess

from .pawn_exchange_history import _safe_board
from .pawn_exchange_types import _stop


def _root(board: chess.Board, move: chess.Move, pawn: int, target: int) -> tuple[chess.Board, int]:
    if move not in board.legal_moves or board.is_capture(move) or move.promotion is not None:
        _stop("root")
    if board.gives_check(move):
        _stop("root")
    after = board.copy(stack=True)
    after.push(move)
    _safe_board(after)
    pawn_after = move.to_square if move.from_square == pawn else pawn
    if (after.piece_at(pawn_after), after.piece_at(target)) != (
        board.piece_at(pawn),
        board.piece_at(target),
    ):
        _stop("identity")
    return after, pawn_after

"""Validate the identical capture and bounded pawn-recapture witnesses."""

from collections.abc import Callable

import chess

from .material_exchange_rules import captures, ordinary_capture
from .pawn_exchange_history import _safe_board
from .pawn_exchange_types import _stop


def _branch(
    board: chess.Board, target: int, capture: chess.Move, check: Callable[[], None]
) -> chess.Board:
    check()
    if captures(board, target) != [capture] or not ordinary_capture(board, capture):
        _stop("capture")
    result = board.copy(stack=True)
    result.push(capture)
    _safe_board(result)
    return result


def _recapture(
    supported: chess.Board,
    unsupported: chess.Board,
    pawn: int,
    target: int,
    check: Callable[[], None],
) -> chess.Move:
    reply = chess.Move(pawn, target)
    check()
    if (
        captures(supported, target) != [reply]
        or not ordinary_capture(supported, reply)
        or captures(unsupported, target)
    ):
        _stop("recapture")
    final = supported.copy(stack=True)
    final.push(reply)
    _safe_board(final)
    check()
    if captures(final, target):
        _stop("recapture")
    return reply

"""Replay an explicitly declared setup without inventing earlier history."""

import chess

from .skewer_prevention_request import validate
from .skewer_prevention_scope import supported
from .skewer_prevention_types import Request, Unavailable


def _step(board, text, known):
    move = board.parse_uci(text)
    if move not in board.legal_moves:
        raise ValueError("illegal prefix")
    if board.is_game_over(claim_draw=True):
        raise Unavailable("terminal prefix")
    reset = board.is_zeroing(move)
    board.push(move)
    return known or (reset and board.halfmove_clock == 0)


def replay(request: Request, check):
    validate(request)
    board = chess.Board(request.setup_fen)
    if not board.is_valid():
        raise ValueError("invalid setup")
    if board.is_game_over(claim_draw=False):
        raise Unavailable("terminal setup")
    known = board.fen() == chess.Board().fen()
    for text in request.prefix:
        check()
        known = _step(board, text, known)
    check()
    if board.fen() != request.current_fen:
        raise ValueError("position binding mismatch")
    if not known or not supported(board):
        raise Unavailable("history or position unavailable")
    return board

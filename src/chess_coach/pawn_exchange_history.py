"""Validate and identify the original complete standard-start history."""

from collections.abc import Callable

import chess

from .fact_fingerprint import canonical, digest
from .pawn_exchange_types import _stop


def _safe_board(board: chess.Board) -> None:
    if (
        not board.is_valid()
        or board.ep_square is not None
        or board.is_check()
        or board.is_repetition(2)
        or board.is_game_over(claim_draw=True)
    ):
        _stop("position")


def _history(board: chess.Board, check: Callable[[], None]) -> tuple[str, chess.Board]:
    if not board.is_valid():
        _stop("history")
    root = board.root()
    start = chess.Board()
    if board.chess960 or root.fen(en_passant="fen", promoted=True) != start.fen(
        en_passant="fen", promoted=True
    ):
        _stop("history")
    replay = start.copy(stack=True)
    moves = []
    for move in board.move_stack:
        check()
        if move not in replay.legal_moves:
            _stop("history")
        replay.push(move)
        moves.append(move.uci())
    replay_state = (replay.fen(en_passant="fen", promoted=True), replay.castling_rights)
    supplied_state = (board.fen(en_passant="fen", promoted=True), board.castling_rights)
    if replay_state != supplied_state:
        _stop("history")
    identity = digest(
        canonical({"root": root.fen(en_passant="fen", promoted=True), "moves": moves})
    )
    return identity, replay

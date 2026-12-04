"""Require a legal actual king or shelter-pawn root on a safe board."""

import chess

from .king_safety_geometry import change, shelter
from .king_safety_scan import terminal


def _safe(board):
    return (
        board.is_valid()
        and board.ep_square is None
        and not terminal(board)
        and not board.is_check()
    )


def _quiet(board, move):
    return move in board.legal_moves and not board.is_capture(move) and not move.promotion


def eligible(board, move):
    if not _safe(board) or not _quiet(board, move):
        return None
    piece, zone = board.piece_at(move.from_square), shelter(board, board.turn)
    if piece is None or zone is None:
        return None
    pawn = piece.piece_type == chess.PAWN and chess.square_name(move.from_square) in zone["zone"]
    if piece.piece_type != chess.KING and not pawn:
        return None
    return change(board, move)

"""Select a legal recorded rook entry and a distinct comparison root."""

import chess

from .material_exchange_rules import unclear
from .rook_plan_geometry import file_kind
from .structure_features import extract_features


def entry_state(board, move, check):
    """Separate inapplicable moves from entries outside the proof boundary."""
    check()
    if any((board.piece_type_at(move.from_square) != chess.ROOK, board.is_capture(move))):
        return "not_applicable"
    rank = chess.square_rank(move.to_square)
    if (rank >= 4) != board.turn:
        return "not_applicable"
    color = "white" if board.turn else "black"
    kind = file_kind(extract_features(board), color, move.to_square)
    check()
    if kind is None:
        return "not_applicable"
    if any((move.promotion, board.is_castling(move), board.ep_square is not None)):
        return "unsupported"
    if any((unclear(board.copy(stack=True)), board.gives_check(move))):
        return "unsupported"
    check()
    return "applicable"


def alternative(board, recorded):
    """Prefer a move by the tracked rook, while allowing any legal alternative."""
    choices = [move for move in board.legal_moves if move != recorded]
    choices.sort(key=lambda move: (move.from_square != recorded.from_square, move.uci()))
    return choices[0] if choices else None

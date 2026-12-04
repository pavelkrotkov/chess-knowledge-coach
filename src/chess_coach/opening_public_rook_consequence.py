"""Measure post-root rook geometry and named conditional consequences."""

import chess

from .opening_public_rook_conditional import activity
from .opening_public_rook_exchange import captures
from .rook_plan_geometry import file_kind
from .structure_features import extract_features


def _tracked(board, origin, move):
    if board.is_castling(move) or move.promotion or board.is_en_passant(move):
        return None
    if board.gives_check(move):
        return None
    return move.to_square if move.from_square == origin else origin


def measure(board, origin, move, reply, budget, check):
    """Inspect one legal root without inferring forced play or general safety."""
    check()
    square = _tracked(board, origin, move)
    value = {"uci": move.uci(), "san": board.san(move)}
    if square is None:
        return {**value, "status": "unsupported"}
    after = board.copy(stack=True)
    after.push(move)
    if after.piece_at(square) != chess.Piece(chess.ROOK, board.turn):
        return {**value, "status": "unsupported"}
    color = "white" if board.turn else "black"
    features = extract_features(after)
    check()
    seen = captures(after, square, budget, check)
    return {
        **value,
        "status": "checked" if seen is not None else "unsupported",
        "rook_square": chess.square_name(square),
        "file": file_kind(features, color, square),
        "enemy_half": chess.square_rank(square) >= 4
        if board.turn
        else chess.square_rank(square) <= 3,
        "captures": seen,
        "activity": activity(after, square, reply, budget, check),
    }


def measure_pair(board, entry, other, reply, budget, check):
    """Compare both roots for the same original tracked rook."""
    return {
        "entry": measure(board, entry.from_square, entry, reply, budget, check),
        "alternative": measure(board, entry.from_square, other, reply, budget, check),
    }

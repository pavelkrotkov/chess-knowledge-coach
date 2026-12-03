"""Classify the tracked pawn and identify the supported friendly piece."""

import chess

from .pawn_exchange_types import _stop
from .pawn_structure_geometry import supported_pieces
from .pawn_structure_lesson import _targets


def _initial(board: chess.Board, pawn: int, target: int) -> tuple[str, str]:
    owner = "white" if board.turn else "black"
    named = next(
        (
            item
            for item in _targets(board)
            if item["square"] == chess.square_name(pawn) and item["color"] == owner
        ),
        None,
    )
    if named is None or target not in supported_pieces(board, named):
        _stop("identity")
    piece = board.piece_at(target)
    if piece is None:
        _stop("identity")
    return named["kind"], chess.piece_name(piece.piece_type)

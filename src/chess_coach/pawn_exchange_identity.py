"""Parse the request and identify the tracked pawn and friendly piece."""

import chess

from .pawn_exchange_types import Request, _stop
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


def _inputs(request: Request):
    if type(request) is not Request or type(request.board) is not chess.Board:
        _stop("input")
    pawn = chess.parse_square(request.pawn_square)
    target = chess.parse_square(request.target_square)
    kept = chess.Move.from_uci(request.supported_root)
    lost = chess.Move.from_uci(request.unsupported_root)
    capture = chess.Move.from_uci(request.capture_uci)
    if kept == lost:
        _stop("root")
    return pawn, target, kept, lost, capture

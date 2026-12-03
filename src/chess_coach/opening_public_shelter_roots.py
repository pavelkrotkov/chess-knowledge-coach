"""Nominate actual king and shelter-pawn roots in deterministic order."""

import chess

from .king_safety_geometry import change, shelter


def _in_scope(board, move, zone):
    piece = board.piece_at(move.from_square)
    if piece is None or piece.piece_type not in (chess.KING, chess.PAWN):
        return False
    return piece.piece_type == chess.KING or chess.square_name(move.from_square) in zone


def roots(board, recorded, budget):
    zone = shelter(board, board.turn)
    if zone is None:
        return
    for move in sorted(board.legal_moves, key=lambda item: (item != recorded, item.uci())):
        if not _in_scope(board, move, zone["zone"]):
            continue
        budget.probe()
        if board.is_capture(move) or move.promotion or change(board, move) is None:
            continue
        yield move

"""Bind the named quiet anchor and real checking slider geometry."""

import chess

from .fork_defense_history import quiet_after
from .skewer_game_geometry import rear


def quiet(board, request, king):
    move = chess.Move.from_uci(request.anchor)
    if not move or move not in board.legal_moves or board.is_castling(move):
        return None
    after = quiet_after(board, move)
    if after is None or after.is_game_over(claim_draw=True) or after.king(board.turn) != king:
        return None
    return move, after


def threat(board, request, attacker, target):
    move = chess.Move.from_uci(request.threat)
    if move not in board.legal_moves or move.from_square != attacker or not board.gives_check(move):
        return None
    geometry = rear(board, move)
    if geometry is None:
        return None
    after, (square, piece) = geometry
    if square != target or piece.symbol() != request.rear_piece:
        return None
    return move, after, piece

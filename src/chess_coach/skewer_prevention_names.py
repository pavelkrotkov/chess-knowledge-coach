"""Validate identities and sides of all named physical pieces."""

import chess


def names(board, request):
    attacker = chess.parse_square(request.attacker)
    king = chess.parse_square(request.king)
    target = chess.parse_square(request.rear)
    piece = board.piece_at(attacker)
    rear_piece = board.piece_at(target)
    if not _attacker(piece, board.turn, request.attacker_piece):
        raise ValueError("named attacker unavailable")
    if board.king(board.turn) != king or not _rear(rear_piece, board.turn, request.rear_piece):
        raise ValueError("named defense unavailable")
    return attacker, king, target


def _attacker(piece, defender, symbol):
    return bool(
        piece is not None
        and piece.color != defender
        and piece.piece_type in (chess.BISHOP, chess.ROOK, chess.QUEEN)
        and piece.symbol() == symbol
    )


def _rear(piece, defender, symbol):
    return bool(
        piece is not None
        and piece.color == defender
        and piece.piece_type != chess.KING
        and piece.symbol() == symbol
    )

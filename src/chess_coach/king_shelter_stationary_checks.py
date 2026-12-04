"""Bind one actual stationary checker to the defending king and rear piece."""

import chess

from .king_safety_scan import terminal


def checker(board, after, move):
    checkers = list(after.checkers())
    if len(checkers) != 1 or terminal(after):
        return None
    square = checkers[0]
    slider = board.piece_at(square)
    if square in (move.from_square, move.to_square) or slider is None:
        return None
    if slider != after.piece_at(square) or slider.color != board.turn:
        return None
    if slider.piece_type not in (chess.BISHOP, chess.ROOK, chess.QUEEN):
        return None
    return square


def rear(after, square, king):
    behind = [
        target
        for target in chess.SquareSet(after.occupied)
        if chess.between(square, target) & chess.BB_SQUARES[king]
    ]
    if len(behind) != 1:
        return None
    target = behind[0]
    rear = after.piece_at(target)
    if rear is None or rear.color != after.turn:
        return None
    return target, rear

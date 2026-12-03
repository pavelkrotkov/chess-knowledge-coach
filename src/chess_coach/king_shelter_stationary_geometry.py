"""Identify a real unchanged slider and a unique occupied rear square."""

from .king_shelter_stationary_checks import checker
from .king_shelter_stationary_checks import rear as find_rear
from .king_shelter_stationary_eligible import eligible


def geometry(board, move):
    original = eligible(board, move)
    if original is None:
        return None
    after = board.copy(stack=True)
    after.push(move)
    square, king = checker(board, after, move), after.king(after.turn)
    if square is None or king is None:
        return None
    rear = find_rear(after, square, king)
    if rear is None:
        return None
    return after, square, king, *rear, original

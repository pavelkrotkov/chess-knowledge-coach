"""Enumerate bounded same-position pawn-supported exchange candidates."""

from .material_exchange_rules import ordinary_capture
from .pawn_structure_lesson import _targets

PAWNS = 4
PIECES = 4
ROOTS = 8


def pawns(board):
    color = "white" if board.turn else "black"
    targets = [item for item in _targets(board) if item["color"] == color]
    targets.sort(key=lambda item: (item["square"], item["kind"] != "isolated"))
    unique = {}
    for item in targets:
        unique.setdefault(item["square"], item)
    return list(unique.values())


def activity(board, square):
    return sorted(
        (
            move
            for move in board.legal_moves
            if move.from_square == square and ordinary_capture(board, move)
        ),
        key=lambda move: move.uci(),
    )


def bounded(values, limit, state):
    state["incomplete"] |= len(values) > limit
    return values[:limit]

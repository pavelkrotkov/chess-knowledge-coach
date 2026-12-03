"""Enumerate bounded quiet roots and their identical legal capture."""

from .material_exchange_rules import captures, ordinary_capture


def roots(board, recorded, pawn, piece):
    moves = sorted(
        (
            move
            for move in board.legal_moves
            if move.from_square != piece
            and not board.is_capture(move)
            and not move.promotion
            and not board.gives_check(move)
        ),
        key=lambda move: (move.from_square != pawn, move.uci()),
    )
    if recorded in moves:
        moves.remove(recorded)
        moves.insert(0, recorded)
    return moves


def _capture(board, move, square):
    after = board.copy(stack=True)
    after.push(move)
    options = captures(after, square)
    if len(options) != 1 or not ordinary_capture(after, options[0]):
        return None
    return options[0]


def pairs(board, square, moves, check):
    for first in moves:
        check()
        capture = _capture(board, first, square)
        if capture is None:
            continue
        for second in moves:
            check()
            if first == second or _capture(board, second, square) != capture:
                continue
            yield first, second, capture

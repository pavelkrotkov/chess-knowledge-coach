"""Nominate bounded legal roots before observing a prevention result."""

from .opening_public_pin_prevent_policy import ROOT_LIMIT
from .pin_scan import MAX_MOVES


def roots(board, recorded):
    moves = sorted(board.legal_moves, key=lambda move: move.uci())
    if recorded not in moves or len(moves) > MAX_MOVES:
        raise ValueError("recorded pin response unavailable")
    ordered = [recorded, *(move for move in moves if move != recorded)]
    return ordered


def bounded(moves):
    return moves[:ROOT_LIMIT], max(0, len(moves) - ROOT_LIMIT)


def existing_roles(board, recorded, attacker, pinned):
    nominated = roots(board, recorded)
    bads, bad_omitted = bounded([move for move in nominated if move.from_square == pinned])
    goods, good_omitted = bounded(
        [move for move in nominated if move.to_square == attacker and board.is_capture(move)]
    )
    examined = len({move.uci() for move in (*bads, *goods)})
    return bads, goods, bad_omitted + good_omitted, examined

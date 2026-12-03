"""Check local exchange witnesses using one per-game deadline and node counter."""

import time

import chess

from .material_exchange import exchange
from .material_exchange_rules import MAX_EXCHANGE_NODES
from .opening_public_rook_history import available
from .opening_public_rook_policy import CAPTURE_LIMIT


class Limit(Exception):
    """A public rook comparison reached its bounded-work limit."""


def clock(deadline, budget):
    def check():
        if time.monotonic() >= deadline:
            raise Limit("deadline")
        if budget[0] >= MAX_EXCHANGE_NODES:
            raise Limit("nodes")

    return check


def captures(board, square, budget, check):
    """List bounded immediate captures of the tracked rook by the opponent."""
    if not available(board, check):
        return None
    options = list(board.generate_legal_captures(to_mask=chess.BB_SQUARES[square]))
    if len(options) > CAPTURE_LIMIT:
        raise Limit("captures")
    result = []
    beneficiary = "white" if board.turn else "black"
    for move in sorted(options, key=lambda item: item.uci()):
        outcome = bounded_gain(board, move, budget, check)
        if outcome is None:
            return None
        result.append(
            {
                "uci": move.uci(),
                "san": board.san(move),
                "gain": outcome,
                "beneficiary": beneficiary,
                "basis": "capture_after_root",
            }
        )
    return result


def bounded_gain(board, move, budget, check):
    """Apply the common deadline and shared counter around one exchange."""
    check()
    result = exchange(board, move, budget=budget, check=check)
    check()
    return result

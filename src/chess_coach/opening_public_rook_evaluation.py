"""Reconstruct a public source root and measure its two rook alternatives."""

import chess

from .opening_public_rook_consequence import measure_pair
from .opening_public_rook_exchange import clock
from .opening_public_rook_history import root, witness_identity
from .opening_public_rook_roots import alternative, entry_state


def evaluate(moves, ply, frontier, budget, deadline):
    if not ply <= frontier <= len(moves):
        raise ValueError("public frontier unavailable")
    check = clock(deadline, budget)
    board = root(moves, ply, check)
    entry = board.parse_uci(moves[ply - 1])
    if entry_state(board, entry, check) != "applicable":
        return None
    other = alternative(board, entry)
    if other is None:
        return None
    reply = chess.Move.from_uci(moves[ply]) if ply < frontier else None
    result = measure_pair(board, entry, other, reply, budget, check)
    proof = {
        "rook": chess.square_name(entry.from_square),
        **witness_identity(moves, ply, frontier, board),
        **result,
    }
    check()
    return proof

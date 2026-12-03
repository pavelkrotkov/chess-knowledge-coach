"""Check bounded pawn-supported activity and defense on the same original board."""

import chess

from .opening_public_pawn_candidates import (
    PAWNS,
    PIECES,
    ROOTS,
    bounded,
    pawns,
)
from .opening_public_pawn_consequence import Limit, activity_proof, clock
from .opening_public_pawn_roots import pairs, roots
from .pawn_exchange_contract import Request, assess
from .pawn_structure_geometry import supported_pieces


def _pair(board, target, piece, moves, state, check, deadline):
    for first, second, capture in pairs(board, piece, moves, check):
        if state["pairs"] >= 16:
            raise Limit("pairs")
        state["pairs"] += 1
        request = Request(
            board,
            target["square"],
            chess.square_name(piece),
            first.uci(),
            second.uci(),
            capture.uci(),
        )
        proof = assess(request, deadline=deadline, budget=state["budget"], clock=check)
        if proof.status != "supported":
            state["unsupported"] = True
            continue
        value = activity_proof(board, piece, request, proof, state, check, deadline)
        if value is not None:
            return value
    return None


def inspect(board, recorded, state, deadline):
    check = clock(deadline, state["budget"])
    targets = pawns(board)
    state["applicable"] |= bool(targets)
    for target in bounded(targets, PAWNS, state):
        supported = sorted(supported_pieces(board, target))
        for piece in bounded(supported, PIECES, state):
            moves = roots(board, recorded, chess.parse_square(target["square"]), piece)
            check()
            value = _pair(
                board, target, piece, bounded(moves, ROOTS, state), state, check, deadline
            )
            if value is not None:
                value["nodes_used"] = state["budget"][0]
                return value
    return None

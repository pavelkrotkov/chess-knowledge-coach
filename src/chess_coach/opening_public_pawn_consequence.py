"""Recheck a local activity witness within the shared proof budget."""

import time
from dataclasses import asdict

from .material_exchange import exchange
from .material_exchange_rules import MAX_EXCHANGE_NODES
from .opening_public_pawn_candidates import activity
from .pawn_exchange_contract import verify


class Limit(Exception):
    """The fixed candidate, node, or deadline boundary was reached."""


def clock(deadline, budget):
    def check():
        if budget[0] >= MAX_EXCHANGE_NODES:
            raise Limit("nodes")
        if time.monotonic() >= deadline:
            raise Limit("deadline")
        return time.monotonic()

    return check


def activity_proof(board, piece, request, proof, state, check, deadline):
    for move in activity(board, piece):
        if state["activity"] >= 8:
            raise Limit("activity")
        state["activity"] += 1
        gain = exchange(board, move, budget=state["budget"], check=check)
        check()
        if gain is None:
            state["unsupported"] = True
        elif gain > 0:
            verified = verify(
                request, proof, deadline=deadline, budget=state["budget"], clock=check
            )
            if verified and exchange(board, move, budget=state["budget"], check=check) == gain:
                check()
                return {
                    "move": move.uci(),
                    "san": board.san(move),
                    "gain": gain,
                    "defense": asdict(proof.evidence),
                }
            state["unsupported"] = True
    return None

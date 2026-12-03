"""Nominate and independently rederive actual stationary-checker resources."""

from .king_shelter_stationary import assess, verify
from .opening_public_shelter_roots import roots


def resource(board, recorded, budget):
    for move in roots(board, recorded, budget):
        if not board.gives_check(move):
            continue
        budget.call()
        proof = assess(board, move, budget.check)
        if proof is None:
            budget.unresolved += 1
            continue
        budget.call()
        if not verify(board, move, proof, budget.check):
            budget.unresolved += 1
            continue
        budget.check()
        return {"kind": "stationary_resource", "root": board.san(move), "certificate": proof}
    return None

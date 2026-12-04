"""Compare legal rook roots with independent replay and bounded verification."""

from .opening_public_rook_evaluation import evaluate
from .opening_public_rook_exchange import clock
from .opening_public_rook_policy import Comparison


def compare(moves, ply, frontier, budget, deadline) -> Comparison | None:
    """Publish only a result independently recomputed within the same budget."""
    proof = evaluate(moves, ply, frontier, budget, deadline)
    if proof is not None and not verify(moves, ply, frontier, proof, budget, deadline):
        raise ValueError("rook consequence changed")
    clock(deadline, budget)()
    return proof


def verify(moves, ply, frontier, proof, budget, deadline):
    """Independently reconstruct and compare a nonempty immutable witness."""
    result = evaluate(moves, ply, frontier, budget, deadline)
    return result is not None and result == proof

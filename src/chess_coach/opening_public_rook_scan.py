"""Inspect bounded recorded entries without interpreting unsearched roots."""

from .opening_public_rook_compare import compare
from .opening_public_rook_exchange import Limit, clock
from .opening_public_rook_policy import supported
from .opening_public_rook_roots import entry_state


def _unknown(proof):
    return any(
        proof[role]["status"] != "checked"
        or proof[role].get("activity", {}).get("status") == "unavailable"
        for role in ("entry", "alternative")
    )


def inspect(candidates, moves, frontier, budget, deadline):
    check = clock(deadline, budget)
    state = {"checked": False, "applicable": False, "unsupported": False, "incomplete": False}
    found = None
    try:
        for ply, board, recorded in candidates:
            status = entry_state(board, recorded, check)
            state["checked"] = True
            if status == "not_applicable":
                continue
            state["applicable"] = True
            if status == "unsupported":
                state["unsupported"] = state["incomplete"] = True
                continue
            proof = compare(moves, ply, frontier, budget, deadline)
            if proof is None:
                state["unsupported"] = True
                continue
            unknown = _unknown(proof)
            state["unsupported"] |= unknown
            state["incomplete"] |= unknown
            if any(supported(proof[role]) for role in ("entry", "alternative")):
                found = (ply, board, recorded, proof)
                break
        check()
    except Limit:
        state["incomplete"] = True
    return found, state

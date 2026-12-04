"""Reserve and run one named pin-prevention verification."""

from .material_exchange_rules import unclear
from .objective_pin_prevent_budget import take_answer
from .objective_pin_prevent_created import judge as created
from .objective_pin_prevent_existing import judge as existing
from .objective_pin_prevent_preflight import reserve


def _options(named, check, on_proof):
    result = {"check": check} if check is not None else {}
    if named["origin"] == "created" and on_proof is not None:
        result["on_proof"] = on_proof
    return result


def run(board, move, data, clock, start, seconds, check, on_proof):
    budget = reserve(board)
    named = data["pin_prevention"]
    verifier = {"existing": existing, "created": created}[named["origin"]]
    if unclear(board) or board.ep_square is not None or move not in board.legal_moves:
        raise ValueError
    if clock() - start > seconds:
        return None
    take_answer()
    status, why, proof = verifier(board, move, named, **_options(named, check, on_proof))
    if clock() - start > seconds:
        return None
    return status, why, proof, budget

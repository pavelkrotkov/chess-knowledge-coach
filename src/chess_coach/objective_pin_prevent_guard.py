"""Check a created-pin defense's legal and counterplay boundaries."""

from .fork_defense_safety import quiet_after, safe_material
from .mate_proof_moves import immediate_mates
from .pin_scan import MAX_MOVES


def prepare(board, move, *, check=None):
    if check is not None:
        check()
    after = quiet_after(board, move)
    if after is None or len(list(after.legal_moves)) > MAX_MOVES:
        return None, "defense_outside_supported_scope"
    if immediate_mates(after, **({"check": check} if check is not None else {})):
        return None, "other_immediate_mate_unresolved"
    return after, None


def safe(found, after, *, check=None):
    return (
        not found["proven"]
        and not found["uncertain"]
        and safe_material(after, **({"check": check} if check is not None else {}))
    )

"""Choose one fork window and its independent immutable source binding."""

from .opening_public_fork_later import bound as full_bound
from .opening_public_proof_evaluate import evaluate as evaluate
from .opening_public_proof_policies import choose as choose
from .opening_public_proof_versions import combined
from .opening_public_protection_policy import protection


def select(base, root, subject, deadline, kind, window):
    if kind == "protection":
        return protection(base, window=window), None
    if kind == "capture":
        return base, None
    if kind == "fork" and window == "initial":
        return combined(base), None
    full = full_bound(root, subject, deadline)
    return choose(base, full, kind, window), full


def validate_window(kind, window):
    allowed = {"pawn_endgame": {"terminal"}}.get(kind, {"initial", "continuation"})
    if window not in allowed:
        raise ValueError("invalid fork window")

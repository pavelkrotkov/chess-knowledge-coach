"""Find existing pins and verify captures after the pinned piece moves."""

from .pin_exposure_certificate import certificate
from .pin_geometry_ray import ray


def exposed(board, move, candidates, *, check=None):
    after = board.copy()
    after.push(move)
    tick = check or (lambda: None)
    for attacker, pin in candidates:
        tick()
        if move.from_square != pin["pinned"]:
            continue
        target = _target(after, attacker, move, pin)
        if target is not None:
            proof = certificate(after, attacker, target, pin, check)
            if proof:
                return proof
    tick()
    return None


def _target(after, attacker, move, pin):
    if pin["type"] == "relative_pin":
        return pin["rear"]
    current = ray(after, attacker, move.to_square)
    if current and current["type"] == "absolute_pin" and current["rear"] == pin["rear"]:
        return move.to_square
    return None

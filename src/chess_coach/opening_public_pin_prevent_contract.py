"""Qualify the same named pin on distinct bad and defensive roots."""

from .objective_pin_prevent_created import judge as created
from .objective_pin_prevent_existing import judge as existing
from .opening_public_mate_policy import check
from .opening_public_pin_prevent_recheck import recheck
from .opening_public_pin_prevent_scope import eligible


def _judge(board, move, named, deadline, charge):
    options = {"check": lambda: check(deadline)}
    if named["origin"] == "created":
        options["on_proof"] = charge
        return created(board.copy(stack=True), move, named, **options)
    if named["origin"] == "existing":
        return existing(board.copy(stack=True), move, named, **options)
    raise ValueError("pin origin unavailable")


def qualify(board, named, bad, good, start, deadline, charge=None):
    """Require a proved named bad root and a separately verified legal defense."""
    check(deadline)
    if not eligible(board, named, bad, good):
        return None
    failed = _judge(board, bad, named, deadline, charge)
    defended = _judge(board, good, named, deadline, charge)
    if failed[0] != "incorrect" or failed[2] is None or defended[0] != "correct":
        return None
    if not recheck(board, named, bad, good, failed, defended, start, deadline, charge):
        return None
    result = {
        "origin": named["origin"],
        "named": named,
        "bad": {"uci": bad.uci(), "san": board.san(bad), "reason": failed[1], "proof": failed[2]},
        "good": {"uci": good.uci(), "san": board.san(good), "reason": defended[1]},
        "independent_verifier": "pin-prevention-verifier-v1",
    }
    check(deadline)
    return result

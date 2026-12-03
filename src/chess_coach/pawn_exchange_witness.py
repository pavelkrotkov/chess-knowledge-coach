"""Validate the pawn-recapture witness and independently verify evidence."""

import math
import time
from collections.abc import Callable

import chess

from .material_exchange_rules import captures, ordinary_capture
from .pawn_exchange_history import _safe_board
from .pawn_exchange_types import Request, Result, _stop


def _recapture(
    supported: chess.Board,
    unsupported: chess.Board,
    pawn: int,
    target: int,
    check: Callable[[], None],
) -> chess.Move:
    reply = chess.Move(pawn, target)
    check()
    if (
        captures(supported, target) != [reply]
        or not ordinary_capture(supported, reply)
        or captures(unsupported, target)
    ):
        _stop("recapture")
    final = supported.copy(stack=True)
    final.push(reply)
    _safe_board(final)
    check()
    if captures(final, target):
        _stop("recapture")
    return reply


def verify(
    request: Request,
    proposed: Result,
    *,
    deadline: float,
    budget: list[int],
    clock: Callable[[], float] = time.monotonic,
) -> bool:
    """Independently rederive the full consequence before accepting evidence."""
    if type(proposed) is not Result or proposed.status != "supported":
        return False
    from .pawn_exchange_contract import assess

    actual = assess(request, deadline=deadline, budget=budget, clock=clock)
    if actual.status != "supported" or actual != proposed:
        return False
    try:
        now = clock()
        return math.isfinite(now) and now < deadline
    except (ValueError, TypeError, OverflowError):
        return False

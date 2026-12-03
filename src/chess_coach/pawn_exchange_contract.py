"""Offline evidence for one pawn-supported target-square exchange.

A supported result is conditional on the named opposing capture; it is not a
claim about forcing play, other defenses, global compensation or move quality.
The absolute deadline uses the caller's monotonic clock. The mutable one-item
counter is shared across both exchange branches and records consumed nodes;
the supplied board and its move stack are never mutated.

Verification reruns the bounded proof against the caller's current original
history. Each verification uses its own deadline and available node budget;
the evidence records the work and ceilings, not a process-local cutoff. This
pure check does not establish that an external source, review or stored
artifact is current; those checks remain the consumer's responsibility.
"""

import math
import time
from collections.abc import Callable

import chess

from .material_exchange_rules import MAX_EXCHANGE_NODES
from .pawn_exchange_evaluate import _proof
from .pawn_exchange_types import Request, Result, _stop, _Unknown


def _inputs(request: Request):
    if type(request) is not Request or type(request.board) is not chess.Board:
        _stop("input")
    pawn = chess.parse_square(request.pawn_square)
    target = chess.parse_square(request.target_square)
    kept = chess.Move.from_uci(request.supported_root)
    lost = chess.Move.from_uci(request.unsupported_root)
    capture = chess.Move.from_uci(request.capture_uci)
    if kept == lost:
        _stop("root")
    return pawn, target, kept, lost, capture


def assess(
    request: Request,
    *,
    deadline: float,
    budget: list[int],
    clock: Callable[[], float] = time.monotonic,
) -> Result:
    """Prove one local consequence or return an explicit unknown."""

    def check() -> None:
        now = clock()
        if not math.isfinite(now) or now >= deadline:
            _stop("deadline")

    try:
        if not math.isfinite(deadline):
            _stop("input")
        if type(budget) is not list or len(budget) != 1 or type(budget[0]) is not int:
            _stop("budget")
        if not 0 <= budget[0] <= MAX_EXCHANGE_NODES:
            _stop("budget")
        check()
        pawn, target, kept, lost, capture = _inputs(request)
        value = _proof(request.board, pawn, target, kept, lost, capture, budget, check)
        check()
        return Result("supported", None, value)
    except _Unknown as error:
        return Result("unknown", str(error), None)
    except (ValueError, TypeError, IndexError, KeyError, OverflowError):
        return Result("unknown", "input", None)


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
    actual = assess(request, deadline=deadline, budget=budget, clock=clock)
    if actual.status != "supported" or actual != proposed:
        return False
    try:
        now = clock()
        return math.isfinite(now) and now < deadline
    except (ValueError, TypeError, OverflowError):
        return False

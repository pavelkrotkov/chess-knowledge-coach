"""Dispatch bounded prevention proofs while preserving unknown outcomes."""

from .objective_capture_proof import unknown
from .objective_judge import _scope_reason
from .objective_pin_prevent_budget import BudgetExceeded, scope
from .objective_pin_prevent_work import run
from .objective_short_history import history_hash


def verify(
    board, move, request, events, clock, start, seconds, base, data, *, check=None, on_proof=None
):
    with scope():
        return _verify(
            board,
            move,
            request,
            events,
            clock,
            start,
            seconds,
            base,
            data,
            check=check,
            on_proof=on_proof,
        )


def _verify(
    board, move, request, events, clock, start, seconds, base, data, *, check=None, on_proof=None
):
    reason = _scope_reason(board, request, events)
    if reason:
        return unknown(base, reason)
    try:
        result = run(board, move, data, clock, start, seconds, check, on_proof)
    except BudgetExceeded:
        raise
    except (KeyError, TypeError, ValueError, IndexError):
        return unknown(base, "pin_prevention_unavailable")
    if result is None:
        return unknown(base, "timeout")
    status, why, proof, budget = result
    return {
        **base,
        "status": status,
        "reason": why,
        "history_hash": history_hash(board),
        "move": move.uci(),
        "san": board.san(move),
        "proof": proof,
        "work_reservation": budget,
    }

"""Inspect named prevention candidates without losing completed certificates."""

from .opening_public_skewer_prevention_budget import Budget, Incomplete
from .opening_public_skewer_prevention_example import example, request
from .opening_public_skewer_prevention_kernel import qualify
from .opening_public_skewer_prevention_nomination import captures, threats


def _position(board, recorded, context, budget):
    for defense, attacker in captures(board, recorded, budget):
        for anchor, threat, target, piece in threats(board, defense, budget):
            proposed = request(board, defense, attacker, anchor, threat, target, piece)
            certificate = qualify(proposed, budget)
            if certificate is None:
                continue
            value = example(*context, board, recorded, certificate)
            if value is None:
                budget.oversized += 1
                continue
            yield value


def scan(candidates, attributed, source, moves, rows, deadline):
    budget = Budget(deadline)
    first = None
    checked = 0
    incomplete = False
    active = False
    try:
        for ply, board, recorded in candidates:
            budget.check()
            checked += 1
            active = True
            context = (attributed, source, moves, rows, ply)
            for value in _position(board, recorded, context, budget):
                first = first or value
            active = False
        budget.check()
    except (Incomplete, TimeoutError):
        incomplete = True
    return {
        "example": first,
        "checked": checked,
        "unvisited": max(0, len(candidates) - checked),
        "unfinished": int(active),
        "probes": budget.probes,
        "calls": budget.calls,
        "oversized": budget.oversized,
        "unresolved": budget.unresolved,
        "incomplete": incomplete or bool(budget.oversized or budget.unresolved),
    }

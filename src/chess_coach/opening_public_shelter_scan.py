"""Inspect the same source history in two ordered bounded passes.

Stationary checking resources are examined first, then immediate mate contrasts.
A later interruption retains completed examples and reports unvisited work.
"""

import time

from .opening_public_shelter_budget import Budget, Incomplete
from .opening_public_shelter_scan_pass import run_pass


def scan(candidates, attributed, source, moves, rows, deadline):
    budget = Budget(deadline)
    start = time.monotonic()
    state = {"checked": 0, "entered": False, "oversized": 0, "example": None}
    incomplete = False
    try:
        context = (attributed, source, moves, rows)
        run_pass(candidates, context, budget, start, "resource", state)
        run_pass(candidates, context, budget, start, "mate", state)
        budget.check()
    except (Incomplete, TimeoutError):
        incomplete = True
    return {
        **state,
        "calls": budget.calls,
        "probes": budget.probes,
        "unresolved": budget.unresolved,
        "unvisited": max(0, len(candidates) * 2 - state["checked"] - int(state["entered"])),
        "incomplete": incomplete or bool(state["oversized"] or budget.unresolved),
    }

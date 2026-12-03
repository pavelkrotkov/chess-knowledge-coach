"""Build a source-attributed rook comparison from one verified public history."""

from .opening_public_fork_later_history import positions
from .opening_public_fork_windows import bounds
from .opening_public_mate_coverage import observation
from .opening_public_mate_game import _terminal
from .opening_public_rook_exchange import Limit, clock
from .opening_public_rook_history import example as make_example
from .opening_public_rook_scan import inspect


def _empty(row, binding, censored, deadline):
    first, _ = bounds(binding["ply"], row[1], "initial")
    ended = row[1] < first
    try:
        clock(deadline, [0])()
    except Limit:
        ended = False
    return {
        **observation(censored, ended=ended, incomplete=True),
        "applicable": 0,
        "exchange_nodes": 0,
    }


def inspect_game(db, row, binding, branch, start, deadline):
    source, moves, rows, candidates, censored, safe = positions(
        db, row, binding, branch, deadline, window="initial"
    )
    if not candidates:
        return _empty(row, binding, censored, deadline)
    if not safe and not _terminal(candidates, moves, row[2], censored):
        raise ValueError("rook history unavailable")
    budget = [0]
    found, state = inspect(candidates, moves, len(rows), budget, deadline)
    example = make_example(db, row, binding, source, moves, rows, *found) if found else None
    try:
        clock(deadline, budget)()
    except Limit:
        state["incomplete"] = True
        example = None
    value = observation(
        censored, example=example, analyzed=state["checked"], incomplete=state["incomplete"]
    )
    value["unsupported"] = int(state["unsupported"] or (state["applicable"] and example is None))
    value["applicable"] = int(state["applicable"])
    value["exchange_nodes"] = budget[0]
    return value

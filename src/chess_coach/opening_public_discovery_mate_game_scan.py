"""Preserve checked discoveries when later roots or positions expire."""

from .opening_public_discovery_mate_example import example
from .opening_public_discovery_mate_scan import inspect as inspect_roots
from .opening_public_mate_coverage import observation
from .opening_public_mate_policy import check


def scan(attribution, source, moves, rows, candidates, censored, start, deadline):
    total_roots = 0
    for number, (ply, board, recorded) in enumerate(candidates):
        try:
            check(deadline)
            answers, checked, unvisited, interrupted = inspect_roots(
                board, recorded, start, deadline
            )
        except TimeoutError:
            result = observation(censored, analyzed=bool(number), incomplete=True)
            return {
                **result,
                "interrupted": True,
                "roots_checked": total_roots,
                "positions_unvisited": len(candidates) - number,
            }
        total_roots += checked
        if answers:
            value = example(attribution, source, moves, rows, ply, board, recorded, answers)
            value.update(roots_checked=checked, roots_unvisited=unvisited, interrupted=interrupted)
            result = observation(censored, example=value, analyzed=True, incomplete=interrupted)
            return {
                **result,
                "interrupted": interrupted,
                "roots_checked": total_roots,
                "roots_unvisited": unvisited,
                "positions_unvisited": len(candidates) - number - 1,
            }
        if interrupted:
            result = observation(censored, analyzed=bool(number or checked), incomplete=True)
            return {
                **result,
                "interrupted": True,
                "roots_checked": total_roots,
                "roots_unvisited": unvisited,
                "positions_unvisited": len(candidates) - number - 1,
            }
    try:
        check(deadline)
    except TimeoutError:
        result = observation(censored, analyzed=True, incomplete=True)
        return {
            **result,
            "interrupted": True,
            "roots_checked": total_roots,
            "positions_unvisited": 0,
        }
    return {
        **observation(censored, analyzed=True),
        "interrupted": False,
        "roots_checked": total_roots,
        "positions_unvisited": 0,
    }

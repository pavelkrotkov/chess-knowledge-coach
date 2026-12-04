"""Scan source-ordered decisions while preserving interrupted coverage."""

from .opening_public_defense_observer import observe
from .opening_public_mate_coverage import observation
from .opening_public_mate_defense_example import example
from .opening_public_mate_policy import check


def scan(db, row, binding, source, moves, rows, candidates, censored, start, deadline):
    unknown = 0
    incomplete = False
    analyzed = False
    for number, (ply, board, recorded) in enumerate(candidates):
        entered = False
        try:
            check(deadline)
            entered = True
            observed = observe(board.copy(stack=True), recorded, deadline)
            analyzed = True
            if observed["status"] != "opportunity":
                unknown += 1
                incomplete |= observed.get("reason") in {
                    "pre_move_unavailable",
                    "alternative_limit",
                    "incomplete_alternatives",
                }
                continue
            value, interrupted = example(
                db,
                row,
                binding,
                source,
                moves,
                rows,
                ply,
                board,
                recorded,
                observed,
                start,
                deadline,
            )
        except TimeoutError:
            result = observation(censored, analyzed=analyzed, incomplete=True)
            return {
                **result,
                "unknown_observations": unknown,
                "nominated": number + int(entered),
                "positions_unvisited": len(candidates) - number - int(entered),
                "interrupted": True,
            }
        result = observation(
            censored, example=value, analyzed=True, incomplete=interrupted or incomplete
        )
        return {
            **result,
            "unknown_observations": unknown,
            "nominated": number + 1,
            "positions_unvisited": len(candidates) - number - 1,
            "interrupted": interrupted,
        }
    check(deadline)
    result = observation(censored, analyzed=bool(candidates), incomplete=incomplete)
    return {
        **result,
        "unknown_observations": unknown,
        "nominated": len(candidates),
        "positions_unvisited": 0,
        "interrupted": False,
    }

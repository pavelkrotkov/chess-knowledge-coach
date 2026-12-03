"""Inspect one public game with original-history and preloaded attribution."""

from .opening_public_fork_later_history import positions
from .opening_public_fork_windows import bounds
from .opening_public_mate_coverage import observation
from .opening_public_mate_game import _terminal
from .opening_public_skewer_prevention_example import attribution
from .opening_public_skewer_prevention_scan import scan


def inspect(db, row, binding, branch, deadline):
    window = binding["policy"]["skewer_prevention"]["window"]
    source, moves, rows, candidates, censored, safe = positions(
        db, row, binding, branch, deadline, window=window
    )
    if not candidates:
        first, _ = bounds(binding["ply"], row[1], window)
        return observation(censored, ended=row[1] < first, incomplete=True)
    if not safe and not _terminal(candidates, moves, row[2], censored):
        raise ValueError("original history unavailable")
    attributed = attribution(db, row, binding)
    result = scan(candidates, attributed, source, moves, rows, deadline)
    item = observation(
        censored,
        example=result["example"],
        analyzed=bool(result["checked"]),
        incomplete=result["incomplete"],
    )
    item["unsupported"] = int(
        result["checked"] > 0 and result["example"] is None and not result["incomplete"]
    )
    item.update(
        {
            name: result[name]
            for name in (
                "checked",
                "unvisited",
                "unfinished",
                "probes",
                "calls",
                "oversized",
                "unresolved",
            )
        }
    )
    return item

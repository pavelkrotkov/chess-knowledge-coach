"""Inspect and collect source-bound games with preloaded attribution."""

from .opening_public_discovery_defense_example import attribution
from .opening_public_discovery_defense_scan import scan
from .opening_public_fork_later_history import positions
from .opening_public_fork_windows import bounds
from .opening_public_mate_coverage import observation
from .opening_public_mate_game import _terminal


def inspect(db, row, binding, branch, family, deadline):
    window = binding["policy"][family]["window"]
    source, moves, rows, candidates, censored, safe = positions(
        db, row, binding, branch, deadline, window=window
    )
    if not candidates:
        first, _ = bounds(binding["ply"], row[1], window)
        return observation(censored, ended=row[1] < first, incomplete=True)
    if not safe and not _terminal(candidates, moves, row[2], censored):
        raise ValueError("original history unavailable")
    attributed = attribution(db, row, binding)
    result = scan(candidates, attributed, source, moves, rows, family, deadline)
    item = observation(
        censored,
        example=result["example"],
        analyzed=bool(result["finished"]),
        incomplete=result["incomplete"],
    )
    item["unsupported"] = int(
        result["finished"] > 0 and result["example"] is None and not result["incomplete"]
    )
    item.update(
        {
            key: result[key]
            for key in (
                "checked",
                "finished",
                "unvisited",
                "unfinished",
                "unresolved",
                "oversized",
                "no_nomination",
            )
        }
    )
    return item

"""Bind shelter evidence to a replayed, selected original public history."""

from .opening_public_fork_later_history import positions
from .opening_public_fork_windows import bounds
from .opening_public_mate_coverage import observation
from .opening_public_mate_game import _terminal
from .opening_public_shelter_scan import scan
from .opening_public_skewer_prevention_example import attribution


def inspect(db, row, binding, branch, deadline):
    window = binding["policy"]["king_shelter"]["window"]
    source, moves, rows, candidates, censored, safe = positions(
        db, row, binding, branch, deadline, window=window
    )
    if not candidates:
        first, _ = bounds(binding["ply"], row[1], window)
        return observation(censored, ended=row[1] < first, incomplete=True)
    if not safe and not _terminal(candidates, moves, row[2], censored):
        raise ValueError("original history unavailable")
    attributed = attribution(db, row, binding)
    value = scan(candidates, attributed, source, moves, rows, deadline)
    item = observation(
        censored,
        example=value["example"],
        analyzed=bool(value["checked"]),
        incomplete=value["incomplete"],
    )
    item["unsupported"] = int(
        value["checked"] > 0 and value["example"] is None and not value["incomplete"]
    )
    item.update(
        {
            key: value[key]
            for key in ("checked", "unvisited", "probes", "calls", "oversized", "unresolved")
        }
    )
    item["unfinished"] = int(value["entered"])
    return item

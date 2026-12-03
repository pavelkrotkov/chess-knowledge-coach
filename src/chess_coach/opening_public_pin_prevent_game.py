"""Inspect exact original histories separately for each prevention origin."""

from .opening_public_fork_later_history import positions
from .opening_public_fork_windows import bounds
from .opening_public_mate_coverage import observation
from .opening_public_mate_game import _terminal
from .opening_public_pin_prevent_scan import scan
from .opening_public_proof_replay import _attribution


def inspect(db, row, binding, move, origin, start, deadline, check, charge):
    window = binding["policy"]["pin_prevention"]["window"]
    source, moves, rows, candidates, censored, safe = positions(
        db, row, binding, move, deadline, window=window
    )
    if not candidates:
        first, _ = bounds(binding["ply"], row[1], window)
        return observation(censored, ended=row[1] < first, incomplete=True)
    if not safe and not _terminal(candidates, moves, row[2], censored):
        raise ValueError("pin prevention history unavailable")
    attribution = {}
    _attribution(db, row[0], row[2], binding, attribution)
    return scan(
        attribution,
        source,
        moves,
        rows,
        candidates,
        censored,
        origin,
        start,
        deadline,
        check,
        charge,
    )

"""Inspect a bounded public history for single-check discovered mates."""

from .opening_public_discovery_mate_game_scan import scan
from .opening_public_fork_later_history import positions
from .opening_public_fork_windows import bounds
from .opening_public_mate_coverage import observation
from .opening_public_mate_game import _terminal
from .opening_public_proof_replay import _attribution


def inspect(db, row, binding, branch, start, deadline):
    window = binding["policy"]["discovery_mate"]["window"]
    source, moves, rows, candidates, censored, safe = positions(
        db, row, binding, branch, deadline, window=window
    )
    if not candidates:
        first, _ = bounds(binding["ply"], row[1], window)
        return observation(censored, ended=row[1] < first, incomplete=True)
    if not safe and not _terminal(candidates, moves, row[2], censored):
        raise ValueError("discovered mate history unavailable")
    attribution = {}
    _attribution(db, row[0], row[2], binding, attribution)
    return scan(attribution, source, moves, rows, candidates, censored, start, deadline)

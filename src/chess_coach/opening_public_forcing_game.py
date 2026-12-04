"""Inspect one verified original game without inferring unvisited work."""

from .opening_public_forcing_scan import scan
from .opening_public_fork_later_history import positions
from .opening_public_fork_windows import bounds
from .opening_public_mate_game import _terminal
from .opening_public_proof_replay import _attribution


def _empty(censored):
    return {
        "analyzed": 0,
        "supported": 0,
        "unsupported": 0,
        "censored": int(censored),
        "preparation_incomplete": 0,
        "ended_before_window": 0,
        "example": None,
        "single": None,
        "categories": {},
        "contexts": {},
        "positions_examined": 0,
        "positions_unvisited": 0,
        "interrupted": False,
    }


def inspect(db, row, binding, branch, start, deadline):
    window = binding["policy"]["forcing_response"]["window"]
    source, moves, rows, candidates, censored, safe = positions(
        db, row, binding, branch, deadline, window=window
    )
    result = _empty(censored)
    if not candidates:
        first, _ = bounds(binding["ply"], row[1], window)
        result.update(ended_before_window=int(row[1] < first), preparation_incomplete=1)
        return result
    if not safe and not _terminal(candidates, moves, row[2], censored):
        raise ValueError("forcing history unavailable")
    attribution = {}
    _attribution(db, row[0], row[2], binding, attribution)
    return scan(attribution, source, moves, rows, candidates, start, deadline, result)

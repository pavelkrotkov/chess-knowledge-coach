"""Re-derive bounded WDL and promotion observations for an original public game."""

import time

from .opening_public_fork_windows import bounds as window_bounds
from .opening_public_mate_coverage import observation
from .opening_public_pawn_endgame_history import positions
from .opening_public_pawn_endgame_scan import scan
from .opening_public_proof_replay import _attribution
from .pawn_outcome_search import Budget
from .pawn_proof import MAX_NODES


def _check(deadline):
    if time.monotonic() >= deadline:
        raise TimeoutError("public pawn endgame deadline")


def inspect(db, row, binding, branch, start, deadline, tablebase):
    source, moves, rows, candidates = positions(db, row, binding, branch, deadline)
    first, _ = window_bounds(binding["ply"], row[1], "terminal")
    skipped = max(0, first - (binding["ply"] + 36)) if row[1] >= first else 0
    item = observation(bool(skipped), ended=row[1] < first, incomplete=row[1] < first)
    item.update(applicable=0, skipped_later_plies=skipped, nodes_used=0, uninspected_candidates=0)
    budget = Budget(MAX_NODES, check=lambda: _check(deadline))
    attribution = {}
    _attribution(db, row[0], row[2], binding, attribution)
    scan(
        attribution,
        binding,
        source,
        moves,
        rows,
        candidates,
        budget,
        item,
        start,
        deadline,
        tablebase,
    )
    item["analyzed"] = int(bool(candidates))
    item["nodes_used"] = budget.nodes
    try:
        _check(deadline)
    except TimeoutError:
        if item["example"] is None:
            raise
        item["interrupted"] = True
        item["preparation_incomplete"] = 1
        item["example"]["proof"]["interrupted"] = True
    return item

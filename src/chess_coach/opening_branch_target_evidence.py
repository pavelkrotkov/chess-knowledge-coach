"""Validate one owned recurrence row and its source without solving a proof."""

from .opening_branch_target_fact_rows import fact as bounded_fact
from .opening_branch_target_marker_bounds import bounded as marker_bounded
from .opening_branch_target_provenance import resolve
from .recurrence_game_cache import source


def item(db, learner, row, selected, cache, parts, excluded, budget):
    if not row["fields_bounded"]:
        return None, None, "evidence metadata exceeds bounds"
    occurrence = selected.get(row["game_id"])
    if occurrence is None or type(row["ply"]) is not int or row["ply"] <= occurrence["ply"]:
        return None, None, None
    if row["review_decision"] in {"reject", "revoke"}:
        excluded["review rejected or revoked"] += 1
        return None, None, None
    with budget.scope(snapshot=True):
        return _source_item(db, learner, row, selected, cache, parts, excluded, occurrence)


def _source_item(db, learner, row, selected, cache, parts, excluded, occurrence):
    if not marker_bounded(db, row):
        return None, None, "analysis marker exceeds bounds or is unavailable"
    game = source(db, learner, row, selected, cache, excluded)
    if game is None or game["key"] != occurrence["game_key"]:
        return None, None, "game source unavailable"
    fact = bounded_fact(db, row)
    if fact is None:
        return None, None, "linked fact unavailable or exceeds bounds"
    result, reason = resolve(db, row, fact, game, parts)
    return result, fact if result is not None else None, reason

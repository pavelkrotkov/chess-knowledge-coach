"""Accumulate game-level pawn coverage and bounded-work telemetry."""

from .opening_public_mate_coverage import coverage as base_coverage
from .opening_public_mate_coverage import record as base_record


def coverage(context, selected, more, binding):
    result = base_coverage(context, selected, more, binding, kind="pawn_activity")
    result["applicable"] = 0
    result["exchange_nodes"] = 0
    result["limit_games"] = dict.fromkeys(("nodes", "deadline", "pairs", "activity", "none"), 0)
    return result


def record(result, item):
    result["applicable"] += item.get("applicable", 0)
    result["exchange_nodes"] += item.get("nodes_used", 0)
    result["limit_games"][item.get("limit") or "none"] += 1
    base_record(result, item)

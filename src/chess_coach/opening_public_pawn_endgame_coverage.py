"""Account for earlier uninspected plies and checked later-game candidates."""

from .opening_public_fork_windows import bounds
from .opening_public_mate_coverage import coverage as base_coverage
from .opening_public_mate_coverage import record as base_record


def coverage(context, selected, more, binding):
    result = base_coverage(context, selected, more, binding, kind="pawn_endgame")
    result.update(applicable=0, nodes_used=0, uninspected_candidates=0)
    skipped = [
        max(0, bounds(binding["ply"], row[1], "terminal")[0] - (binding["ply"] + 36))
        for row in selected
        if row[1] >= binding["ply"] + 36
    ]
    result["skipped_later_plies"] = sum(skipped)
    result["censored"] = sum(value > 0 for value in skipped)
    return result


def record(result, item):
    result["interrupted"] |= item.get("interrupted", False)
    result["applicable"] += item["applicable"]
    result["nodes_used"] += item["nodes_used"]
    result["uninspected_candidates"] += item["uninspected_candidates"]
    base_record(result, item)


def incomplete(proof):
    return int(
        any(
            option["status"] == "unknown" or option.get("promotion") == "unknown"
            for option in proof["alternatives"]
        )
    )

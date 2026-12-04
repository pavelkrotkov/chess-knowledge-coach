"""Label game, position and bounded-work counts without adding families."""

from .opening_integrated_coverage_work import special


def units(result, kind):
    games = (
        "eligible",
        "selected",
        "analyzed",
        "supported",
        "unsupported",
        "censored",
        "preparation_incomplete",
        "ended_before_window",
        "excluded_context",
        "unknown_context",
        "other_mate_games",
        "unfinished_games",
        "applicable",
        "applicability_unknown",
        "entered",
        "unstarted",
        "short_records",
    )
    positions = (
        "positions_inspected",
        "positions_unvisited",
        "positions_examined",
        "positions_seen",
        "uninspected_candidates",
        "not_requested_positions",
        "not_qualified_positions",
        "unsupported_positions",
        "positions_available",
    )
    result_units = {name: "games" for name in games if name in result}
    result_units.update({name: "positions_or_observations" for name in positions if name in result})
    special(result_units, result, kind)
    for name, value in result.items():
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            result_units.setdefault(name, "unknown")
    return result_units

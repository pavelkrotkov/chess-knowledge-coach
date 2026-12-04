"""Project actual branch counters without copying worked proof histories."""

from .opening_integrated_coverage_nested import nested
from .opening_integrated_coverage_units import units

COUNTERS = (
    "status",
    "reason",
    "eligible",
    "selected",
    "analyzed",
    "supported",
    "unsupported",
    "incomplete",
    "preparation_incomplete",
    "censored",
    "ended_before_window",
    "excluded_context",
    "unknown_context",
    "more_eligible",
    "interrupted",
    "attempted",
    "checked",
    "unvisited",
    "unfinished",
    "probes",
    "calls",
    "oversized",
    "unresolved",
    "positions_inspected",
    "positions_unvisited",
    "positions_examined",
    "unfinished_games",
    "roots_nominated",
    "branch_proofs",
    "created_pin_proofs",
    "root_limit",
    "proof_limit",
    "roots",
    "geometries",
    "material",
    "mate",
    "applicable",
    "applicability_unknown",
    "exchange_nodes",
    "nodes_used",
    "uninspected_candidates",
    "skipped_later_plies",
    "other_mates",
    "other_mate_games",
    "positions_seen",
    "native_attempted",
    "native_completed",
    "native_qualified",
    "not_requested",
    "not_qualified",
    "not_requested_positions",
    "not_qualified_positions",
    "entered",
    "unstarted",
    "unsupported_positions",
    "witness_checked",
    "finished",
    "no_nomination",
    "positions_available",
    "unsupported_proofs",
    "short_records",
)


def _scalars(value):
    return {
        name: value[name]
        for name in COUNTERS
        if name in value
        and (value[name] is None or isinstance(value[name], (bool, int, float, str)))
    }


def branch(value, kind):
    if not isinstance(value, dict):
        return {"status": "unavailable", "reason": "unverified"}
    result = {**_scalars(value), **nested(value, _scalars, kind)}
    result["example_available"] = bool(value.get("example") or value.get("examples"))
    for name in ("reasons", "attempted_kinds"):
        if isinstance(value.get(name), list):
            result[name] = [item for item in value[name] if item is None or isinstance(item, str)]
    result["units"] = units(result, kind)
    return result

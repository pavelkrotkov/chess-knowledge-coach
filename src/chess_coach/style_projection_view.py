"""Keep the descriptive report and source links within a private projection."""

from .style_projection_budget import Unavailable
from .style_projection_context import outcomes

OBSERVATION_FIELDS = (
    "game_id",
    "position_id",
    "ply",
    "played_move",
    "game_outcome",
    "context",
    "allocation",
    "provenance",
    "choices",
    "eligible_dimensions",
    "same_search_gap_cp",
    "selection_id",
    "deep_job_id",
    "request_id",
    "attempt_number",
)


def _observations(report):
    seen = {}
    result = []
    for item in report["observations"]:
        key = (item["game_id"], item["position_id"])
        eligible = item.get("eligible_dimensions")
        dimensions = set(item["choices"] if eligible is None else eligible)
        previous = seen.setdefault(key, set())
        if previous & dimensions:
            raise Unavailable("duplicate decision dimension")
        previous.update(dimensions)
        result.append({name: item.get(name) for name in OBSERVATION_FIELDS})
    return result


def project(report):
    dimensions = report["dimensions"]
    if len(dimensions) != 19:
        raise Unavailable("dimension contract changed")
    guard = dimensions["protect_guard"]
    if guard["direction"] is not None or guard["trend"] is not None:
        raise Unavailable("guard direction unavailable")
    return {
        "version": report["version"],
        "dimensions": dimensions,
        "outcome_context": outcomes(report["observations"], dimensions),
        "coverage": report["coverage"],
        "selection_counts": report["selection_counts"],
        "checking_coverage": report["checking_coverage"],
        "protection_coverage": report["protection_coverage"],
        "purpose_coverage": report["purpose_coverage"],
        "purpose_schedule": report["purpose_schedule"],
        "allocations": report["allocations"],
        "early_center": report["early_center"],
        "center_control": report["center_control"],
        "observations": _observations(report),
        "sample_note": report["sample_note"],
        "familiarity_note": report["familiarity_note"],
        "trend_note": report["trend_note"],
        "transition_method": report["transition_method"],
        "center_method": report["center_method"],
        "checking_method": report["checking_method"],
        "defense_method": report["defense_method"],
        "protection_method": report["protection_method"],
    }

"""Bound saved analysis-marker inputs before legacy row materialization."""

from .opening_branch_target_analysis_bounds import _run
from .opening_branch_target_deep_bounds import _deep
from .opening_branch_target_stage_bounds import _stage
from .opening_explore_guard import require_bounded
from .recurrence_candidate_state import (
    DEFENSE_MAPPER,
    DISCOVERY_DEFENSE_MAPPER,
    DISCOVERY_MAPPER,
    DISCOVERY_MATERIAL_MAPPER,
    DISCOVERY_SUCCESS_MAPPER,
    FORK_MAPPER,
    MATERIAL_MAPPER,
    MATERIAL_SUCCESS_MAPPER,
    PIN_FAMILIES,
)

MARKER_MAPPERS = {
    DEFENSE_MAPPER,
    DISCOVERY_DEFENSE_MAPPER,
    DISCOVERY_MAPPER,
    DISCOVERY_MATERIAL_MAPPER,
    DISCOVERY_SUCCESS_MAPPER,
    FORK_MAPPER,
    MATERIAL_MAPPER,
    MATERIAL_SUCCESS_MAPPER,
    *PIN_FAMILIES,
}


def bounded(db, row):
    stored_proof = row["mapping_producer"] in {
        "bounded-mate-observation-mapper",
        "back-rank-observation-mapper",
    }
    marker = row["mapping_producer"] in MARKER_MAPPERS
    if not marker and not stored_proof:
        return True
    try:
        require_bounded(db, row["game_id"])
    except ValueError:
        return False
    stage = _stage(db, row["game_id"])
    if stage is None or stage[0] is None:
        return False
    if not _run(db, stage[0], row["game_id"], None, 2000):
        return False
    if stored_proof:
        from .opening_branch_target_stored_bounds import bounded as stored_bounded

        return stored_bounded(db, row["position_id"])
    return _deep(db, row)

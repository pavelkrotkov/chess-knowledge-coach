"""Bind a checked owned candidate to its source and currentness."""

from .fact_fingerprint import canonical, digest
from .opening_branch_target_current import current
from .opening_profile_owned_control import control
from .recurrence_candidates import candidate_with_fact


def bind(result, row, fact, game, state):
    result.update(
        currentness=state,
        nominal_control=control(game["row"]),
        mapping_run_id=row["mapping_run_id"],
        mapper_version=row["mapper_version"],
        fact_id=fact["id"],
        detector_run_id=fact["detector_run_id"],
        fact_sha256=digest(canonical(fact["payload"])),
    )


def resolve(db, row, fact, game, parts):
    result, reason, fact = candidate_with_fact(db, row, game, parts, _fact=fact)
    if reason:
        return None, reason
    state = current(db, row, result)
    if state not in {
        "marker matches",
        "marker matches; proof not replayed",
        "current",
        "stored proof current",
    }:
        return None, state
    if result["review"] not in {"accepted", "unreviewed"}:
        return None, "review unavailable"
    bind(result, row, fact, game, state)
    return result, None

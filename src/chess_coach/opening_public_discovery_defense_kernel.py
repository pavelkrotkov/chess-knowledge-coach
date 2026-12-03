"""Recompute recorded discovery-defense evidence and its immediate mate guard."""

import time

from .discovery_mate_success_observation import observe as mate
from .discovery_material_success_observation import observe as material
from .objective_defense_judge import judge
from .opening_public_discovery_defense_policy import MATE_SECONDS, MATERIAL, MATERIAL_SECONDS


def _within(deadline):
    now = time.monotonic()
    if now >= deadline:
        raise TimeoutError("discovery defense deadline")
    return now


def _observe(observer, board, move, deadline, local_seconds):
    now = _within(deadline)
    result = observer(
        board.copy(stack=True), move.uci(), started=min(now, deadline - local_seconds)
    )
    _within(deadline)
    return result


def qualify(board, move, family, deadline):
    observer = material if family == MATERIAL else mate
    local_seconds = MATERIAL_SECONDS if family == MATERIAL else MATE_SECONDS
    first = _observe(observer, board, move, deadline, local_seconds)
    if first is None:
        return None, None
    if first.get("outcome") != "success":
        return None, first.get("reason", "observer_unresolved")
    second = _observe(observer, board, move, deadline, local_seconds)
    if second != first:
        return None, "independent_observation_unavailable"
    now = _within(deadline)
    answer = judge(
        board.copy(stack=True), move, time.monotonic, now, min(local_seconds, deadline - now), {}
    )
    _within(deadline)
    if (
        answer.get("status") != "correct"
        or answer.get("legal_replies") != first["defense"]["legal_replies"]
    ):
        return None, "independent_defense_unavailable"
    return first, None

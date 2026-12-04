"""Freeze a verified Explorer occurrence and its original prefix hash."""

from .fact_fingerprint import canonical, digest
from .opening_branch_scope_types import Occurrence
from .opening_explore_nomination import MAX_PLIES
from .opening_explore_positions import MIN_PLY


def checked(item, histories):
    if not MIN_PLY <= item["ply"] <= MAX_PLIES:
        raise ValueError("branch outside opening window")
    key = (item["game_id"], item["position_id"])
    history = histories.get(key)
    if not isinstance(history, str) or len(history) != 64:
        raise ValueError("branch history unavailable")
    return Occurrence(
        item["game_id"],
        item["position_id"],
        item["game_key"],
        item["ply"],
        item["played_uci"],
        item["played_at"],
        history,
    )


def record(histories, game_id, position_id, board):
    if histories is not None:
        histories[(game_id, position_id)] = digest(
            canonical([move.uci() for move in board.move_stack])
        )

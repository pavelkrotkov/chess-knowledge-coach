"""Bounded immediate-mate defense observations on one original board."""

import time

from .back_rank_defense import MAX_NODES
from .back_rank_defense_choices import choices
from .back_rank_proposal import proposal
from .back_rank_scan import MAX_MOVES
from .objective_short_judge import DeadlineBudget
from .opening_public_defense_result import classify

VERSION = "public-immediate-mate-defense-observer-v1"


def observe(board, played, deadline):
    if played not in board.legal_moves or board.outcome(claim_draw=True):
        raise ValueError("decision unavailable")
    moves = sorted(board.legal_moves, key=lambda move: move.uci())
    budget = DeadlineBudget(MAX_NODES, time.monotonic, deadline)
    result = {
        "version": VERSION,
        "node_limit": MAX_NODES,
        "reply_limit": MAX_MOVES,
        "played": played.uci(),
    }
    if len(moves) > MAX_MOVES:
        return {**result, "status": "unknown", "reason": "alternative_limit"}
    candidates = proposal(board, budget, kind="all")
    if candidates is None:
        return {**result, "status": "unknown", "reason": "pre_move_unavailable"}
    items = choices(board, moves, budget)
    result.update(nodes=budget.nodes, alternatives=items, pre_move_candidates=sorted(candidates))
    if time.monotonic() >= deadline:
        raise TimeoutError("public mate deadline")
    if not _complete(items, moves):
        return {**result, "status": "unknown", "reason": "incomplete_alternatives"}
    return classify(result, candidates)


def _complete(items, moves):
    return len(items) == len(moves) and all(item["status"] == "complete" for item in items)

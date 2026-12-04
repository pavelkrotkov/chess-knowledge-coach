"""Independently verify mate and a named conditional legal escape."""

import time

from .king_safety_scan import scan
from .objective_defense_judge import judge


def judge_move(board, move, start, budget):
    budget.call()
    result = judge(board.copy(stack=True), move, time.monotonic, start, budget.deadline - start, {})
    budget.check()
    return result


def escape(board, move, mate, budget):
    observed = scan(board.copy(stack=True), move)
    budget.check()
    if observed["status"] != "complete":
        return None
    return next(
        (item for item in observed["checks"] if item["uci"] == mate and item["king_replies"]),
        None,
    )

"""Independently recheck a bounded promotion objective with the shared game account."""

import time

from .objective_promotion_contract import FORCE, NOW
from .objective_promotion_judge import judge


def assess(board, move, item, budget, start, deadline):
    objective = NOW if move.promotion else FORCE
    item["promotion_objective"] = objective
    results = []
    for _ in range(2):
        if not budget.visit():
            item["promotion"] = "unknown"
            return
        results.append(
            judge(
                board.copy(stack=True),
                move,
                objective,
                time.monotonic,
                start,
                deadline - start,
                {},
                budget=budget,
            )
        )
    first, second = results
    item["promotion"] = _status(first, second)
    if item["promotion"] == "supported" and "proof" in first:
        item["promotion_proof"] = first["proof"]


def _status(first, second):
    same = first.get("reason") == second.get("reason") and first.get("proof") == second.get("proof")
    if not same or first["status"] != second["status"]:
        return "unknown"
    return {"correct": "supported", "incorrect": "disproved"}.get(first["status"], "unknown")

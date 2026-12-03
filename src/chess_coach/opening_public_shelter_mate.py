"""Recheck a complete immediate-mate contrast and a conditional escape."""

from .opening_public_defense_observer import observe
from .opening_public_shelter_mate_choice import alternatives
from .opening_public_shelter_mate_verify import judge_move


def contrast(board, recorded, start, budget):
    budget.call()
    observed = observe(board.copy(stack=True), recorded, budget.deadline)
    budget.check()
    if observed["status"] != "opportunity":
        budget.unresolved += 1
        return None
    if observed["outcome"] != "allows":
        return None
    lost = judge_move(board, recorded, start, budget)
    if lost.get("reason") != "opponent_immediate_checkmate":
        budget.unresolved += 1
        return None
    return alternatives(board, recorded, observed, lost, start, budget)

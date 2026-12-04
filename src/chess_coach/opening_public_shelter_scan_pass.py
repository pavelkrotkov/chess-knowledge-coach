"""Run one deterministic observation pass over original source decisions."""

from .opening_public_shelter_mate import contrast
from .opening_public_shelter_resource import resource
from .opening_public_skewer_prevention_example import example


def run_pass(candidates, context, budget, start, mode, state):
    for ply, board, recorded in candidates:
        budget.check()
        state["entered"] = True
        proof = (
            resource(board, recorded, budget)
            if mode == "resource"
            else contrast(board, recorded, start, budget)
        )
        state["checked"] += 1
        state["entered"] = False
        if proof is None:
            continue
        value = example(*context, ply, board, recorded, proof)
        if value is None:
            state["oversized"] += 1
        elif state["example"] is None:
            state["example"] = value

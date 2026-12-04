"""Qualify and replay one added-defender recapture under the existing bounds."""

import time

from .material_exchange_rules import MAX_EXCHANGE_NODES
from .opening_public_forcing_guard_replay import replay
from .opening_public_mate_policy import check as within
from .style_guard_exchange import assess
from .style_protection_proof import PROOF_SECONDS
from .style_schedule_budget import BudgetExceeded


def qualify(board, move, target, deadline, state):
    if state["deadline"] is None:
        state["deadline"] = min(deadline, time.monotonic() + PROOF_SECONDS)

    def check():
        within(deadline)
        if time.monotonic() >= state["deadline"]:
            raise TimeoutError("guard deadline")

    def node():
        check()
        if state["nodes"][0] >= MAX_EXCHANGE_NODES:
            raise BudgetExceeded("guard node limit")

    try:
        guard_start = time.monotonic()
        result = assess(
            board.copy(stack=True),
            move,
            target,
            time.monotonic,
            guard_start,
            state["deadline"] - guard_start,
            state["nodes"],
            check,
            node,
        )
        witness = result.get("guard_witness")
        if witness is not None:
            replay(board, move, target, witness)
        check()
        return result
    except TimeoutError:
        within(deadline)
        return {"status": "unknown", "reason": "guard_deadline"}
    except BudgetExceeded:
        return {"status": "unknown", "reason": "guard_node_limit"}
    except (ValueError, TypeError, KeyError, IndexError):
        return {"status": "unknown", "reason": "guard_unavailable"}

"""Certify an exact attacker capture against one conditional royal skewer."""

import time

from .material_exchange_rules import MAX_EXCHANGE_NODES, MAX_EXCHANGE_PLIES
from .material_reply_guard import MAX_REPLIES, MIN_GAIN
from .skewer_game_proof import VERSION as SKEWER_VERSION
from .skewer_prevention_anchor import anchor_proof
from .skewer_prevention_defense import capture
from .skewer_prevention_history import replay
from .skewer_prevention_names import names
from .skewer_prevention_types import Certificate, Request, Result, Unavailable

VERSION = "named-skewer-attacker-prevention-v1"


def assess(request: Request, *, deadline, clock=time.monotonic):
    def check():
        if clock() >= deadline:
            raise TimeoutError

    try:
        check()
        board = replay(request, check)
        attacker, king, target = names(board, request)
        status, reason, san = capture(board, request, attacker, check)
        if status != "supported":
            return Result(status, reason)
        proof = anchor_proof(board, request, attacker, king, target, check)
        if proof is None:
            return Result("ambiguous", "skewer_unavailable")
        anchor_san, threat_san, replies = proof
        check()
        return Result(
            "supported",
            "conditional_named_capture",
            Certificate(
                VERSION,
                request,
                anchor_san,
                threat_san,
                san,
                replies,
                SKEWER_VERSION,
                (
                    ("prefix_moves", 512),
                    ("reply_limit", MAX_REPLIES),
                    ("exchange_nodes", MAX_EXCHANGE_NODES),
                    ("exchange_plies", MAX_EXCHANGE_PLIES),
                    ("minimum_gain", MIN_GAIN),
                ),
                "Conditional on the declared setup and distinct quiet anchor; no earlier origin, "
                "global safety, or all-defenses claim.",
            ),
        )
    except TimeoutError:
        return Result("ambiguous", "deadline")
    except Unavailable:
        return Result("ambiguous", "history_or_position_unavailable")
    except (ValueError, TypeError, AttributeError, IndexError):
        return Result("refused", "invalid_input")

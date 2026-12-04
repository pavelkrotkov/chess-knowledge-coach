"""Bind original source and versioned forcing-response proof limits."""

import chess

from .back_rank_scan import MAX_MOVES
from .material_exchange_rules import MAX_EXCHANGE_NODES, MAX_EXCHANGE_PLIES
from .material_reply_guard import MAX_REPLIES
from .objective_defense_judge import VERSION as MATE_VERIFIER
from .objective_defense_scan import MAX_NODES
from .objective_protection_judge import VERSION as PROTECTION_VERIFIER
from .opening_full_history_build import TRANSFORM
from .opening_public_fork_windows import WINDOW
from .opening_public_proof_source import MAX_GAMES
from .style_guard_inspect import VERSION as GUARD_VERIFIER
from .style_protection_proof import PROOF_SECONDS as GUARD_SECONDS

VERSION = "public-opening-forcing-response-v1"


def policy(identity, sha, window):
    if window not in {"initial", "continuation"}:
        raise ValueError("invalid forcing response window")
    details = {
        "version": VERSION,
        "mate_verifier": MATE_VERIFIER,
        "protection_verifier": PROTECTION_VERIFIER,
        "guard_verifier": GUARD_VERIFIER,
        "guard_seconds": GUARD_SECONDS,
        "mate_nodes": MAX_NODES,
        "mate_replies": MAX_MOVES,
        "protection_replies": MAX_REPLIES,
        "exchange_nodes": MAX_EXCHANGE_NODES,
        "exchange_plies": MAX_EXCHANGE_PLIES,
        "nomination": "recorded-plus-3-target-2-guard-1-capture-1-block-1-countercheck-v1",
        "max_rows": 9,
        "window": window,
        "positions": WINDOW,
        "games_per_branch": MAX_GAMES,
        "index_sha256": sha,
        "transform": TRANSFORM,
        "chess_version": chess.__version__,
    }
    return {
        **identity,
        "version": VERSION,
        "policy": {**identity["policy"], "forcing_response": details},
    }


def select(kind, selected, window):
    if not selected:
        return kind
    if kind != "capture" or window not in {"initial", "continuation"}:
        raise ValueError("invalid forcing response selection")
    return "forcing_response"

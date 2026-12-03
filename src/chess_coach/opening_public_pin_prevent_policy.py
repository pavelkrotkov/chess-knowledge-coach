"""Bind both named pin-prevention origins to one exact public history."""

import chess

from .material_exchange_rules import MAX_EXCHANGE_NODES, MAX_EXCHANGE_PLIES
from .objective_pin_prevent_contract import GOAL, OBJECTIVE, VERIFIER
from .opening_full_history_build import TRANSFORM
from .opening_public_fork_windows import WINDOW
from .opening_public_proof_source import MAX_GAMES
from .pin_proof import MAX_REPLIES
from .pin_scan import MAX_MOVES, MAX_PINS

VERSION = "public-opening-pin-prevention-v1"
ROOT_LIMIT = 8
PROOFS_PER_BRANCH = 8
PROOFS_PER_PREPARATION = 16


def select(kind, selected, window):
    if not selected:
        return kind
    if kind != "capture" or window not in {"initial", "continuation"}:
        raise ValueError("invalid pin prevention selection")
    return "pin_prevention"


def policy(identity, sha, window):
    if window not in {"initial", "continuation"}:
        raise ValueError("invalid pin prevention window")
    details = {
        "version": VERSION,
        "objective": OBJECTIVE,
        "goal": GOAL,
        "verifier": VERIFIER,
        "operation": "prevent",
        "origins": ["existing", "created"],
        "window": window,
        "positions": WINDOW,
        "games_per_branch": MAX_GAMES,
        "root_limit_per_role": ROOT_LIMIT,
        "root_order": "recorded-first-then-uci",
        "created_pin_proofs_per_branch": PROOFS_PER_BRANCH,
        "created_pin_proofs_per_preparation": PROOFS_PER_PREPARATION,
        "pin_root_moves": MAX_MOVES,
        "pin_candidates": MAX_PINS,
        "pin_replies": MAX_REPLIES,
        "exchange_nodes": MAX_EXCHANGE_NODES,
        "exchange_plies": MAX_EXCHANGE_PLIES,
        "index_sha256": sha,
        "transform": TRANSFORM,
        "chess_version": chess.__version__,
    }
    return {
        **identity,
        "version": VERSION,
        "policy": {**identity["policy"], "pin_prevention": details},
    }

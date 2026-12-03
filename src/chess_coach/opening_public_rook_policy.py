"""Bind public rook comparisons to the exact reference and proof limits."""

from typing import Any, TypedDict

import chess

from .material_exchange_rules import MAX_EXCHANGE_NODES, MAX_EXCHANGE_PLIES
from .opening_full_history_build import TRANSFORM
from .opening_public_fork_windows import WINDOW
from .opening_public_proof_source import MAX_GAMES, PROOF_SECONDS, SECONDS

VERSION = "public-opening-rook-file-v1"
CAPTURE_LIMIT = 8


class Comparison(TypedDict):
    """Immutable proof payload shape for the two source-matched roots."""

    rook: str
    ply: int
    frontier: int
    prefix_sha256: str
    full_history_sha256: str
    root_fen: str
    version: str
    limits: dict[str, Any]
    entry: dict[str, Any]
    alternative: dict[str, Any]


def policy(identity, sha, window):
    if window != "initial":
        raise ValueError("invalid rook file window")
    rook = {
        "objective": "conditional_rook_file_comparison",
        "version": VERSION,
        "window": window,
        "positions": WINDOW,
        "games_per_branch": MAX_GAMES,
        "index_sha256": sha,
        "transform": TRANSFORM,
        "chess_version": chess.__version__,
        "capture_limit": CAPTURE_LIMIT,
        "reply_scope": "within-inspected-frontier",
        "verification": "independent-original-prefix-replay",
        "alternative_selection": "same-rook-first-uci-v1",
        "exchange_nodes_per_game": MAX_EXCHANGE_NODES,
        "exchange_plies": MAX_EXCHANGE_PLIES,
        "scope": "same-history-conditional-activity-and-capture-refutation",
    }
    return {**identity, "version": VERSION, "policy": {**identity["policy"], "rook_file": rook}}


def supported(root):
    return any(item["gain"] > 0 for item in (root.get("captures") or [])) or (
        root.get("activity", {}).get("status") == "supported"
    )


def proof_limits():
    """Stable constraints recorded in every independently verified witness."""
    return {
        "positions": WINDOW,
        "games_per_branch": MAX_GAMES,
        "capture_limit": CAPTURE_LIMIT,
        "exchange_nodes": MAX_EXCHANGE_NODES,
        "exchange_plies": MAX_EXCHANGE_PLIES,
        "proof_seconds": PROOF_SECONDS,
        "shared_seconds": SECONDS,
        "reply_scope": "within-inspected-frontier",
        "alternative_selection": "same-rook-first-uci-v1",
        "chess_version": chess.__version__,
    }

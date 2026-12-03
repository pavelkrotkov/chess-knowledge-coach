"""Bind bounded pawn activity to its exact public-history reference."""

import chess

from .material_exchange_rules import MAX_EXCHANGE_NODES, MAX_EXCHANGE_PLIES
from .opening_full_history_build import TRANSFORM
from .opening_public_fork_windows import WINDOW
from .opening_public_proof_source import MAX_GAMES
from .pawn_exchange_types import VERSION as PROOF_VERSION

VERSION = "public-opening-pawn-activity-v1"


def policy(identity, sha, window):
    if window != "initial":
        raise ValueError("invalid pawn activity window")
    pawn = {
        "objective": "pawn_supported_local_activity",
        "version": VERSION,
        "proof_version": PROOF_VERSION,
        "window": window,
        "positions": WINDOW,
        "games_per_branch": MAX_GAMES,
        "index_sha256": sha,
        "transform": TRANSFORM,
        "chess_version": chess.__version__,
        "pawn_limit": 4,
        "piece_limit": 4,
        "root_limit": 8,
        "pairs_per_game": 16,
        "activity_per_game": 8,
        "exchange_nodes_per_game": MAX_EXCHANGE_NODES,
        "exchange_plies": MAX_EXCHANGE_PLIES,
        "ordering": "ply-pawn-piece-recorded-then-pawn-uci-v1",
        "scope": "same-position-conditional-activity-and-defense",
    }
    return {**identity, "version": VERSION, "policy": {**identity["policy"], "pawn_activity": pawn}}

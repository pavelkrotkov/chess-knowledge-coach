"""Bind later pawn-endgame observations to the full-history and local WDL sources."""

import chess

from .mate_proof_search import MAX_REPLIES
from .objective_promotion_contract import FORCE, NOW
from .objective_promotion_contract import VERIFIER as PROMOTION_VERIFIER
from .objective_promotion_contract import VERSION as PROMOTION_VERSION
from .opening_full_history_build import TRANSFORM
from .opening_public_fork_windows import WINDOW
from .opening_public_proof_source import MAX_GAMES
from .pawn_proof import MAX_NODES, MAX_PLIES
from .pawn_tables import MANIFEST_SHA256

VERSION = "public-opening-pawn-endgame-v1"


def policy(identity, sha, window):
    if window != "terminal":
        raise ValueError("invalid pawn endgame window")
    value = {
        "version": VERSION,
        "window": window,
        "window_rule": "last-36-after-decision-plus-36-v1",
        "positions": WINDOW,
        "games_per_branch": MAX_GAMES,
        "index_sha256": sha,
        "transform": TRANSFORM,
        "chess_version": chess.__version__,
        "proof": "pawn-proof-v2",
        "table_manifest_sha256": MANIFEST_SHA256,
        "nodes_per_game": MAX_NODES,
        "plies": MAX_PLIES,
        "claim_policy": "optional-claims-optimal-play",
        "promotion": {
            "version": PROMOTION_VERSION,
            "verifier": PROMOTION_VERIFIER,
            "objectives": {NOW: 1, FORCE: 3},
            "reply_limit": MAX_REPLIES,
            "nodes_per_game_shared": MAX_NODES,
        },
    }
    return {**identity, "version": VERSION, "policy": {**identity["policy"], "pawn_endgame": value}}

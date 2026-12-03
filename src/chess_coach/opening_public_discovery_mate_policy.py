"""Bind a single-check discovered mate to the exact public source."""

import chess

from .back_rank_scan import MAX_MOVES
from .discovery_contract import MAPPER, PRODUCER, SCOPE
from .discovery_contract import VERSION as DISCOVERY_VERSION
from .objective_contract import OBJECTIVE
from .objective_contract import VERSION as MATE_VERSION
from .opening_full_history_build import TRANSFORM
from .opening_public_fork_windows import WINDOW
from .opening_public_proof_source import MAX_GAMES

VERSION = "public-opening-single-discovered-mate-v1"


def select(kind, selected, window):
    if not selected:
        return kind
    if kind != "capture" or window not in {"initial", "continuation"}:
        raise ValueError("invalid discovered mate selection")
    return "discovery_mate"


def policy(identity, sha, window):
    if window not in {"initial", "continuation"}:
        raise ValueError("invalid discovered mate window")
    details = {
        "version": VERSION,
        "objective": OBJECTIVE,
        "mate_version": MATE_VERSION,
        "producer": PRODUCER,
        "mapper": MAPPER,
        "discovery_version": DISCOVERY_VERSION,
        "scope": SCOPE,
        "operation": "execute",
        "window": window,
        "positions": WINDOW,
        "games_per_branch": MAX_GAMES,
        "root_limit": MAX_MOVES,
        "root_order": "uci",
        "index_sha256": sha,
        "transform": TRANSFORM,
        "chess_version": chess.__version__,
        "alternatives": "all-legal-single-check-discovered-mates",
    }
    return {
        **identity,
        "version": VERSION,
        "policy": {**identity["policy"], "discovery_mate": details},
    }

"""Bind original-history shelter consequences to exact source and limits."""

import chess

from .back_rank_defense import MAX_NODES
from .back_rank_scan import MAX_MOVES
from .king_shelter_stationary import VERSION as STATIONARY_VERSION
from .material_exchange_rules import MAX_EXCHANGE_NODES, MAX_EXCHANGE_PLIES
from .material_reply_guard import MAX_REPLIES, MIN_GAIN
from .objective_defense_judge import VERSION as JUDGE_VERSION
from .objective_defense_scan import MAX_NODES as JUDGE_NODES
from .opening_full_history_build import TRANSFORM
from .opening_public_defense_observer import VERSION as OBSERVER_VERSION
from .opening_public_fork_windows import WINDOW
from .opening_public_proof_source import MAX_GAMES
from .opening_queue_files import MAX_BYTES
from .skewer_game_proof import VERSION as SKEWER_VERSION

VERSION = "public-opening-shelter-consequences-v1"
CALLS = 64
PROBES = 512


def select(kind, selected, window):
    if not selected:
        return kind
    if kind != "capture" or window not in {"initial", "continuation"}:
        raise ValueError("invalid shelter selection")
    return "king_shelter"


def policy(identity, sha, window):
    if window not in {"initial", "continuation"}:
        raise ValueError("invalid shelter window")
    details = {
        "version": VERSION,
        "stationary": STATIONARY_VERSION,
        "history": "legal standard-start original stack, no claimable draw or repetition",
        "geometry": "own king or shelter-zone pawn; actual two-rank zone and geometric attacks",
        "resource": "one unchanged actual checker, all legal evasions and off-target guard",
        "skewer": SKEWER_VERSION,
        "observer": OBSERVER_VERSION,
        "mate_verifier": JUDGE_VERSION,
        "window": window,
        "positions": WINDOW,
        "games_per_branch": MAX_GAMES,
        "calls_per_game": CALLS,
        "probes_per_game": PROBES,
        "example_bytes_limit": MAX_BYTES // 3,
        "observer_nodes": MAX_NODES,
        "judge_nodes": JUDGE_NODES,
        "reply_limit": MAX_MOVES,
        "skewer_reply_limit": MAX_REPLIES,
        "exchange_nodes": MAX_EXCHANGE_NODES,
        "exchange_plies": MAX_EXCHANGE_PLIES,
        "minimum_gain": MIN_GAIN,
        "ordering": "stationary-first-then-mate; recorded-first-then-uci",
        "mate_alternatives": "shelter-pawn-first-then-king, each in uci order",
        "index_sha256": sha,
        "transform": TRANSFORM,
        "chess_version": chess.__version__,
    }
    return {
        **identity,
        "version": VERSION,
        "policy": {**identity["policy"], "king_shelter": details},
    }

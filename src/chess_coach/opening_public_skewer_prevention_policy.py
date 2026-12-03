"""Bind named-attacker skewer prevention to the full public source."""

import chess

from .material_exchange_rules import MAX_EXCHANGE_NODES, MAX_EXCHANGE_PLIES
from .material_reply_guard import MAX_REPLIES, MIN_GAIN
from .opening_full_history_build import TRANSFORM
from .opening_public_fork_windows import WINDOW
from .opening_public_proof_source import MAX_GAMES
from .opening_queue_files import MAX_BYTES
from .skewer_game_proof import VERSION as SKEWER_VERSION
from .skewer_prevention import VERSION as KERNEL_VERSION

VERSION = "public-opening-skewer-prevention-v1"
CALLS_PER_GAME = 16
PROBES_PER_GAME = 512


def select(kind, selected, window):
    if not selected:
        return kind
    if kind != "capture" or window not in {"initial", "continuation"}:
        raise ValueError("invalid skewer prevention selection")
    return "skewer_prevention"


def policy(identity, sha, window):
    if window not in {"initial", "continuation"}:
        raise ValueError("invalid skewer prevention window")
    details = {
        "version": VERSION,
        "kernel": KERNEL_VERSION,
        "proof_version": SKEWER_VERSION,
        "objective": "conditional_named_attacker_capture",
        "window": window,
        "positions": WINDOW,
        "games_per_branch": MAX_GAMES,
        "calls_per_game": CALLS_PER_GAME,
        "geometry_probes_per_game": PROBES_PER_GAME,
        "example_bytes_limit": MAX_BYTES // 3,
        "root_order": "recorded-first-then-uci",
        "reply_limit": MAX_REPLIES,
        "exchange_nodes": MAX_EXCHANGE_NODES,
        "exchange_plies": MAX_EXCHANGE_PLIES,
        "minimum_gain": MIN_GAIN,
        "index_sha256": sha,
        "transform": TRANSFORM,
        "chess_version": chess.__version__,
    }
    return {
        **identity,
        "version": VERSION,
        "policy": {**identity["policy"], "skewer_prevention": details},
    }

"""Bind recorded discovery defenses to exact source and observer limits."""

import chess

from .back_rank_scan import MAX_MOVES as DEFENSE_REPLY_LIMIT
from .discovery_mate_success_contract import VERSION as MATE_VERSION
from .discovery_mate_success_observation import SECONDS as MATE_SECONDS
from .discovery_mate_success_probe import MAX_CANDIDATES as MATE_CANDIDATES
from .discovery_mate_success_probe import MAX_MOVES as MATE_MOVES
from .discovery_mate_success_witness import MAX_MOVES as MATE_WITNESSES
from .discovery_material_success_contract import VERSION as MATERIAL_VERSION
from .discovery_material_success_observation import SECONDS as MATERIAL_SECONDS
from .discovery_material_success_probe import MAX_CANDIDATES as MATERIAL_CANDIDATES
from .discovery_material_success_probe import MAX_MOVES as MATERIAL_MOVES
from .discovery_material_success_witness import MAX_MOVES as MATERIAL_WITNESSES
from .discovery_proof import MAX_REPLIES as DISCOVERY_REPLY_LIMIT
from .material_exchange_rules import MAX_EXCHANGE_NODES, MAX_EXCHANGE_PLIES
from .material_reply_guard import MAX_REPLIES as CAPTURE_REPLY_LIMIT
from .material_reply_guard import MIN_GAIN
from .objective_defense_judge import VERSION as DEFENSE_VERSION
from .objective_defense_scan import MAX_NODES as DEFENSE_NODES
from .opening_full_history_build import TRANSFORM
from .opening_public_fork_windows import WINDOW
from .opening_public_proof_source import MAX_GAMES
from .opening_queue_files import MAX_BYTES

MATERIAL = "discovery_material_prevention"
MATE = "discovery_mate_prevention"
SPECS = {
    MATERIAL: {
        "observer_version": MATERIAL_VERSION,
        "observer_seconds": MATERIAL_SECONDS,
        "probe_moves": MATERIAL_MOVES,
        "nominations": MATERIAL_CANDIDATES,
        "witness_moves": MATERIAL_WITNESSES,
    },
    MATE: {
        "observer_version": MATE_VERSION,
        "observer_seconds": MATE_SECONDS,
        "probe_moves": MATE_MOVES,
        "nominations": MATE_CANDIDATES,
        "witness_moves": MATE_WITNESSES,
    },
}


def select(kind, selected, window, family):
    if not selected:
        return kind
    if kind != "capture" or window not in {"initial", "continuation"}:
        raise ValueError("invalid discovery prevention selection")
    return family


def policy(identity, sha, window, family):
    if window not in {"initial", "continuation"} or family not in {MATERIAL, MATE}:
        raise ValueError("invalid discovery prevention window")
    version = f"public-opening-{family.replace('_', '-')}-v1"
    details = {
        "version": version,
        **SPECS[family],
        "operation": "prevent",
        "origin": "conditional-quiet-witness",
        "root_scope": "recorded",
        "window": window,
        "positions": WINDOW,
        "games_per_branch": MAX_GAMES,
        "defense_verifier": DEFENSE_VERSION,
        "defense_nodes": DEFENSE_NODES,
        "defense_reply_limit": DEFENSE_REPLY_LIMIT,
        "discovery_reply_limit": DISCOVERY_REPLY_LIMIT,
        "capture_reply_limit": CAPTURE_REPLY_LIMIT,
        "exchange_nodes": MAX_EXCHANGE_NODES,
        "exchange_plies": MAX_EXCHANGE_PLIES,
        "minimum_gain": MIN_GAIN,
        "position_order": "recorded-chronological",
        "witness_order": "uci",
        "example_bytes_limit": MAX_BYTES // 3,
        "index_sha256": sha,
        "transform": TRANSFORM,
        "chess_version": chess.__version__,
    }
    return {**identity, "version": version, "policy": {**identity["policy"], family: details}}

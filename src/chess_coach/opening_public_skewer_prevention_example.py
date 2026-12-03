"""Attach complete verified certificates to preloaded public attribution."""

import json

import chess

from .fact_fingerprint import canonical, digest
from .objective_short_history import history_hash
from .opening_public_proof_replay import _attribution
from .opening_queue_files import MAX_BYTES
from .skewer_prevention_types import Request


def attribution(db, row, binding):
    value = {}
    _attribution(db, row[0], row[2], binding, value)
    return value


def request(board, defense, attacker, anchor, threat, target, piece):
    root = board.root()
    if root.fen() != chess.Board().fen():
        raise ValueError("standard-start history required")
    return Request(
        root.fen(),
        tuple(move.uci() for move in board.move_stack),
        board.fen(),
        chess.square_name(defense.to_square),
        attacker.symbol(),
        chess.square_name(board.king(board.turn)),
        chess.square_name(target),
        piece.symbol(),
        anchor.uci(),
        threat.uci(),
        defense.uci(),
    )


def example(attributed, source, moves, rows, ply, board, recorded, certificate):
    value = {
        **attributed,
        "ply": ply,
        "side_to_move": "white" if board.turn else "black",
        "recorded_san": board.san(recorded),
        "source_identity": source,
        "history_hash": history_hash(board),
        "history_sha256": digest(canonical(rows[: ply - 1])),
        "full_history_sha256": digest(canonical(moves)),
        "certificate": certificate,
    }
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return value if len(raw) <= MAX_BYTES // 3 else None

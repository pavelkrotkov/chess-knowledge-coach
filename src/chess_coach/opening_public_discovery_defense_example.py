"""Attribute an independently checked defense to its complete public history."""

import json

from .fact_fingerprint import canonical, digest
from .objective_short_history import history_hash
from .opening_public_proof_replay import _attribution
from .opening_queue_files import MAX_BYTES


def attribution(db, row, binding):
    result = {}
    _attribution(db, row[0], row[2], binding, result)
    return result


def example(attributed, source, moves, rows, ply, board, recorded, proof):
    value = {
        **attributed,
        "ply": ply,
        "side_to_move": "white" if board.turn else "black",
        "recorded_uci": recorded.uci(),
        "recorded_san": board.san(recorded),
        "source_identity": source,
        "history_hash": history_hash(board),
        "history_sha256": digest(canonical(rows[: ply - 1])),
        "full_history_sha256": digest(canonical(moves)),
        "certificate": proof,
    }
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return value if len(raw) <= MAX_BYTES // 3 else None

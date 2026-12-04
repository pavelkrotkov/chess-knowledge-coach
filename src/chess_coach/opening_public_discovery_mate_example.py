"""Attribute one verified original-history discovery context."""

from .fact_fingerprint import canonical, digest
from .objective_short_history import history_hash


def example(attribution, source, moves, rows, ply, board, recorded, answers):
    return {
        **attribution,
        "source_identity": source,
        "ply": ply,
        "fen": board.fen(en_passant="fen", promoted=True),
        "side_to_move": "white" if board.turn else "black",
        "recorded_uci": recorded.uci(),
        "recorded_san": board.san(recorded),
        "history_hash": history_hash(board),
        "history_sha256": digest(canonical(rows[: ply - 1])),
        "full_history_sha256": digest(canonical(moves)),
        "alternatives": answers,
    }

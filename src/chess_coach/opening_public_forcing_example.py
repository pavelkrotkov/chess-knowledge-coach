"""Attribute original-history forcing-response observations."""

import chess

from .fact_fingerprint import canonical, digest
from .objective_short_history import history_hash


def example(attribution, source, moves, rows, ply, board, recorded, matrix):
    return {
        **attribution,
        "ply": ply,
        "fen": board.fen(en_passant="fen", promoted=True),
        "side_to_move": "white" if board.turn else "black",
        "recorded_uci": recorded.uci(),
        "recorded_san": board.san(recorded),
        "checkers": [chess.square_name(square) for square in board.checkers()],
        "source_identity": source,
        "history_hash": history_hash(board),
        "history_sha256": digest(canonical(rows[: ply - 1])),
        "full_history_sha256": digest(canonical(moves)),
        "matrix": matrix,
    }

"""Attribute a checked pawn-endgame result to its original public history."""

from .fact_fingerprint import canonical, digest
from .pawn_geometry import describe


def example(attribution, binding, source, moves, rows, ply, board, move, proof, budget):
    value = {
        "ply": ply,
        "fen": board.fen(),
        "side_to_move": binding["color"],
        "recorded_uci": move.uci(),
        "recorded_san": board.san(move),
        "proof": proof,
        "geometry": describe(board),
        "nodes_used": budget.nodes,
        "source_identity": source,
        "history_sha256": digest(canonical(rows[: ply - 1])),
        "full_history_sha256": digest(canonical(moves)),
    }
    return {**value, **attribution}

"""Classify owned fork-defense facts from their original decision."""

import chess


def subtype(row, fact, item):
    payload = fact.get("payload")
    if not isinstance(payload, dict):
        return None
    if (row["skill"], row["operation"], payload.get("kind")) != ("fork", "prevent", "fork_defense"):
        return None
    origins = {"positional_before_played": "pre_existing", "created_by_played_move": "created"}
    origin = origins.get(payload.get("threat_origin"))
    proof = payload.get("fork")
    if origin is None or not isinstance(proof, dict):
        return None
    return "knight_fork_" + origin if _knight(item, proof) else None


def _knight(item, proof):
    try:
        board = chess.Board(item["decision"]["pre_move_fen"])
        board.push(board.parse_uci(item["decision"]["played_move"]))
        move = board.parse_uci(proof["move"])
        piece = board.piece_at(move.from_square)
        return piece is not None and piece.piece_type == chess.KNIGHT and len(proof["targets"]) >= 2
    except (KeyError, TypeError, ValueError):
        return False

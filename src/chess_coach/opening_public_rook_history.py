"""Rebuild the complete legal source prefix before a selected public root."""

import chess

from .fact_fingerprint import canonical, digest
from .material_exchange_rules import unclear
from .opening_public_proof_replay import _attribution
from .opening_public_rook_policy import VERSION, proof_limits


def root(moves, ply, check):
    """Independently replay the original game up to its selected root."""
    if not isinstance(moves, list) or not 1 <= ply <= len(moves):
        raise ValueError("public history unavailable")
    board = chess.Board()
    for uci in moves[: ply - 1]:
        check()
        if board.outcome(claim_draw=False) is not None:
            raise ValueError("public history continues after terminal")
        board.push(board.parse_uci(uci))
    check()
    return board


def example(db, row, binding, source, moves, rows, ply, board, recorded, proof):
    value = {
        "ply": ply,
        "fen": board.fen(),
        "side_to_move": binding["color"],
        "recorded_uci": recorded.uci(),
        "recorded_san": board.san(recorded),
        "proof": proof,
        "history_sha256": digest(canonical(rows[: ply - 1])),
        "full_history_sha256": digest(canonical(moves)),
        "source_identity": source,
    }
    _attribution(db, row[0], row[2], binding, value)
    return value


def available(board, check):
    """Reject draw-sensitive or en-passant states before local consequences."""
    check()
    result = board.ep_square is None and not unclear(board.copy(stack=True))
    check()
    return result


def witness_identity(moves, ply, frontier, board):
    """Bind the selected root to exact original history and proof policy."""
    return {
        "ply": ply,
        "frontier": frontier,
        "prefix_sha256": digest(canonical(moves[: ply - 1])),
        "full_history_sha256": digest(canonical(moves)),
        "root_fen": board.fen(en_passant="fen"),
        "version": VERSION,
        "limits": proof_limits(),
    }

"""Inspect conditional rook captures after one named legal reply."""

import chess

from .material_exchange import exchange
from .opening_public_rook_exchange import Limit
from .opening_public_rook_history import available
from .opening_public_rook_policy import CAPTURE_LIMIT


def _reply_board(board, square, reply, check):
    if reply is None or reply not in board.legal_moves:
        return None
    if any((board.is_castling(reply), reply.promotion, board.is_en_passant(reply))):
        return None
    after = board.copy(stack=True)
    after.push(reply)
    if after.piece_at(square) != chess.Piece(chess.ROOK, after.turn):
        return None
    return after if available(after, check) else None


def activity(board, square, reply, budget, check):
    """Inspect captures by the same rook after one named legal opponent reply."""
    after = _reply_board(board, square, reply, check)
    if after is None:
        return {"status": "unavailable"}
    options = sorted(
        after.generate_legal_captures(from_mask=chess.BB_SQUARES[square]),
        key=chess.Move.uci,
    )
    if len(options) > CAPTURE_LIMIT:
        raise Limit("captures")
    for move in options:
        check()
        gain = exchange(after, move, budget=budget, check=check)
        check()
        if gain is None:
            return {"status": "unavailable"}
        if gain > 0:
            return {
                "status": "supported",
                "reply_uci": reply.uci(),
                "capture_uci": move.uci(),
                "capture_san": after.san(move),
                "gain": gain,
                "beneficiary": "white" if after.turn else "black",
                "basis": "capture_after_named_reply",
            }
    return {"status": "checked", "reply_uci": reply.uci()}

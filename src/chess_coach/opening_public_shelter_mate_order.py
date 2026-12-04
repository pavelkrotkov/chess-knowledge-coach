"""Keep complete mate alternatives in deterministic shelter-pawn-first order."""

import chess


def qualified(item):
    return item["status"] == "complete" and not item["back_rank"] and not item["other_mates"]


def order(board, item):
    move = board.parse_uci(item["move"]["uci"])
    return board.piece_type_at(move.from_square) != chess.PAWN, move.uci()

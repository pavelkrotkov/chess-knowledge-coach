"""Check every defense and the named immediate material capture."""

from .material_lines import material
from .material_reply_guard import MAX_REPLIES
from .skewer_game_capture import capture as _capture


def witness(board, move, after, target, piece, deadline, clock):
    if after.is_game_over(claim_draw=True):
        return None
    replies = sorted(after.legal_moves, key=lambda reply: reply.uci())
    if not 0 < len(replies) <= MAX_REPLIES:
        return None
    initial, line = material(board, board.turn), None
    for reply in replies:
        if clock() >= deadline:
            return None
        result = _capture(after, reply, move.to_square, target, piece, board.turn, initial)
        if result is None or clock() >= deadline:
            return None
        line = line or result
    return line, len(replies)

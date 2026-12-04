"""Validate the exact recorded major-mate line within its inspected frontier."""

from .opening_public_major_mate_example import major
from .opening_public_mate_policy import check
from .public_training_line import validate_line
from .style_history_lines import history_safe


def recorded(board, moves, deadline):
    if not 1 <= len(moves) <= 64:
        return None
    current = board.copy(stack=True)
    san = []
    for uci in moves:
        check(deadline)
        if not history_safe(current):
            return None
        move = current.parse_uci(uci)
        if move.promotion:
            return None
        san.append(current.san(move))
        current.push(move)
    if not major(current) or current.turn == board.turn:
        return None
    line = " ".join(moves)
    if validate_line(board.copy(stack=True), line, "checkmate") != line:
        raise ValueError("recorded mate line differs")
    check(deadline)
    return {"moves": line, "san": san, "plies": len(moves)}

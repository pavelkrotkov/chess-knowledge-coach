"""Validate an early board and each original legal stored move."""

from .fact_fingerprint import canonical, digest
from .opening_storage import position_key
from .style_history_lines import history_safe

TURNS = {"white": (1, 3), "black": (2,)}


def _early(board, row, color, ply):
    if ply not in TURNS[color] or ("white" if board.turn else "black") != color:
        return None
    if not history_safe(board):
        raise ValueError("early opening history unavailable")
    path = tuple(move.uci() for move in board.move_stack)
    return position_key(board), path, row["uci"], row["id"], ply, digest(canonical(path))


def _verify_move(board, row, move, ply):
    if row["ply"] != ply or row["uci"] != move.uci() or move not in board.legal_moves:
        raise ValueError("stored move does not match game PGN")

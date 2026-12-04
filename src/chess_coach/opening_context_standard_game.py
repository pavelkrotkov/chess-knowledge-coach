"""Parse one bounded genuine Standard starting-position history."""

import io

import chess
import chess.pgn

from .style_history_visitor import visitor
from .style_schedule_budget import history_budget


def _parsed(game, deadline):
    with history_budget(deadline=deadline):
        parsed = chess.pgn.read_game(io.StringIO(game["pgn"]), Visitor=visitor())
    if parsed is None or parsed.errors or game["variant"] != "Standard":
        raise ValueError("opening history unavailable")
    board = parsed.board()
    if type(board) is not chess.Board or board.chess960:
        raise ValueError("opening history unavailable")
    if board.fen() != chess.Board().fen() or not board.is_valid():
        raise ValueError("opening history unavailable")
    return parsed, board

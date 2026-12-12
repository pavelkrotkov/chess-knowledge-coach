"""Select and display one position from the owner's current repertoire sample."""

from itertools import islice

import chess

from .recurrence_snapshot import read_snapshot
from .repertoire import repertoire_report
from .web_board import board_rows, pieces_by_side

EXAMPLE_LIMIT = 5


def practice(db, learner, index):
    with read_snapshot(db):
        report = repertoire_report(db, learner)
        examples = list(islice(filter(_playable, report["games"]), EXAMPLE_LIMIT))
        return [_label(game) for game in examples], (
            _exercise(db, examples[index - 1]) if index <= len(examples) else None
        )


def _playable(game):
    if not game["position_id"] or game["classification_stale"]:
        return False
    board = chess.Board(game["opening_positions"][-1]["key"])
    return board.is_valid() and bool(board.legal_moves)


def _label(game):
    return {"opening": game["opening"]["name"], "side": game["color"].title()}


def _exercise(db, game):
    position = db.connection.execute(
        "SELECT fen FROM positions WHERE game_id=? AND id=?", (game["id"], game["position_id"])
    ).fetchone()
    if position is None:
        raise ValueError("missing opening position")
    # The report key omits the FEN move counter needed to number a setup game.
    fen = position["fen"]
    board = chess.Board(fen)
    grid = board_rows(fen)
    line = _numbered_line(game["line"], board.ply())
    return {
        **_label(game),
        "turn": "White" if board.turn else "Black",
        "line": line,
        "board": grid,
        "pieces": pieces_by_side(grid),
    }


def _numbered_line(moves, next_ply):
    first_ply = next_ply - len(moves)
    return [
        f"{ply // 2 + 1}{'...' if ply % 2 else '.'} {san}"
        for ply, san in enumerate(moves, start=first_ply)
    ]

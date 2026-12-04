"""Validate bounded original histories and retain actual early occurrences."""

from .opening_context_history_validation import TURNS as TURNS
from .opening_context_history_validation import _early, _verify_move


def reconstruct(db, game, board, parsed, color, budget):
    rows = db.connection.execute(
        "SELECT id,ply,uci,fen FROM positions WHERE game_id=? ORDER BY ply", (game["id"],)
    ).fetchall()
    nodes = list(parsed.mainline())
    if len(rows) != len(nodes):
        raise ValueError("stored positions do not match game PGN")
    found, moves = [], []
    for ply, (row, node) in enumerate(zip(rows, nodes, strict=True), 1):
        budget.check()
        move = node.move
        _verify_move(board, row, move, ply)
        occurrence = _early(board, row, color, ply)
        if occurrence is not None:
            found.append(occurrence)
        moves.append(row["uci"])
        board.push(move)
        if ply <= 3 and row["fen"] != board.fen():
            raise ValueError("early stored position differs")
    if not found:
        raise ValueError("opening history unavailable")
    return found, moves

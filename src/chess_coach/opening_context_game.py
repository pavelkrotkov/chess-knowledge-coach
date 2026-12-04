"""Bind validated early occurrences to the canonical original game."""

from .learner_identity import learner_color
from .learner_time import observation_time
from .mastery_game_identity import identity
from .mastery_position import position_key as mastery_position
from .opening_branch_early_occurrence import TURNS as TURNS
from .opening_branch_early_occurrence import reconstruct
from .opening_branch_scope_types import Occurrence
from .opening_context_standard_game import _parsed
from .opening_explore_guard import require_bounded
from .pipeline_inputs import game_input


def game(db, learner, selected, color, budget):
    require_bounded(db, selected["id"])
    row = db.connection.execute("SELECT * FROM games WHERE id=?", (selected["id"],)).fetchone()
    if row is None or learner_color(row, learner) != color:
        raise ValueError("opening game unavailable")
    parsed, board = _parsed(row, budget.expires)
    initial = mastery_position(board)
    found, moves = reconstruct(db, row, board, parsed, color, budget)
    key = identity(initial, moves, row["white"], row["black"], observation_time(row["pgn"]))
    occurrences = [
        (
            parent,
            path,
            Occurrence(
                selected["id"], position, key, ply, move, selected["projected_start"], history
            ),
        )
        for parent, path, move, position, ply, history in found
    ]
    values = [(parent, path, move) for parent, path, move, *_ in found]
    return values, game_input(db, selected["id"]), key, occurrences

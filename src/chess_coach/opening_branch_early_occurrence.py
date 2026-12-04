"""Recheck one actual early-context occurrence from its full owned history."""

from typing import cast

import chess

from .fact_fingerprint import canonical, digest
from .learner_context import decision_context_boards
from .mastery_game_lookup import decisions_for_game
from .opening_branch_scope_types import Occurrence
from .opening_context_game import TURNS
from .opening_storage import position_key
from .style_history_lines import history_safe


def _matching(context, board, decision, color, parent, path):
    if decision is None:
        return False
    checks = (
        bool(context["subject"]),
        context["learner_color"] == color,
        context["ply"] in TURNS[color],
        board.root().fen() == chess.Board().fen(),
        tuple(move.uci() for move in board.move_stack) == tuple(path),
        position_key(board) == parent,
        history_safe(board),
        decision["pre_move_fen"] == board.fen(),
        decision["played_move"] == context["played_move"],
    )
    return all(checks)


def checked(db, learner, game, candidate, color, parent, path, budget):
    with budget.scope(snapshot=True):
        decisions = decisions_for_game(db, game["id"], learner)
        contexts = decision_context_boards(db, game["id"], learner=learner)
        found = next(
            (pair for pair in contexts if pair[0]["position_id"] == candidate["position_id"]), None
        )
        if found is None or not decisions:
            raise ValueError("early occurrence unavailable")
        context, board = found
        decision = decisions.get(context["position_id"])
        if decision is None or not _matching(context, board, decision, color, parent, path):
            raise ValueError("early occurrence changed")
        history = digest(canonical([move.uci() for move in board.move_stack]))
        return Occurrence(
            game["id"],
            cast(int, context["position_id"]),
            decision["game_key"],
            cast(int, context["ply"]),
            cast(str, context["played_move"]),
            game["projected_start"],
            history,
        )

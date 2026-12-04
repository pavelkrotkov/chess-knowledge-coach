"""Independently certify one single-check discovered mate."""

import time
from functools import partial

import chess

from .objective_judge import judge
from .opening_public_discovery_mate_geometry import discovery
from .opening_public_mate_policy import check


def qualify(board, move, recorded, start, deadline):
    tick = partial(check, deadline)
    candidate = discovery(board, move, tick)
    if candidate is None:
        return None
    checker, proofs = candidate
    verified = judge(
        board.copy(stack=True),
        move,
        {"learner_color": "white" if board.turn else "black"},
        [],
        time.monotonic,
        start,
        deadline - start,
        {},
    )
    tick()
    if verified["status"] != "correct" or verified["reason"] != "immediate_checkmate":
        return None
    for item in proofs:
        item["slider_piece"] = chess.piece_name(
            board.piece_type_at(chess.parse_square(item["slider"]))
        )
    return {
        **verified,
        "recorded": move == recorded,
        "moving_piece": chess.piece_name(board.piece_type_at(move.from_square)),
        "checkers": [checker],
        "discoveries": proofs,
    }

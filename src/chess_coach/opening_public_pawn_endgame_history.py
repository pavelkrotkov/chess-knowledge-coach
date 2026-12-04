"""Replay the exact standard-start history, including legal promotions."""

import time

import chess

from .opening_full_history_input import load, verified_move
from .opening_public_fork_windows import bounds
from .opening_storage import position_key


def positions(db, row, binding, branch, deadline):
    source, moves = load(db, row[0], row[1])
    first, last = bounds(binding["ply"], row[1], "terminal")
    decision = {"ply": binding["ply"], "catalog": {"parent": binding["source"]["parent"]}}
    board, rows, candidates = chess.Board(), [], []
    for ply, uci in enumerate(moves[:last], 1):
        if time.monotonic() >= deadline:
            raise TimeoutError("public pawn endgame deadline")
        if not board.is_valid():
            raise ValueError("public history unavailable")
        move = verified_move(board, uci, ply, decision, branch)
        rows.append((ply, position_key(board), uci, board.san(move)))
        if ply >= first and ("white" if board.turn else "black") == binding["color"]:
            candidates.append((ply, board.copy(stack=True), move))
        board.push(move)
    return source, moves, rows, candidates

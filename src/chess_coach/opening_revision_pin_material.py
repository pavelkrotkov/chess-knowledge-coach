"""Describe a stored named-pin contrast as a bounded worked example."""

import chess

from .opening_branch_target_reference import _example
from .opening_revision_pin_certificate import certified


def pin(value, target, branch):
    example = _example(value, target, "pin_prevention", branch)
    if example is None:
        return None
    try:
        proof = example["proof"]
        named, bad, good = proof["named"], proof["bad"], proof["good"]
        capture = bad["proof"]
        board = chess.Board(example["fen"])
        bad_move, good_move = board.parse_uci(bad["uci"]), board.parse_uci(good["uci"])
        if bad_move not in board.legal_moves or good_move not in board.legal_moves:
            return None
        after = board.copy()
        after.push(bad_move)
        reply = after.parse_uci(capture["move"])
        if not certified(board, after, reply, named, bad, good, proof):
            return None
        return {
            "kind": "pin_prevention",
            "move": good["san"],
            "bad_move": bad["san"],
            "targets": [named["pinned"], named["rear"]],
            "reply": capture["san"],
            "consequence": capture["boundary"],
            "source": example["source"],
            "ply": example["ply"],
            "history_sha256": example["history_sha256"],
            "license": value["reference"]["license"],
            "license_url": value["reference"]["license_url"],
            "coverage_complete": False,
        }
    except (KeyError, TypeError, ValueError, IndexError):
        return None

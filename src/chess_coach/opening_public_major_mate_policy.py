"""Bind major-piece mate tasks to exact public history and proof limits."""

from .opening_public_mate_policy import policy as mate_policy

VERSION = "public-opening-major-piece-mate-v1"


def policy(identity, sha, window):
    value = mate_policy(identity, sha, window)
    major = {
        **value["policy"]["mate"],
        "version": VERSION,
        "objective": "observed-major-piece-terminal-checkmate",
        "immediate_objective": value["policy"]["mate"]["objective"],
        "alternatives": "all-legal-immediate-major-piece-mates",
        "classifier": "terminal-rook-or-queen-check",
        "recorded_line_plies": 64,
        "line_scope": "recorded-legal-terminal-not-forced",
    }
    policies = {key: item for key, item in value["policy"].items() if key != "mate"}
    return {**value, "version": VERSION, "policy": {**policies, "major_mate": major}}

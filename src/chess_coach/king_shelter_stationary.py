"""Versioned, same-history stationary-checker conditional skewer proof."""

from dataclasses import asdict

import chess

from .king_shelter_stationary_geometry import geometry as identify
from .skewer_prevention_branches import branches

VERSION = "stationary-shelter-checker-v1"


def assess(board, move, check):
    """Return a complete local certificate or None; never mutate the source board."""
    check()
    value = identify(board, move)
    if value is None:
        return None
    after, square, king, target, rear, geometry = value
    replies = branches(board, after, square, target, rear, check)
    check()
    if replies is None:
        return None
    return {
        "version": VERSION,
        "root": move.uci(),
        "root_san": board.san(move),
        "checker": chess.square_name(square),
        "checker_piece": board.piece_at(square).symbol(),
        "king": chess.square_name(king),
        "rear": chess.square_name(target),
        "rear_piece": rear.symbol(),
        "before": geometry[0],
        "after": geometry[1],
        "replies": [asdict(reply) for reply in replies],
        "boundary": "conditional local material consequence; further safety unknown",
    }


def verify(board, move, certificate, check):
    """Rerun the complete all-reply proof under the same outer deadline."""
    return certificate is not None and assess(board, move, check) == certificate

"""Named pin-prevention facts and their checked public counterparts."""

import chess


def _roles(board, named):
    pieces = [
        board.piece_at(chess.parse_square(named[key])) for key in ("attacker", "pinned", "rear")
    ]
    if any(piece is None for piece in pieces):
        return False
    colors = [piece.color for piece in pieces]
    return board.is_valid() and colors == [not board.turn, board.turn, board.turn]


def _pin(value, target, color, branch):
    origins = value.get("branches", {}).get(branch, {}).get("origins", {})
    example = origins.get(target["origin"], {}).get("example")
    if not isinstance(example, dict):
        return False
    try:
        named = example["proof"]["named"]
        board = chess.Board(example["fen"])
        side = "white" if board.turn else "black"
        return (
            side == color
            and named["origin"] == target["origin"]
            and named["kind"] == target["skill"]
            and _roles(board, named)
        )
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        return False

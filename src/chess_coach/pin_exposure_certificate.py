"""Build a concrete exposed-pin capture certificate."""

import chess

from .material_lines import material
from .pin_capture import capture


def certificate(after, attacker, target, pin, check):
    options = {"check": check} if check is not None else {}
    witness = capture(after, attacker, target, after.turn, material(after, after.turn), **options)
    if not witness:
        return None
    target_move = chess.Move.from_uci(witness)
    completed = after.copy()
    completed.push(target_move)
    mate = completed.is_checkmate()
    return {
        "mode": "exposure" if pin["type"] == "relative_pin" else "pinned_capture",
        "type": pin["type"],
        "move": witness,
        "san": after.san(target_move),
        "pinner": chess.square_name(attacker),
        "pinned": chess.square_name(pin["pinned"]),
        "rear": chess.square_name(pin["rear"]),
        "mate": mate,
        "minimum_gain": None if mate else 3,
        "boundary": "legal capture of exposed rear target and all immediate replies",
    }

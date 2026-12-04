"""Classify owned pin-prevention origin and named source roles."""

import chess

from .objective_pin_prevent_origin import binding
from .opening_branch_target_pin import _roles


def _origin(row, item, fact):
    try:
        payload = fact["payload"]
        if payload["proof"]["mode"] not in {"exposure", "pinned_capture"}:
            return None
        board = chess.Board(item["decision"]["pre_move_fen"])
        named = binding(board, {"context": item["decision"]}, payload)
        if (named["origin"], named["kind"]) != ("existing", row["skill"]):
            return None
        return "existing" if _roles(board, named) else None
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        return None

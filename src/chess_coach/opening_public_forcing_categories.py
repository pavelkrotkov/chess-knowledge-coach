"""Identify separately qualified forcing-response categories."""

import chess


def _protection(row):
    proof = row["protection"]
    return (
        proof.get("status") == "correct"
        and proof.get("reason") == "no_profitable_immediate_capture"
    )


def _material(board, row, target):
    move = board.parse_uci(row["uci"])
    supported = _protection(row)
    return {
        "move": target is not None and move.from_square == target and supported,
        "guard": bool(row["guard"].get("guard_witness"))
        and row["guard"].get("status") == "supported",
        "capture": board.is_capture(move) and supported,
        "block": "block" in row["nominated_roles"] and supported,
    }


def _evasion(row):
    facts = row["evasion"] or {}
    return {
        "king_evasion": facts.get("king_move"),
        "capture": facts.get("capture"),
        "block": facts.get("interposition"),
        "countercheck": facts.get("countercheck"),
    }


def categories(board, matrix):
    target = chess.parse_square(matrix["target"]) if matrix["target"] else None
    found = {}
    for row in matrix["rows"]:
        for group in (_material(board, row, target), _evasion(row)):
            for name, qualifies in group.items():
                if qualifies:
                    found.setdefault(name, row)
    return found

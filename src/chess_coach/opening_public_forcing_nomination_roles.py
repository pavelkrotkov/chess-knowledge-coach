"""Describe legal response roles without proving their consequences."""

from .opening_public_forcing_geometry import block, guard
from .style_defense_evasion import response


def groups(board, moves, target, attacks):
    selected = {name: [] for name in ("target_move", "guard", "capture", "block", "countercheck")}
    for move in moves:
        evasion = response(board, move.uci()) if board.is_check() else None
        flags = (
            target is not None and move.from_square == target,
            guard(board, move, target),
            board.is_capture(move),
            block(board, move, target, attacks, evasion),
            bool(evasion and evasion["countercheck"]),
        )
        for name, yes in zip(selected, flags, strict=True):
            if yes:
                selected[name].append(move.uci())
    return selected


def labels(groups, chosen):
    return {uci: [name for name, group in groups.items() if uci in group] for uci in chosen}

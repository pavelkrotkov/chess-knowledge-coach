"""Verify independent objectives for one nominated legal response."""

import time

from .objective_defense_judge import judge as mate_judge
from .objective_protection_judge import judge as protection_judge
from .opening_public_forcing_guard import qualify as guard_qualify
from .opening_public_mate_policy import check
from .style_defense_evasion import response


def row(board, uci, roles):
    move = board.parse_uci(uci)
    return {
        "uci": uci,
        "san": board.san(move),
        "nominated_roles": roles,
        "evasion": response(board, uci),
        "mate": {"status": "unresolved", "reason": "unvisited"},
        "protection": {"status": "unresolved", "reason": "unvisited"},
        "guard": {"status": "unknown", "reason": "not_nominated"},
    }


def judge(row, board, target, start, deadline, guard):
    move = board.parse_uci(row["uci"])
    row["mate"] = mate_judge(
        board.copy(stack=True), move, time.monotonic, start, deadline - start, {}
    )
    check(deadline)
    if target is None:
        row["protection"] = {"status": "unresolved", "reason": "original_threat_unavailable"}
        return
    row["protection"] = protection_judge(
        board.copy(stack=True),
        move,
        target,
        time.monotonic,
        start,
        deadline - start,
        {},
        check=lambda: check(deadline),
    )
    check(deadline)
    if "guard" in row["nominated_roles"]:
        row["guard"] = guard_qualify(board, move, target, deadline, guard)

"""Evaluate a fixed response matrix under one shared proof deadline."""

import chess

from .opening_public_forcing_cell import judge, row
from .opening_public_forcing_nominate import select
from .opening_public_forcing_replies import share
from .opening_public_forcing_target import target as original_target
from .opening_public_mate_policy import check


def _result(target, attacks, rows, coverage, selected, guard, interrupted):
    return {
        "target": chess.square_name(target) if target is not None else None,
        "attacks": attacks,
        "rows": rows,
        "nomination": coverage,
        "selected": len(selected),
        "unvisited": len(selected) - len(rows),
        "interrupted": interrupted,
        "exchange_nodes": guard["nodes"][0],
        "guard_incomplete": any(
            row["guard"].get("reason") in {"guard_deadline", "guard_node_limit"} for row in rows
        ),
    }


def evaluate(board, recorded, start, deadline):
    target, attacks = original_target(board, deadline)
    selected, roles, coverage = select(board, recorded, target, attacks)
    rows, guard = [], {"deadline": None, "nodes": [0]}
    for uci in selected:
        try:
            check(deadline)
        except TimeoutError:
            return _result(target, attacks, rows, coverage, selected, guard, True)
        cell = row(board, uci, roles[uci])
        rows.append(cell)
        try:
            judge(cell, board, target, start, deadline, guard)
            check(deadline)
        except TimeoutError:
            share(cell)
            return _result(target, attacks, rows, coverage, selected, guard, True)
        share(cell)
    try:
        check(deadline)
    except TimeoutError:
        return _result(target, attacks, rows, coverage, selected, guard, True)
    return _result(target, attacks, rows, coverage, selected, guard, False)

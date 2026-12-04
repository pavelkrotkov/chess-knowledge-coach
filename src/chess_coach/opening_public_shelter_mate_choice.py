"""Select an independently verified same-position shelter alternative."""

from .king_safety_geometry import change
from .opening_public_shelter_mate_order import order, qualified
from .opening_public_shelter_mate_verify import escape as find_escape
from .opening_public_shelter_mate_verify import judge_move
from .opening_public_shelter_roots import roots


def alternatives(board, recorded, observed, lost, start, budget):
    mate = lost["mate_reply"]["uci"]
    eligible = {move.uci() for move in roots(board, recorded, budget)}
    for item in sorted(observed["alternatives"], key=lambda item: order(board, item)):
        if not qualified(item):
            continue
        move = board.parse_uci(item["move"]["uci"])
        if move.uci() not in eligible:
            continue
        value = _candidate(board, move, lost, mate, start, budget)
        if value is not None:
            return value
    return None


def _candidate(board, move, lost, mate, start, budget):
    geometry = change(board, move)
    if geometry is None:
        return None
    safe = judge_move(board, move, start, budget)
    if safe.get("reason") != "no_immediate_checkmate_reply":
        return None
    escape = find_escape(board, move, mate, budget)
    if not escape:
        return None
    return {
        "kind": "immediate_mate_contrast",
        "recorded": lost,
        "alternative": safe,
        "before": geometry[0],
        "after": geometry[1],
        "conditional_check": escape,
    }

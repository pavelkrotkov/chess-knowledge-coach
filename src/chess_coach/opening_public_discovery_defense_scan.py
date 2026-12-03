"""Inspect recorded defenses and preserve completed evidence on interruption."""

from .opening_public_discovery_defense_example import example
from .opening_public_discovery_defense_kernel import _within, qualify


def _position(board, recorded, attributed, source, moves, rows, ply, family, deadline):
    proof, reason = qualify(board, recorded, family, deadline)
    if not proof:
        return None, bool(reason), False, reason is None
    value = example(attributed, source, moves, rows, ply, board, recorded, proof)
    return value, False, value is None, False


def scan(candidates, attributed, source, moves, rows, family, deadline):
    first = None
    checked = finished = unresolved = oversized = no_nomination = 0
    incomplete = active = False
    try:
        for ply, board, recorded in candidates:
            _within(deadline)
            checked += 1
            active = True
            value, unknown, too_large, no_candidate = _position(
                board, recorded, attributed, source, moves, rows, ply, family, deadline
            )
            finished += 1
            unresolved += int(unknown)
            oversized += int(too_large)
            no_nomination += int(no_candidate)
            first = first or value
            active = False
        _within(deadline)
    except TimeoutError:
        incomplete = True
    return {
        "example": first,
        "checked": checked,
        "finished": finished,
        "unvisited": max(0, len(candidates) - checked),
        "unfinished": int(active),
        "unresolved": unresolved,
        "no_nomination": no_nomination,
        "oversized": oversized,
        "incomplete": incomplete or bool(unresolved or oversized),
    }

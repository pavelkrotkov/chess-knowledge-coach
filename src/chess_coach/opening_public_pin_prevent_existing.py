"""Bind an existing pin to a proved exposure and pinner capture."""

import chess

from .opening_public_pin_prevent_contract import qualify
from .opening_public_pin_prevent_roots import existing_roles
from .pin_existing import existing


def _named(attacker, pin, bad, good):
    return {
        "origin": "existing",
        "attacker": chess.square_name(attacker),
        "pinned": chess.square_name(pin["pinned"]),
        "rear": chess.square_name(pin["rear"]),
        "kind": pin["type"],
        "bad": bad.uci(),
        "good": good.uci(),
    }


def inspect(board, recorded, start, deadline, check, charge):
    check()
    pins = existing(board.copy(stack=True), check=check)
    if len(pins) != 1:
        return None, 0, len(pins) > 1
    attacker, pin = pins[0]
    bads, goods, omitted, examined = existing_roles(board, recorded, attacker, pin["pinned"])
    incomplete = bool(omitted)
    for bad in bads:
        proof = _pair(board, attacker, pin, bad, goods, start, deadline, check, charge)
        if proof:
            return proof, examined, incomplete
        incomplete |= bool(goods)
    check()
    return None, examined, incomplete


def _pair(board, attacker, pin, bad, goods, start, deadline, check, charge):
    for good in goods:
        check()
        proof = qualify(board, _named(attacker, pin, bad, good), bad, good, start, deadline, charge)
        if proof:
            return proof
    return None

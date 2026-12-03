"""Recheck the one original legal threatened-piece witness."""

from .material_threats import check_options
from .objective_protection_before import probe
from .opening_public_mate_policy import check


def target(board, deadline):
    check(deadline)
    before = probe(board.copy(stack=True), **check_options(lambda: check(deadline)))
    check(deadline)
    if before is None:
        return None, []
    target = next(iter(before["targets"]))
    attacks = sorted(before["targets"][target])
    replay = board.copy(stack=False)
    replay.turn = not replay.turn
    for text in attacks:
        move = replay.parse_uci(text)
        if move.to_square != target or not replay.is_capture(move):
            raise ValueError("original threat unavailable")
    return target, attacks

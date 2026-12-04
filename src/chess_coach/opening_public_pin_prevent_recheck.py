"""Independently rederive both sides of a named pin contrast."""

import time

from .objective_pin_prevent_budget import scope
from .objective_pin_prevent_judge import verify
from .opening_public_mate_policy import check


def _verify(board, move, named, start, deadline, charge):
    request = {"learner_color": "white" if board.turn else "black"}
    return verify(
        board.copy(stack=True),
        move,
        request,
        [],
        time.monotonic,
        start,
        deadline - start,
        {},
        {"pin_prevention": named},
        check=lambda: check(deadline),
        on_proof=charge,
    )


def recheck(board, named, bad, good, failed, defended, start, deadline, charge):
    with scope():
        bad_check = _verify(board, bad, named, start, deadline, charge)
        good_check = _verify(board, good, named, start, deadline, charge)
    check(deadline)
    return (
        bad_check.get("status"),
        bad_check.get("reason"),
        bad_check.get("proof"),
    ) == failed and (
        good_check.get("status"),
        good_check.get("reason"),
        good_check.get("proof"),
    ) == defended

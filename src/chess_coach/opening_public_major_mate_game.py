"""Observe major-piece mate tasks in one verified original public game."""

from .opening_public_fork_later_history import positions
from .opening_public_fork_windows import bounds
from .opening_public_major_mate_example import immediate
from .opening_public_major_mate_line import recorded
from .opening_public_mate_coverage import observation
from .opening_public_mate_example import example
from .opening_public_mate_game import _terminal
from .opening_public_mate_policy import check


def inspect(db, row, binding, branch, start, deadline):
    window = binding["policy"]["major_mate"]["window"]
    source, moves, rows, candidates, censored, safe = positions(
        db, row, binding, branch, deadline, window=window
    )
    first, last = bounds(binding["ply"], row[1], window)
    if not candidates:
        return {**observation(censored, ended=row[1] < first, incomplete=True), "applicable": 0}
    if not safe and not _terminal(candidates, moves, row[2], censored):
        raise ValueError("major mate history unavailable")
    applicable = _applicable(candidates)
    for ply, board, played in candidates:
        check(deadline)
        mates = immediate(board, deadline)
        line = recorded(board, moves[ply - 1 : last], deadline) if last == len(moves) else None
        check(deadline)
        if mates or line:
            value = example(
                db, row, binding, source, moves, rows, ply, board, played, mates, start, deadline
            )
            value["recorded_line"] = line
            return {
                **observation(censored, example=value, analyzed=True),
                "applicable": int(applicable),
            }
    check(deadline)
    return {**observation(censored, analyzed=True), "applicable": int(applicable)}


def _applicable(candidates):
    return any(
        (board.queens | board.rooks) & board.occupied_co[board.turn] for _, board, _ in candidates
    )

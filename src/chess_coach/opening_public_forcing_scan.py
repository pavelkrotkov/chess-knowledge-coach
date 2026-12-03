"""Inspect source-ordered decisions and preserve partial coverage."""

from .opening_public_forcing_example import example
from .opening_public_forcing_matrix import evaluate
from .opening_public_forcing_retain import retain
from .opening_public_mate_policy import check


def scan(attribution, source, moves, rows, candidates, start, deadline, result):
    for number, (ply, board, recorded) in enumerate(candidates):
        entered = False
        try:
            check(deadline)
            entered = True
            matrix = evaluate(board.copy(stack=True), recorded, start, deadline)
            result["analyzed"] = 1
            result["positions_examined"] += 1
            value = example(attribution, source, moves, rows, ply, board, recorded, matrix)
            if matrix["guard_incomplete"]:
                result["preparation_incomplete"] = 1
            proof = retain(result, value, board, matrix, deadline)
            if matrix["interrupted"]:
                raise TimeoutError("forcing proof interrupted")
            if proof:
                result["positions_unvisited"] = len(candidates) - number - 1
                return result
        except TimeoutError:
            result["interrupted"] = True
            result["preparation_incomplete"] = 1
            result["positions_unvisited"] = len(candidates) - number - int(entered)
            return result
    try:
        check(deadline)
    except TimeoutError:
        result["interrupted"] = True
        result["preparation_incomplete"] = 1
    return result

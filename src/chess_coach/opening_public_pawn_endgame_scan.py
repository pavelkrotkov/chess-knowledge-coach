"""Search a fixed source window using the shared per-game account."""

from .opening_public_mate_policy import check
from .opening_public_pawn_endgame_coverage import incomplete
from .opening_public_pawn_endgame_example import example
from .opening_public_pawn_endgame_proof import compare
from .pawn_scope import history_known, supported


def _eligible(board, item):
    if not supported(board):
        item["unsupported"] = 1
        return False
    if not history_known(board):
        item["preparation_incomplete"] = 1
        return False
    item["applicable"] = 1
    return True


def scan(
    attribution, binding, source, moves, rows, candidates, budget, item, start, deadline, tablebase
):
    for number, (ply, board, move) in enumerate(candidates):
        check(deadline)
        if not _eligible(board, item):
            continue
        proof = compare(board, tablebase, budget, start, deadline)
        if proof is None or not any(
            option["status"] == "complete" for option in proof["alternatives"]
        ):
            item["preparation_incomplete"] = 1
            continue
        item["example"] = example(
            attribution, binding, source, moves, rows, ply, board, move, proof, budget
        )
        item["supported"] = 1
        item["uninspected_candidates"] = len(candidates) - number - 1
        item["preparation_incomplete"] |= incomplete(proof)
        item["interrupted"] = proof["interrupted"]
        item["preparation_incomplete"] |= int(proof["interrupted"])
        break

"""Qualify one bounded public pawn-activity observation."""

from .discovery_line_replay import replay
from .fact_fingerprint import canonical, digest
from .opening_public_fork_later_history import positions
from .opening_public_fork_windows import bounds
from .opening_public_mate_coverage import observation
from .opening_public_mate_game import _terminal
from .opening_public_pawn_consequence import Limit
from .opening_public_pawn_search import inspect
from .opening_public_proof_replay import _attribution


def _example(db, row, binding, source, moves, rows, ply, board, recorded, proof):
    defense = proof["defense"]
    line = replay(board, [defense["supported_root"], defense["capture"], defense["pawn_recapture"]])
    other = board.san(board.parse_uci(defense["unsupported_root"]))
    value = {
        "ply": ply,
        "fen": board.fen(),
        "side_to_move": binding["color"],
        "recorded_uci": recorded.uci(),
        "recorded_san": board.san(recorded),
        "proof": proof,
        "display": [*line["san"], other],
        "history_sha256": digest(canonical(rows[: ply - 1])),
        "full_history_sha256": digest(canonical(moves)),
        "source_identity": source,
    }
    _attribution(db, row[0], row[2], binding, value)
    return value


def inspect_game(db, row, binding, branch, start, deadline):
    source, moves, rows, candidates, censored, safe = positions(
        db, row, binding, branch, deadline, window="initial"
    )
    if not candidates:
        first, _ = bounds(binding["ply"], row[1], "initial")
        return observation(censored, ended=row[1] < first, incomplete=True)
    if not safe and not _terminal(candidates, moves, row[2], censored):
        raise ValueError("pawn history unavailable")
    state = {
        "pairs": 0,
        "activity": 0,
        "budget": [0],
        "incomplete": False,
        "unsupported": False,
        "applicable": False,
    }
    result = None
    limit = None
    try:
        for ply, board, recorded in candidates:
            proof = inspect(board, recorded, state, deadline)
            if proof is not None:
                result = _example(
                    db, row, binding, source, moves, rows, ply, board, recorded, proof
                )
                break
    except Limit as error:
        state["incomplete"] = True
        limit = str(error)
    value = observation(censored, example=result, analyzed=True, incomplete=state["incomplete"])
    value["unsupported"] = int(state["unsupported"])
    value["applicable"] = int(state["applicable"])
    value["nodes_used"] = state["budget"][0]
    value["limit"] = limit
    return value

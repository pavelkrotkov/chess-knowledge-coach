"""Compute the complete bounded comparison and bind its evidence.

Both branches consume the same counter, and each traversal invokes the caller's
deadline check. An unresolved branch rejects the whole comparison; its gain
must never be interpreted as zero or as an assessment of another defense.
"""

from collections.abc import Callable

import chess

from .material_exchange import exchange
from .material_exchange_rules import MAX_EXCHANGE_NODES, MAX_EXCHANGE_PLIES
from .pawn_exchange_history import _history, _safe_board
from .pawn_exchange_identity import _initial
from .pawn_exchange_roots import _root
from .pawn_exchange_types import VERSION, Evidence, _stop
from .pawn_exchange_witness import _branch, _recapture
from .pawn_structure_geometry import supported_pieces


def _compare(
    supported: chess.Board,
    unsupported: chess.Board,
    capture: chess.Move,
    budget: list[int],
    check: Callable[[], None],
) -> tuple[int, int]:
    first = exchange(supported, capture, budget=budget, check=check)
    if first is None:
        _stop("exchange_incomplete")
    second = exchange(unsupported, capture, budget=budget, check=check)
    check()
    if second is None:
        _stop("exchange_incomplete")
    if first > 0 or second < 3:
        _stop("consequence")
    return first, second


def _proof(board, pawn, target, kept, lost, capture, budget, check):
    history, board = _history(board, check)
    _safe_board(board)
    kind, piece = _initial(board, pawn, target)
    start = budget[0]
    first, pawn_first = _root(board, kept, pawn, target)
    second, pawn_second = _root(board, lost, pawn, target)
    owner = "white" if board.turn else "black"
    first_target = {"square": chess.square_name(pawn_first), "color": owner}
    second_target = {"square": chess.square_name(pawn_second), "color": owner}
    if target not in supported_pieces(first, first_target) or target in supported_pieces(
        second, second_target
    ):
        _stop("identity")
    first_capture = _branch(first, target, capture, check)
    second_capture = _branch(second, target, capture, check)
    reply = _recapture(first_capture, second_capture, pawn_first, target, check)
    first_gain, second_gain = _compare(first, second, capture, budget, check)
    return Evidence(
        VERSION,
        history,
        board.fen(en_passant="fen", promoted=True),
        owner,
        kind,
        chess.square_name(pawn),
        chess.square_name(pawn_first),
        chess.square_name(pawn_second),
        piece,
        chess.square_name(target),
        kept.uci(),
        lost.uci(),
        capture.uci(),
        reply.uci(),
        first_gain,
        second_gain,
        second_gain - first_gain,
        budget[0] - start,
        MAX_EXCHANGE_NODES,
        MAX_EXCHANGE_PLIES,
    )

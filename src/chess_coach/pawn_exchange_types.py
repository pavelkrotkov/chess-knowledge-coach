"""Typed result for a conditional pawn-supported exchange."""

from dataclasses import dataclass
from typing import Literal, NoReturn

import chess

VERSION = "pawn-supported-exchange-v1"
BOUNDARY = (
    "Conditional on the named opponent capture and target-square exchange; "
    "other defenses, forcing play and overall compensation are not established."
)


@dataclass(frozen=True)
class Request:
    """Inputs identify one board, tracked pawn and piece, and three exact UCIs.

    The frozen wrapper does not freeze the board; callers must not mutate it
    concurrently with assessment or verification.
    """

    board: chess.Board
    pawn_square: str
    target_square: str
    supported_root: str
    unsupported_root: str
    capture_uci: str


@dataclass(frozen=True)
class Evidence:
    """Bind the witness, opponent gains, node consumption and proof ceilings."""

    version: str
    history: str
    final_fen: str
    owner: str
    pawn_kind: str
    pawn_origin: str
    supported_pawn: str
    unsupported_pawn: str
    piece: str
    target: str
    supported_root: str
    unsupported_root: str
    capture: str
    pawn_recapture: str
    opponent_supported_gain: int
    opponent_unsupported_gain: int
    owner_difference: int
    nodes_used: int
    node_limit: int
    ply_limit: int


@dataclass(frozen=True)
class Result:
    status: Literal["supported", "unknown"]
    reason: str | None
    evidence: Evidence | None
    boundary: str = BOUNDARY


class _Unknown(Exception):
    pass


def _stop(reason: str) -> NoReturn:
    raise _Unknown(reason)

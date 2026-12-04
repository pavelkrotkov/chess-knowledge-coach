"""Deeply immutable request and certificates for a named conditional defense."""

from dataclasses import dataclass


class Unavailable(Exception):
    """The requested position or proof lies outside the checked boundary."""


@dataclass(frozen=True, slots=True)
class Request:
    setup_fen: str
    prefix: tuple[str, ...]
    current_fen: str
    attacker: str
    attacker_piece: str
    king: str
    rear: str
    rear_piece: str
    anchor: str
    threat: str
    defense: str


@dataclass(frozen=True, slots=True)
class Reply:
    move: str
    san: str
    capture: str
    capture_san: str
    net: int
    exchange_tree: tuple[tuple[tuple[str, ...], int, tuple[str, ...], int], ...]
    opponent_replies: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Certificate:
    version: str
    request: Request
    anchor_san: str
    threat_san: str
    defense_san: str
    replies: tuple[Reply, ...]
    proof_version: str
    limits: tuple[tuple[str, int], ...]
    boundary: str


@dataclass(frozen=True, slots=True)
class Result:
    status: str
    reason: str
    certificate: Certificate | None = None

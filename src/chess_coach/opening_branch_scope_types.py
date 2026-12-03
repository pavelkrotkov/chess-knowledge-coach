"""Immutable source-bound opening cohort and occurrence values."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Occurrence:
    game_id: int
    position_id: int
    game_key: str
    ply: int
    move: str
    played_at: str
    history_sha256: str


@dataclass(frozen=True)
class Scope:
    kind: str
    color: str
    parent: str
    move: str
    occurrences: tuple[Occurrence, ...]
    path: tuple[str, ...] = ()
    exemplar_position: int | None = None


@dataclass(frozen=True)
class Selection:
    connection: object
    budget: object
    learner: str
    version: int
    identity: tuple
    coverage_sha256: str
    partial: bool
    occurrences: tuple

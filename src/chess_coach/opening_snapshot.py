"""Pinned and integrity-checked Lichess CC0 opening names."""

import csv
import hashlib
import io
from pathlib import Path

import chess

from .opening_storage import position_key
from .openings import _import_rows

VERSION = "e76b8b4ec5c8aeeba41dac6caf4a60b938f652db"
SOURCE = f"https://github.com/lichess-org/chess-openings/tree/{VERSION}"
GRAPH_SHA256 = "d77862145712b2d250980fa4c645238bd3f1e09e443b052b11cdff230818a5bb"
CHECKSUMS = {
    "a": "3282e4c9155289a29224f9a85fba0decb46efa35c2fa5e39662d2ac48fb0f793",
    "b": "4bf2269a8e7571a00a7b346bae4fa86a241a6e7e86beab01783c81acb1622b63",
    "c": "45e843c7b7e79a0d04d5bda879c9bd23f5a10974488bd8615e4f4c5d0749986f",
    "d": "1cf4057a8aece94f27bb3f278ad410ee2844831a642364eeceaafa091dbcceda",
    "e": "48c6f6645b031a5937c8386839debab0e2e48837251687ba1afb6369677f8546",
}


def import_snapshot(db):
    """Verify all files before making one atomic import."""
    directory = Path(__file__).parent / "data" / "openings"
    verified = []
    for letter, expected in CHECKSUMS.items():
        path = directory / f"{letter}.tsv"
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"opening snapshot checksum mismatch: {path.name}")
        verified.append((path, data))
    rows = [row for path, data in verified for row in _snapshot_rows(path, data)]
    return _import_rows(
        db, rows, version=VERSION, source_url=SOURCE, position_keys=_SnapshotPath().keys
    )


def _snapshot_rows(path, data):
    try:
        with io.TextIOWrapper(io.BytesIO(data), encoding="utf-8") as text:
            return list(csv.DictReader(text, dialect="excel-tab"))
    except (OSError, UnicodeError, KeyError, TypeError) as exc:
        raise ValueError(f"failed to read opening dataset {path}: {exc}") from exc


class _SnapshotPath:
    """Reuse only the previous fully parsed line's common prefix during one import."""

    def __init__(self):
        self.board = chess.Board()
        self.positions = [position_key(self.board)]

    def keys(self, moves):
        # Compare from the root. A transposition alone says nothing about move history.
        shared = 0
        for previous, move in zip(self.board.move_stack, moves, strict=False):
            if previous != move:
                break
            shared += 1
        while len(self.board.move_stack) > shared:
            self.board.pop()
            self.positions.pop()

        # Include the root and every shared child so the caller still writes every edge.
        yield from self.positions
        for move in moves[shared:]:
            self.board.push(move)
            self.positions.append(position_key(self.board))
            yield self.positions[-1]

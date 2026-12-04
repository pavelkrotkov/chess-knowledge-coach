"""Bind a request's read-only SQLite handle across the initial open."""

import os
from contextlib import contextmanager
from pathlib import Path

from .opening_profile_cli_db import private_database


def _identity(path):
    info = path.stat()
    return (str(path), info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


@contextmanager
def database(root, subject, *, selected=None):
    path = Path(os.environ["CHESS_DB"] if selected is None else selected).resolve(strict=True)
    before = _identity(path)
    with private_database(root, subject, database=selected) as db:
        if _identity(db.path) != before:
            raise ValueError("database changed during open")
        yield db, list(before[:3])

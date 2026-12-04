"""Bind the bounded product and dependency source trees."""

import sqlite3
import sys
from pathlib import Path

import chess

from .style_projection_budget import Unavailable
from .style_projection_files import _file

CODE_BYTES = 20_000_000
CODE_FILES = 4_000


def code(source, check):
    roots = (Path(__file__).resolve().parent, Path(chess.__file__).resolve().parent)
    files = []
    for root in roots:
        for path in root.rglob("*"):
            check()
            if path.suffix in {".py", ".html"}:
                files.append((root, path))
                if len(files) > CODE_FILES:
                    raise Unavailable("code file limit")
    total = 0
    for root, path in sorted(files, key=lambda item: (str(item[0]), str(item[1]))):
        check()
        value, used, identity = _file(path, CODE_BYTES - total, check)
        total += used
        source.part("code", (str(root), str(path.relative_to(root)), value, *identity))
    source.part("runtime", (sys.version, sqlite3.sqlite_version, chess.__version__))

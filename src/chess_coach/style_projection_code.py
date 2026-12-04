"""Bind the bounded product and dependency source trees."""

import sqlite3
import sys
from pathlib import Path

import chess

from .style_projection_code_tree import candidates_for, filtered
from .style_projection_files import _file
from .style_projection_tree_capture import collect

CODE_BYTES = 20_000_000
CODE_FILES = 4_000


def code(source, check, *, watch=None):
    origins = (Path(__file__).absolute(), Path(chess.__file__).absolute())
    resolved = tuple((path, path.resolve()) for path in origins)
    roots = tuple(path.parent for _, path in resolved)
    directories = []
    if watch is None:
        candidates = candidates_for(roots)
    else:
        candidates, directories = collect(roots, check)
    files = filtered(candidates, check, CODE_FILES)
    total = 0
    checked = []
    for root, path in sorted(files, key=lambda item: (str(item[0]), str(item[1]))):
        check()
        value, used, identity = _file(path, CODE_BYTES - total, check)
        total += used
        source.part("code", (str(root), str(path.relative_to(root)), value, *identity))
        if watch is not None:
            checked.append((path, identity))
    source.part("runtime", (sys.version, sqlite3.sqlite_version, chess.__version__))
    if watch is not None:
        watch.tree(resolved, directories, checked)

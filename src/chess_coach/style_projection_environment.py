"""Bind source, CPU compatibility and configured engine files."""

from .style_projection_budget import Unavailable
from .style_projection_code import code
from .style_projection_cpu import cpu
from .style_projection_engine import engine
from .style_projection_files import _identity

ENGINE_BYTES = 64 * 1024 * 1024


def environment(source, engines, check, *, watch=None):
    if watch is None:
        code(source, check)
        cpu(source, check)
    else:
        code(source, check, watch=watch)
        cpu(source, check, watch=watch)
    total = 0
    for path in sorted(engines):
        if watch is None:
            total += engine(source, path, ENGINE_BYTES - total, check)
        else:
            total += engine(source, path, ENGINE_BYTES - total, check, watch=watch)


def check_tree(roots, directories, files, check):
    for origin, resolved in roots:
        check()
        if origin.resolve() != resolved:
            raise Unavailable("projection root changed")
    for path, identity in (*directories, *files):
        check()
        if _identity(path.lstat()) != identity:
            raise Unavailable("projection source changed")

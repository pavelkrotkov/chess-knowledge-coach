"""Bind source, CPU compatibility and configured engine files."""

from .style_projection_code import code
from .style_projection_cpu import cpu
from .style_projection_engine import engine

ENGINE_BYTES = 64 * 1024 * 1024


def environment(source, engines, check):
    code(source, check)
    cpu(source, check)
    total = 0
    for path in sorted(engines):
        total += engine(source, path, ENGINE_BYTES - total, check)

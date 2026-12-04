"""Reject oversized JSON before constructing the immutable output bytes."""

import json

from .opening_queue_files import MAX_BYTES
from .style_projection_budget import Unavailable


def check(value, *, newline=False):
    size = int(newline)
    encoder = json.JSONEncoder(sort_keys=True, separators=(",", ":"), allow_nan=False)
    for fragment in encoder.iterencode(value):
        if len(fragment) > MAX_BYTES - size:
            raise Unavailable("projection size")
        size += len(fragment.encode("utf-8"))
        if size > MAX_BYTES:
            raise Unavailable("projection size")

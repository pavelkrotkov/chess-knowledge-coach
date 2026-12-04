"""Fail closed on oversized or late private prevention responses."""

import json
import time

from flask import abort

from .opening_queue_files import MAX_BYTES


def encode(value, kind):
    text = json.dumps(value, indent=2)
    if (
        kind
        in {
            "skewer_prevention",
            "discovery_material_prevention",
            "discovery_mate_prevention",
            "king_shelter",
        }
        and len(text.encode()) + 1 > MAX_BYTES
    ):
        raise ValueError("opening profile output limit")
    return text


def page(text, kind, deadline, db, version):
    if kind not in {
        "skewer_prevention",
        "king_shelter",
        "discovery_material_prevention",
        "discovery_mate_prevention",
    }:
        return text
    if db.connection.execute("PRAGMA data_version").fetchone()[0] != version:
        abort(409)
    if len(text.encode()) > MAX_BYTES:
        abort(413)
    if deadline is not None and time.monotonic() >= deadline:
        abort(503)
    return text

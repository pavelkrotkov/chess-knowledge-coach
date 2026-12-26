"""Read the optional scheduled-item identity for unified practice."""

import re

from flask import request

from .curriculum_cursor_signature import authentic, sign
from .objective_fork_contract import MISS_VERSION
from .web_db import database


def _payload(digest):
    # Separate this purpose from curriculum cursors. A Library offer can
    # survive enrollment, while plan windows check revision and expiry separately.
    return b"scheduled-fork-snapshot:" + digest.encode("ascii")


def signed_fork_snapshot(value):
    signature = sign(database(), _payload(value))
    return f"{value}.{signature.hex()}"


def snapshot():
    value = request.form.get("snapshot")
    scheduled = request.form.get("training") == "1" or "item_id" in request.form
    if not scheduled or request.form.get("version") != MISS_VERSION:
        return value
    if not value or len(request.form.getlist("snapshot")) != 1:
        raise ValueError("Refresh the scheduled fork before starting.")
    match = re.fullmatch(r"([0-9a-f]{64})\.([0-9a-f]{64})", value)
    if not match:
        raise ValueError("Invalid scheduled fork snapshot.")
    digest, signature = match.groups()
    if not authentic(database(), _payload(digest), bytes.fromhex(signature)):
        raise ValueError("Refresh the scheduled fork before starting.")
    # The transaction still checks this digest against the current source.
    return digest


def item_id():
    value = request.form.get("item_id")
    if value is None:
        return None
    if not value.isascii() or not value.isdigit() or not 0 < int(value) < 2**63:
        raise ValueError("invalid training item")
    return int(value)

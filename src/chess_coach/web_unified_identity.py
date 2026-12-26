"""Round-trip opaque CLI identities without changing the legacy URL namespace."""

import re

from flask import abort, request


def _literal(attempt):
    return attempt not in {".", ".."} and re.fullmatch(r"[A-Za-z0-9_.~-]+", attempt)


def route_identity(endpoint, values):
    # Choose a disjoint two-segment route at URL build time. A prefix within
    # the original segment would steal an existing CLI user's literal ID.
    if endpoint != "unified_practice.show_page" or "attempt" not in values:
        return
    if not _literal(values["attempt"]):
        values["encoded"] = values.pop("attempt").encode().hex()


def unpack(encoded):
    # A maximum-length identity occupies at most 256 four-byte UTF-8 characters.
    if not re.fullmatch("[0-9a-f]{2,2048}", encoded):
        abort(404)
    try:
        attempt = bytes.fromhex(encoded).decode()
    except ValueError:
        abort(404)
    if len(attempt) > 256 or _literal(attempt):
        abort(404)
    return attempt


def form_identity(attempt):
    # HTML parsers replace NUL and normalize line endings. Keep the alternate
    # field separate so that an ordinary ID equal to its value cannot match.
    if any(char in attempt for char in "\0\r\n"):
        return "encoded_attempt", attempt.encode().hex()
    return "attempt", attempt


def check_form(attempt):
    name, value = form_identity(attempt)
    if (
        request.form.getlist(name) != [value]
        or {"attempt", "encoded_attempt"} <= request.form.keys()
    ):
        abort(409)

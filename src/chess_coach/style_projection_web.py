"""Render the prepared owned-style projection without running its producer."""

import time

from flask import Response, current_app, stream_template

from .opening_queue_files import MAX_BYTES
from .style_projection import READ_SECONDS, read


def _render(value, deadline):
    fragments = []
    size = 0
    for fragment in stream_template("style_projection.html", projection=value):
        if len(fragment) > MAX_BYTES - size:
            return None
        size += len(fragment.encode("utf-8"))
        if size > MAX_BYTES or time.monotonic() >= deadline:
            return None
        fragments.append(fragment)
    return "".join(fragments)


def show():
    deadline = time.monotonic() + READ_SECONDS
    body = read(
        current_app.config["PROJECT_ROOT"],
        current_app.config["SUBJECT"],
        database=current_app.config["DB_PATH"],
        deadline=deadline,
        render=_render,
    )
    if body is None:
        body = _render(None, deadline) or "Prepared style profile unavailable."
    return Response(body, mimetype="text/html")

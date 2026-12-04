"""Render bounded private opening context HTML and selected PGN."""

from flask import Response, render_template

from .opening_context_display import decorate
from .opening_context_preview import preview
from .opening_queue_files import MAX_BYTES


def preference(raw, choice):
    if raw not in (None, "1") or (choice and raw):
        raise ValueError("opening preference unavailable for this selection")
    return "less_new_material" if raw == "1" else None


def output(report, choice, download, version):
    if report["status"] != "prepared":
        value = render_template("opening_contexts.html", report=report)
        return _bounded(value), False
    if choice:
        course = preview(report, choice)
        if download:
            if version != course["version"]:
                raise ValueError("opening selection changed")
            value = course["chapter"]["pgn"] + "\n"
            response = Response(
                value,
                mimetype="application/x-chess-pgn",
                headers={"Cache-Control": "private, no-store"},
            )
        else:
            value = render_template("opening_contexts.html", report=report, course=course)
            response = value
    else:
        decorate(report)
        value = render_template("opening_contexts.html", report=report)
        response = value
    _bounded(value)
    return response, True


def _bounded(value):
    if len(value.encode()) > MAX_BYTES:
        raise ValueError("opening context output exceeds limit")
    return value

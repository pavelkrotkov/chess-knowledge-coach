"""Admit only the synthetic session and its limited practice routes."""

import re

from flask import abort, current_app, request, session

from .objective_fork_contract import MISS_VERSION

# Keep the factory and its endpoint names intact for template URL generation.
# No publication, repertoire, capture timing or general review endpoint may
# run here, including readers that have their own connection factories.
READ = {
    "views.plan",
    "views.library",
    "views.evidence_detail",
    "unified_practice.show_page",
    "static",
}
WRITE = {
    "unified_practice.begin",
    "unified_practice.move",
    "unified_practice.complete_learning",
    "unified_practice.request_hint",
    "unified_practice.reveal",
}


def _fork_only():
    require_source = request.form.getlist("source_type") == ["own-game"]
    scheduled = request.form.getlist("training") == ["1"]
    if not scheduled or not require_source or request.form.getlist("version") != [MISS_VERSION]:
        abort(403)


def _context(origin):
    # In addition to factory authentication, require the literal backend
    # Host and reject a conflicting Origin even on a read.
    host = request.headers.get("Host")
    if host != "localhost" or request.headers.get("Origin", origin) != origin:
        abort(403)
    raw = request.headers.get("Cookie")
    if raw is None:
        return
    # Flask treats an invalid or expired signature as an empty session.
    # Only complete absence qualifies for a clean first visit. Compare
    # the wire value too, before duplicates or malformed pairs can vanish.
    name = current_app.config["SESSION_COOKIE_NAME"]
    value = request.cookies.get(name, "")
    if (
        raw != f"{name}={value}"
        or not re.fullmatch(r"[A-Za-z0-9_.-]+", value)
        or not session.get("csrf")
    ):
        abort(403)


def allow(origin):
    _context(origin)
    if request.method == "POST":
        if request.endpoint not in WRITE:
            abort(403)
        if request.endpoint == "unified_practice.begin":
            _fork_only()
    elif request.method not in {"GET", "HEAD"} or request.endpoint not in READ:
        abort(403)
    # A standalone pawn_before also selects a family in render_library.
    if "pawn_before" in request.args or request.args.getlist("family") not in ([], ["fork"]):
        abort(403)

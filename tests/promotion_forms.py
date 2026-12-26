"""Use the rendered authenticated Daily and practice forms under controlled UTC."""

import re
from datetime import datetime
from html import unescape

from tests.test_objective_promotion import SUBJECT, VERSION

ORIGIN = "https://coach.invalid"
LOGIN = {"Tailscale-User-Login": "fixture"}


def _clock(patch, at):
    # Card creation, Daily selection, session events and publication
    # normally read independent clocks. Keep the worker CPU budget real.
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return at.astimezone(tz)

    patch.setattr("chess_coach.training.datetime", Clock)
    patch.setattr("chess_coach.curriculum_request.as_utc", lambda value: value or at)
    for module in (
        "plan_promotion",
        "unified_sessions",
        "unified_session_apply",
        "unified_training_enroll",
        "objective_promotion_event",
        "objective_request",
        "objective_publication",
        "unified_capture_completion",
    ):
        patch.setattr(f"chess_coach.{module}.now", at.isoformat)


def _get(client, url):
    response = client.get(url, base_url=ORIGIN, headers=LOGIN)
    assert response.status_code == 200
    return response.get_data(as_text=True)


def _forms(page, action):
    # Keep every hidden field, including signed offers and the session CSRF.
    # Posting a hand-built subset could bypass the actual Daily route.
    for form in re.findall(
        r'<form [^>]*action="/unified/' + action + r'"[^>]*>(.*?)</form>', page, re.S
    ):
        yield {k: unescape(v) for k, v in re.findall(r'name="([^"]+)" value="([^"]*)"', form)}


def _daily(client, key):
    forms = list(_forms(_get(client, "/plan"), "start"))
    matched = [f for f in forms if f.get("key") == key and f.get("version") == VERSION]
    assert len(matched) == 1, [(f.get("version"), f.get("key")) for f in forms]
    form = matched[0]
    assert form["training"] == "1" and form["source_type"] == "public"
    assert form.get("item_id") or form["prerequisite_token"]
    return form


def _post(client, action, fields, expected=303):
    response = client.post(
        "/unified/" + action, base_url=ORIGIN, headers=LOGIN | {"Origin": ORIGIN}, data=fields
    )
    assert response.status_code == expected, response.get_data(as_text=True)[-600:]
    return response.headers.get("Location")


def _play(client, url, move):
    (fields,) = _forms(_get(client, url), "move")
    assert _post(client, "move", fields | {"move": move}) == url
    return fields


def _clients(path, tmp_path):
    from chess_coach.web import create_app

    app = create_app(
        db_path=path,
        subject=SUBJECT,
        actor="fixture",
        corpus="fixture",
        login="fixture",
        origin=ORIGIN,
        project_root=tmp_path,
    )
    # Cookies and event IDs are independent. Both logins address exactly
    # the same learner through separate request-scoped database connections.
    return app.test_client(), app.test_client()

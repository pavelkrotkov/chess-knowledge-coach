"""Internal cold entry for a single, independently paired practice channel."""

import hmac
import re
from contextlib import contextmanager

from flask import request

from .practice_boundary import ACTOR, CORPUS, LOOPBACK, OWNER, ROLE, Selection, require
from .practice_server import _install, _runtime
from .web import _build_app

# The bridge constructs this request. No proxy, forwarding or client identity
# fields belong here, including empty fields and alternate identity spellings.
_HEADERS = frozenset(
    {
        "host",
        "origin",
        "cookie",
        "content-type",
        "content-length",
        "connection",
        "accept",
        "accept-encoding",
        "user-agent",
        "x-practice-channel",
    }
)


@contextmanager
def application(project, commit, origin, phase, expected, proof):
    # The launcher supplies the proof separately on each cold invocation.
    # Keep it in the request guard, out of Flask config, cookies and seals.
    fields = project, commit, origin, phase, expected, proof
    require(all(type(value) is str and value.strip() == value and value for value in fields))
    require(re.fullmatch(r"[0-9a-f]{64}", proof))
    choice = Selection(project, commit, ROLE, origin, phase, LOOPBACK)

    def authenticated():
        supplied = request.headers.get("X-Practice-Channel", "")
        return (
            store.active
            and supplied.isascii()
            and hmac.compare_digest(supplied, proof)
            and "REMOTE_USER" not in request.environ
            and all(name.lower() in _HEADERS for name, _ in request.headers)
        )

    with _runtime(choice, expected) as (store, listener):
        app = _build_app(
            db_path=choice.database,
            project_root=choice.root,
            subject=OWNER,
            actor=ACTOR,
            corpus=CORPUS,
            compatibility=False,
            origin=origin,
            authenticated=authenticated,
        )
        _install(app, store, origin.removeprefix("http://"), "loopback")
        yield app, listener
